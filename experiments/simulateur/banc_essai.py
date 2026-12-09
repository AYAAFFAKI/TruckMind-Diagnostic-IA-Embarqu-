"""
banc_essai.py — Mesure objective du moteur de règles et de la politique d'escalade (sans serveur, sans LLM).

  executer_plan(plan, profil)  rejoue un plan (1 à N scénarios combinés) avec un « responsable simulé »
                               qui accuse réception des alertes avec un certain délai (ou jamais)
  evaluer_plan(plan, run)      compare ce qui s'est passé à la vérité terrain (famille, niveau, appel)
  executer_batch(plans, ...)   fait tout cela sur de nombreux plans / profils / graines et renvoie des tables
  controle_regles()            vérifie la cohérence de rules.yaml (lint)

Le moteur ne voit jamais le nom des scénarios : il reçoit uniquement la télémétrie.
"""
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from rules_engine import MoteurRegles
from scenarios import SCENARIOS
from truck_sim import TruckState

DOSSIER = os.path.dirname(os.path.abspath(__file__))
NIV = {"AUCUN": 0, "INFO": 0, "WARNING": 1, "CRITIQUE": 2}
APPEL_RANG = {"aucun": 0, "differe": 1, "immediat": 2}

# Comportements possibles du destinataire : délai (min) avant d'accuser réception après un e-mail / après un appel
PROFILS = {
    "reactif": {"delai_email_min": 2, "delai_appel_min": 1},        # répond à l'e-mail en 2 min
    "lent": {"delai_email_min": 8, "delai_appel_min": 3},           # répond après 8 min (l'appel part avant)
    "decroche_apres_appel": {"delai_email_min": None, "delai_appel_min": 1},
    "absent": {"delai_email_min": None, "delai_appel_min": None},   # ne répond jamais → appels + relance
}


# ═════════════════════════════ Exécution ═════════════════════════════
def executer_plan(plan, seed=7, profil="absent", max_steps=None, moteur=None, decideur=None, debut=None):
    """Rejoue un plan. → dict(events, acks, scenario_log, steps, wall_s, journal[, decisions, memoire])

    decideur : (optionnel) decision.Decideur. S'il est fourni, les accusés de réception ne sont plus programmés d'après
               les canaux du moteur mais d'après les actions que la couche de décision a RÉELLEMENT exécutées.
    debut    : (optionnel) datetime de départ imposé (temps simulé reproductible, traité comme UTC)."""
    t0 = time.perf_counter()
    sim = TruckState(seed=seed, total_km=plan["total_km"])
    if debut is not None:
        sim.sim_now = debut
        sim.depart_dt = debut
    moteur = moteur or (decideur.moteur if decideur is not None else MoteurRegles())
    moteur.reinitialiser_tout()
    if decideur is not None:
        decideur.reinitialiser()
    if plan["elements"]:
        sim.lancer_plan(plan)
    prof = PROFILS[profil] if isinstance(profil, str) else profil
    acks_prevus, acks, evts = [], [], []
    max_steps = max_steps or plan["total_steps"]
    while sim.step_count < max_steps and not sim.is_finished:
        sim.step()
        payload = sim.to_dict()
        ts = datetime.fromisoformat(payload["timestamp"])
        # le responsable accuse réception si son délai est écoulé (avant l'évaluation de ce step)
        for a in [a for a in acks_prevus if a[0] <= ts]:
            acks_prevus.remove(a)
            etat = next((x for x in moteur.familles.values() if x["alerte_id"] == a[1]), None)
            if etat is not None and etat["regle_id"] != a[3]:
                continue          # l'accusé portait sur un niveau antérieur : l'aggravation n'est pas couverte
            if moteur.acquitter(a[1]):
                acks.append({"step": sim.step_count, "alerte_id": a[1], "via": a[2]})
                if decideur is not None:
                    decideur.reponse(a[1], a[2], ts, sim.step_count)
        nouveaux = moteur.evaluer(payload)
        if decideur is None:
            for e in nouveaux:
                if e["evenement"] == "RESOLU":
                    continue
                for canal, cle in (("email", "delai_email_min"), ("appel", "delai_appel_min")):
                    if canal in e["canaux"] and prof[cle] is not None:
                        acks_prevus.append((ts + timedelta(minutes=prof[cle]), e["alerte_id"], canal, e["regle_id"]))
        else:
            for d in decideur.etape(nouveaux, ts, sim.step_count):
                if d["evenement"] in ("RESOLU", "REPONSE"):
                    continue
                for a in d["actions_executees"]:
                    cle = "delai_email_min" if a["canal"] == "email" else "delai_appel_min"
                    if prof[cle] is not None:
                        acks_prevus.append((ts + timedelta(minutes=prof[cle]), d["alerte_id"], a["canal"], d["regle_detection"]))
        evts += nouveaux
        if sim.plan_termine and sim.step_count >= plan["fin_plan_step"]:
            break
    sortie = {"plan_id": plan["id"], "profil": profil if isinstance(profil, str) else "perso", "seed": seed,
            "events": evts, "acks": acks, "scenario_log": sim.scenario_log, "steps": sim.step_count,
            "wall_s": time.perf_counter() - t0, "erreurs_regles": list(moteur.erreurs[:5]),
            "journal": {c: [{**j, "ouverte": j["ouverte"].isoformat(), "fermee": j["fermee"].isoformat()} for j in js]
                        for c, js in moteur.journal.items()}}
    if decideur is not None:
        sortie["decisions"] = decideur.decisions
        sortie["memoire"] = decideur.finaliser()
        sortie["reponses"] = decideur.reponses
    return sortie


# ═════════════════════════════ Évaluation ═════════════════════════════
def _niveau_max(evts):
    return max([NIV.get(e["niveau"], 0) for e in evts if e["evenement"] != "RESOLU"] or [0])


def _nom_niveau(n):
    return {0: "AUCUN", 1: "WARNING", 2: "CRITIQUE"}[n]


def _appel_observe(evts):
    if any("appel" in e["canaux"] and e["evenement"] in ("OUVERTURE", "ESCALADE") for e in evts):
        return "immediat"
    if any(e["evenement"] == "APPEL_ESCALADE" for e in evts):
        return "differe"
    return "aucun"


def _appel_attendu(att, profil, famille="", delai_ack=None):
    """Un destinataire qui répond à l'e-mail AVANT le délai d'appel différé évite l'appel."""
    from catalogue import DELAI_APPEL_DIFFERE_MIN
    if att == "differe" and delai_ack is not None and delai_ack < DELAI_APPEL_DIFFERE_MIN.get(famille, 5):
        return "aucun"
    return att


def evaluer_plan(plan, run):
    """→ (lignes, resume) ; une ligne par (élément du plan × famille attendue)."""
    evts = run["events"]
    profil = run["profil"]
    lignes = []
    elems = plan["elements"]
    familles_ok = {"livraison"} if elems else set()
    crit_intervalles = []          # (famille, début, fin) des familles pouvant être CRITIQUES
    for e in elems:
        for a in e["attendu"]:
            familles_ok.add(a["famille"])
        familles_ok |= set(e["consequences"])
        for a in e["attendu"]:
            if a["niveau_max"] == "CRITIQUE":
                crit_intervalles.append((a["famille"], e["start_step"], e["fin_step"] + 20))
        for f in e["consequences"]:
            if f not in ("livraison", "temperature_moteur"):          # conséquences pouvant être critiques (ex. arrêt → sécurité)
                crit_intervalles.append((f, e["start_step"], e["fin_step"] + 20))

    for e in elems:
        for a in e["attendu"]:
            fam = a["famille"]
            fin = e["fin_step"] + 60
            suivants = [x["start_step"] for x in elems if x is not e and x["start_step"] > e["start_step"]
                        and any(b["famille"] == fam for b in x["attendu"])]
            if suivants:
                fin = min(fin, min(suivants))
            fen = [x for x in evts if x["famille"] == fam and e["start_step"] <= x["step"] <= fin]
            obs_n = obs_fen = _niveau_max(fen)
            avant = [x for x in evts if x["famille"] == fam and x["step"] < e["start_step"]]
            deja = bool(avant) and avant[-1]["evenement"] != "RESOLU"      # alerte déjà ouverte avant ce scénario (cause antérieure)
            if deja:
                obs_n = max(obs_n, NIV.get(avant[-1]["niveau"], 0))
            att_n = NIV[a["niveau_max"]]
            ouv = [x for x in fen if x["evenement"] == "OUVERTURE"]
            appels = [x for x in fen if "appel" in x["canaux"]]
            att_appel = _appel_attendu(a["appel"], profil, fam, PROFILS.get(profil, {}).get("delai_email_min"))
            obs_appel = _appel_observe(fen)
            if att_n == 0:
                statut = "FAUSSE_ALERTE" if obs_fen > 0 else "OK"      # une alerte héritée d'avant le scénario n'est pas une fausse alerte
            elif obs_n == 0:
                statut = "MANQUE"
            elif obs_n < att_n:
                statut = "SOUS_ESCALADE"
            elif obs_n > att_n:
                statut = "SUR_ESCALADE"
            else:
                statut = "OK"
            ligne = {
                "plan": plan["id"], "profil": profil, "seed": run["seed"], "instance": e["instance"],
                "scenario": e["scenario"], "famille": fam,
                "niveau_attendu": a["niveau_max"], "niveau_observe": _nom_niveau(obs_n), "statut_niveau": statut,
                "appel_attendu": att_appel, "appel_observe": obs_appel,
                "statut_appel": "OK" if att_appel == obs_appel else
                ("APPEL_MANQUANT" if APPEL_RANG[obs_appel] < APPEL_RANG[att_appel] else "APPEL_EN_TROP"),
                "delai_detection_steps": (ouv[0]["step"] - e["debut_anomalie_step"]) if ouv else None,
                "delai_appel_min": (round((appels[0]["step"] - ouv[0]["step"]) * 0.5, 1) if appels and ouv else None),
                "nb_appels": len(appels), "nb_evenements": len(fen), "deja_ouverte": deja,
                "regles": sorted({x["regle_id"] for x in fen}),
            }
            if a["appel"] != "aucun" and e["scenario"] and SCENARIOS[e["scenario"]].get("appels_attendus") and profil == "absent":
                att_nb = SCENARIOS[e["scenario"]]["appels_attendus"]
                ligne["nb_appels_attendu"] = att_nb
                ligne["statut_relance"] = "OK" if len(appels) == att_nb else f"ATTENDU_{att_nb}_OBSERVE_{len(appels)}"
            lignes.append(ligne)

    # alertes dans une famille qu'aucun scénario du plan n'explique
    fausses = []
    corr_ok = any(x[0] != y[0] and x[1] < y[2] and y[1] < x[2]
                  for i, x in enumerate(crit_intervalles) for y in crit_intervalles[i + 1:])
    for x in evts:
        if x["evenement"] == "RESOLU" or x["famille"] in familles_ok:
            continue
        if x["famille"] == "correlation" and corr_ok:
            continue
        fausses.append({"step": x["step"], "famille": x["famille"], "regle_id": x["regle_id"], "niveau": x["niveau"]})
    resume = {"plan": plan["id"], "profil": profil, "seed": run["seed"], "mode": plan["mode"],
              "scenarios": [e["scenario"] for e in elems], "fausses_alertes": fausses,
              "nb_evenements": len(evts), "nb_emails": sum("email" in x["canaux"] for x in evts),
              "nb_appels": sum("appel" in x["canaux"] for x in evts), "steps": run["steps"],
              "wall_s": round(run["wall_s"], 3), "erreurs_regles": run["erreurs_regles"],
              "correlation_observee": any(x["famille"] == "correlation" for x in evts)}
    return lignes, resume


def executer_batch(plans, profils=("absent",), seeds=(7,), verbeux=True):
    """→ (lignes, resumes, runs). `runs` garde les événements (pour générer les textes ensuite)."""
    toutes, resumes, runs = [], [], {}
    t0 = time.perf_counter()
    for i, plan in enumerate(plans, 1):
        for profil in profils:
            for seed in seeds:
                run = executer_plan(plan, seed=seed, profil=profil)
                lignes, res = evaluer_plan(plan, run)
                toutes += lignes
                resumes.append(res)
                runs[(plan["id"], profil, seed)] = run
        if verbeux and i % 10 == 0:
            print(f"  {i}/{len(plans)} plans — {time.perf_counter() - t0:.1f} s")
    return toutes, resumes, runs


# ═════════════════════════════ Synthèse ═════════════════════════════
def synthese(lignes, resumes):
    """Indicateurs globaux (dict) pour le rapport."""
    pos = [l for l in lignes if l["niveau_attendu"] != "AUCUN"]
    neg = [l for l in lignes if l["niveau_attendu"] == "AUCUN"]
    pct = lambda a, b: round(100.0 * a / b, 1) if b else None
    delais = [l["delai_detection_steps"] * 0.5 for l in pos if l["delai_detection_steps"] is not None]
    normaux = [r for r in resumes if r["mode"] == "normal"]
    return {
        "nb_lignes_attendues": len(lignes), "nb_plans": len({r["plan"] for r in resumes}),
        "detection_%": pct(sum(l["niveau_observe"] != "AUCUN" for l in pos), len(pos)),
        "niveau_exact_%": pct(sum(l["statut_niveau"] == "OK" for l in lignes), len(lignes)),
        "sur_escalades": sum(l["statut_niveau"] == "SUR_ESCALADE" for l in lignes),
        "sous_escalades_ou_manques": sum(l["statut_niveau"] in ("SOUS_ESCALADE", "MANQUE") for l in lignes),
        "fausses_alertes_sur_benins": sum(l["statut_niveau"] == "FAUSSE_ALERTE" for l in neg), "nb_benins": len(neg),
        "appel_exact_%": pct(sum(l["statut_appel"] == "OK" for l in lignes), len(lignes)),
        "appels_manquants": sum(l["statut_appel"] == "APPEL_MANQUANT" for l in lignes),
        "appels_en_trop": sum(l["statut_appel"] == "APPEL_EN_TROP" for l in lignes),
        "delai_detection_moyen_min": round(sum(delais) / len(delais), 2) if delais else None,
        "delai_detection_max_min": max(delais) if delais else None,
        "plans_avec_fausses_alertes": sum(bool(r["fausses_alertes"]) for r in resumes),
        "fausses_alertes_total": sum(len(r["fausses_alertes"]) for r in resumes),
        "trajets_normaux": len(normaux), "alertes_sur_trajets_normaux": sum(r["nb_evenements"] for r in normaux),
        "temps_moyen_par_plan_s": round(sum(r["wall_s"] for r in resumes) / max(1, len(resumes)), 3),
    }


# ═════════════════════════════ Contrôle de cohérence de rules.yaml ═════════════════════════════
def controle_regles(chemin=None):
    """Vérifie rules.yaml. → liste de problèmes (vide = OK). Aucune règle ne doit mentionner un scénario."""
    import yaml
    chemin = chemin or os.path.join(DOSSIER, "rules.yaml")
    texte = open(chemin, encoding="utf-8").read()
    data = yaml.safe_load(texte)
    texte = "\n".join(l for l in texte.splitlines() if not l.lstrip().startswith(("#", "impact:")))   # commentaires et noms de fonctions d'impact exclus
    regles, pb = data["regles"], []
    requis = ("id", "nom", "famille", "domaine", "niveau", "gravite", "condition", "capteur", "valeur", "seuil",
              "description", "action", "destinataires", "canaux")
    ids = Counter(r.get("id") for r in regles)
    for i, n in ids.items():
        if n > 1:
            pb.append(f"identifiant dupliqué : {i}")
    par_fam = defaultdict(list)
    for r in regles:
        manque = [c for c in requis if c not in r]
        if manque:
            pb.append(f"{r.get('id')}: champs manquants {manque}")
            continue
        par_fam[r["famille"]].append(r)
        if r["niveau"] not in ("WARNING", "CRITIQUE"):
            pb.append(f"{r['id']}: niveau invalide {r['niveau']}")
        if r["niveau"] == "CRITIQUE" and "email" not in r["canaux"]:
            pb.append(f"{r['id']}: une alerte CRITIQUE doit prévenir par e-mail")
        if r.get("appel_apres_min") is not None and r["niveau"] != "CRITIQUE":
            pb.append(f"{r['id']}: un appel n'est autorisé que pour une alerte CRITIQUE")
        if r.get("appel_si") and r.get("appel_apres_min") is None:
            pb.append(f"{r['id']}: appel_si sans appel_apres_min")
        if r["niveau"] == "CRITIQUE" and r.get("appel_apres_min") is None:
            pb.append(f"(info) {r['id']}: CRITIQUE sans appel — volontaire ? (e-mail seul)")
        try:
            compile(r["condition"], r["id"], "eval")
        except SyntaxError as e:
            pb.append(f"{r['id']}: condition invalide ({e})")
    for fam, rs in par_fam.items():
        gr = [r["gravite"] for r in rs]
        if len(set(gr)) != len(gr):
            pb.append(f"famille {fam}: gravités dupliquées {gr}")
        rs = sorted(rs, key=lambda r: r["gravite"])
        niv = [NIV[r["niveau"]] for r in rs]
        if niv != sorted(niv):
            pb.append(f"famille {fam}: le niveau ne doit pas baisser quand la gravité monte")
    noms = [n.lower() for n in SCENARIOS]
    for n in noms:
        if re.search(rf"\b{re.escape(n)}\b", texte.lower()):
            pb.append(f"rules.yaml mentionne le scénario « {n} » : une règle ne doit dépendre que des capteurs")
    m = MoteurRegles(chemin)                      # toutes les variables utilisées existent-elles ?
    run = executer_plan({"id": "lint", "mode": "normal", "seed": 0, "total_km": 60.0, "total_steps": 120,
                         "mission": {}, "elements": [], "fin_plan_step": 40}, moteur=m)
    for e in run["erreurs_regles"]:
        pb.append(f"erreur d'évaluation : {e}")
    return pb


def sauvegarder(rapport, fichier=None):
    fichier = fichier or os.path.join(DOSSIER, "rapport_banc_essai.json")
    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(rapport, f, ensure_ascii=False, indent=2, default=str)
    return fichier
