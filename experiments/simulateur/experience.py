"""
experience.py — Exécute l'expérience « 15 scénarios », produit le JSON, le prompt Markdown pour Claude,
valide l'évaluation de Claude et journalise le tout dans MLflow (DagsHub).

  executer_experience()      rejoue les 15 scénarios seuls + les groupes (ordres différents) → dict « resultat »
  valider_json(resultat)     vérifie la structure du JSON (schéma 1.0)
  metriques(resultat)        indicateurs chiffrés extraits des données réelles
  exporter(resultat)         écrit resultats.json, prompt_claude.md et copie les configs → dossier de l'expérience
  valider_evaluation(ev, id) contrôle l'évaluation de Claude (une seule pour toute l'expérience)
  enregistrer_evaluation()   sauve evaluation_claude.json et (option) la journalise dans le MÊME run MLflow
  mlflow_enregistrer()       Parameters / Metrics / Tags / Artifacts de l'expérience
"""
import hashlib
import json
import os
import shutil
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone

import yaml

import banc_essai
import notif_llm
import planificateur
import qualite_contexte
import scenarios as catalogue_scenarios
from decision import ACTIONS, Decideur, charger_config, controle_config, iso_utc
from rules_engine import MoteurRegles

DOSSIER = os.path.dirname(os.path.abspath(__file__))
CHEMIN_EXPERIENCE = os.path.join(DOSSIER, "experience_15.yaml")
DOSSIER_RESULTATS = os.path.join(DOSSIER, "resultats_experiences")
SCHEMA_VERSION = "1.0"
INDICATEURS = ("quality", "timing", "sequencing", "memory_usage")
# Jugement par TEXTE (prompt du test réduit uniquement) → note 0..1 comparable au code_score
CONVERSION_JUGEMENT = {"excellent": 0.9, "bon": 0.8, "acceptable": 0.7, "faible": 0.5}
POIDS_EVAL = {"quality": 0.35, "timing": 0.25, "sequencing": 0.20, "memory_usage": 0.20}


# ═════════════════════════════ Configuration ═════════════════════════════
def charger_experience(chemin=None):
    with open(chemin or CHEMIN_EXPERIENCE, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_chemin"] = chemin or CHEMIN_EXPERIENCE
    return cfg


def controle_experience(cfg, sous_ensemble=None):
    """Cohérence de experience_15.yaml → liste de problèmes (vide = OK).
    sous_ensemble : liste d'identifiants (ex. ["S03", "S08"]) pour un test réduit : on vérifie seulement que ces
    identifiants existent ; les contrôles « 15 scénarios » et « couverture complète » ne s'appliquent plus."""
    p = []
    ids = [s["id"] for s in cfg["scenarios"]]
    if len(ids) != len(set(ids)):
        p.append("identifiants de scénarios en double")
    if sous_ensemble is not None:
        inconnus = [i for i in sous_ensemble if i not in ids]
        if inconnus:
            p.append(f"sous_ensemble : identifiants inconnus {inconnus}")
        if not sous_ensemble:
            p.append("sous_ensemble vide")
        if len(set(sous_ensemble)) != len(sous_ensemble):
            p.append("sous_ensemble : identifiants en double")
        cfg = {**cfg, "scenarios": [s for s in cfg["scenarios"] if s["id"] in sous_ensemble], "groupes": []}
    elif len(ids) != 15:
        p.append(f"{len(ids)} scénarios (la phase 1 en attend 15)")
    for s in cfg["scenarios"]:
        if s["scenario"] not in catalogue_scenarios.SCENARIOS:
            p.append(f"{s['id']} : scénario inconnu {s['scenario']}")
        if s["profil"] not in banc_essai.PROFILS:
            p.append(f"{s['id']} : profil inconnu {s['profil']}")
        for t in s.get("couverture", []):
            if t not in cfg["dimensions_couverture"]:
                p.append(f"{s['id']} : étiquette de couverture inconnue {t}")
    for g in cfg.get("groupes", []):
        for ordre in g["ordres"]:
            for i in ordre:
                if i not in ids:
                    p.append(f"{g['id']} : scénario {i} absent de la liste")
        if g["mode"] not in ("sequence", "chevauchement"):
            p.append(f"{g['id']} : mode inconnu {g['mode']}")
    if sous_ensemble is None:
        couverts = {t for s in cfg["scenarios"] for t in s.get("couverture", [])}
        for t in cfg["dimensions_couverture"]:
            if t not in couverts:
                p.append(f"dimension non couverte : {t}")
    return p


def _hash_fichier(chemin):
    with open(chemin, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


# ═════════════════════════════ Exécution ═════════════════════════════
def _chronologie(run, decideur_decisions):
    """Ordre RÉEL des évènements : évènements du moteur, décisions, accusés de réception, triés par step."""
    lignes = []
    for e in run["events"]:
        lignes.append({"step": e["step"], "t": e["timestamp"], "type": "evenement_moteur", "alerte_id": e["alerte_id"],
                       "evenement": e["evenement"], "niveau": e["niveau"], "regle": e["regle_id"], "_o": 0})
    for d in decideur_decisions:
        lignes.append({"step": d["step"], "t": d["timestamp"], "type": "decision", "alerte_id": d["alerte_id"],
                       "decision_id": d["decision_id"], "action": d["action"], "regle_decision": d["regles"]["gagnante"], "_o": 1})
    for a in run.get("reponses", []):
        lignes.append({"step": a["step"], "t": a["timestamp"], "type": "reponse", "alerte_id": a["alerte_id"],
                       "canal": a["canal"], "_o": 2})
    lignes.sort(key=lambda x: (x["step"], x["_o"]))
    for x in lignes:
        x.pop("_o")
    return lignes


def _anomalies(decisions, memoire):
    """Détection automatique de situations suspectes (aide l'évaluateur ; ne remplace pas son jugement)."""
    an = []
    par_alerte = defaultdict(list)
    for d in decisions:
        par_alerte[d["alerte_id"]].append(d)
    for a, ds in par_alerte.items():
        rep = memoire.get(a, {}).get("reponse")
        if rep:
            for d in ds:
                if d["timestamp"] > rep["timestamp"] and d["evenement"] not in ("RESOLU", "REPONSE") and d["actions_executees"]:
                    an.append({"type": "action_apres_reponse", "alerte_id": a, "decision_id": d["decision_id"],
                               "detail": f"action {d['action']} exécutée après la réponse de {rep['timestamp']}"})
        vus = Counter()
        for d in ds:
            for x in d["actions_executees"]:
                vus[(d["step"], x["canal"])] += 1
        for (step, canal), n in vus.items():
            if n > 1:
                an.append({"type": "action_dupliquee", "alerte_id": a, "detail": f"{n} actions {canal} au step {step}"})
        crit = [d for d in ds if d["niveau"] == "CRITIQUE" and d["evenement"] in ("OUVERTURE", "ESCALADE")]
        if crit and not any(d["actions_executees"] for d in ds) and not rep:
            an.append({"type": "critique_sans_action", "alerte_id": a, "detail": "alerte critique sans e-mail ni appel et sans réponse"})
        if any(d["action"] == "WAIT" and d.get("attente") and d["attente"].get("issue") for d in ds):
            an.append({"type": "attente_non_resolue", "alerte_id": a, "detail": "WAIT jamais conclu avant la fin du rejeu"})
    for d in decisions:
        for e in d.get("erreurs", []):
            an.append({"type": "erreur_regle", "decision_id": d["decision_id"], "detail": e})
        if not d["regles"]["appliquees"]:
            an.append({"type": "aucune_regle", "decision_id": d["decision_id"], "detail": "aucune règle de décision applicable"})
    return an


def _stats_run(decisions):
    c = Counter(d["action"] for d in decisions)
    delais = []
    ouvertures = {}
    for d in decisions:
        ouvertures.setdefault(d["alerte_id"], d["timestamp"])
    for a, t0 in ouvertures.items():
        premiere = next((d for d in decisions if d["alerte_id"] == a and d["actions_executees"]), None)
        if premiere:
            fmt = "%Y-%m-%dT%H:%M:%SZ"
            delais.append((datetime.strptime(premiere["timestamp"], fmt) - datetime.strptime(t0, fmt)).total_seconds() / 60.0)
    return {"n_decisions": len(decisions), "actions": dict(c), "n_alertes": len(ouvertures),
            "delai_premiere_action_min": [round(x, 2) for x in delais]}


def _lancer(decideur, plan, profil, seed, debut, run_id, type_run, scen_ids, ordre):
    run = banc_essai.executer_plan(plan, seed=seed, profil=profil, decideur=decideur, debut=debut)
    decisions = run["decisions"]
    return {
        "run_id": run_id, "type": type_run, "profil": profil, "seed": seed, "ordre": ordre, "scenarios": scen_ids,
        "plan": {"id": plan["id"], "mode": plan["mode"], "total_km": plan["total_km"],
                 "elements": [{"instance": e["instance"], "scenario": e["scenario"], "start_step": e["start_step"],
                               "fin_step": e["fin_step"]} for e in plan["elements"]]},
        "debut_simule": iso_utc(debut), "steps": run["steps"],
        "chronologie": _chronologie(run, decisions), "decisions": decisions, "reponses": run["reponses"],
        "memoire_finale": run["memoire"], "erreurs_moteur": run["erreurs_regles"],
        "anomalies": _anomalies(decisions, run["memoire"]), "stats": _stats_run(decisions),
    }


def _executer_experience_interne(cfg_exp=None, utiliser_llm=False, modele=None, systeme_email=None, systeme_appel=None,
                        prompt_id="defaut", groupes=True, seed_decalage=0, sous_ensemble=None, nom_dossier=None):
    """Rejoue l'expérience complète. → dict « resultat » (schéma 1.0), sans rien écrire sur le disque.

    sous_ensemble : liste d'identifiants (["S03", "S08", "S14"]) → TEST RÉDUIT : seuls ces scénarios sont rejoués
                    (dans cet ordre), sans groupes ; le prompt Claude devient « à l'aveugle » (scores du code masqués)
                    et demande un jugement par texte. None (défaut) = expérience complète des 15 scénarios.
    nom_dossier   : nom imposé du dossier de sortie (ex. "EXP-GROQ-TEST") au lieu de l'identifiant d'expérience.
                    Si ce dossier existe déjà, il est renommé en « <nom>__ancien_<horodatage> » (rien n'est écrasé)."""
    cfg_exp = cfg_exp or charger_experience()
    cfg_dec = charger_config()
    problemes = controle_experience(cfg_exp, sous_ensemble) + controle_config(cfg_dec)
    if problemes:
        raise ValueError("configuration invalide : " + " | ".join(problemes))
    debut = datetime.strptime(cfg_exp["experience"]["debut_simule"], "%Y-%m-%dT%H:%M:%SZ")
    par_id = {s["id"]: s for s in cfg_exp["scenarios"]}
    if sous_ensemble is not None:                                     # test réduit : ordre donné, pas de groupes
        cfg_exp = {**cfg_exp, "scenarios": [par_id[i] for i in sous_ensemble], "groupes": []}
        groupes = False
    moteur = MoteurRegles()
    decideur = Decideur(moteur, cfg=cfg_dec, utiliser_llm=utiliser_llm, modele=modele, systeme_email=systeme_email,
                        systeme_appel=systeme_appel, prompt_id=prompt_id)
    runs, erreurs = [], []
    ex = cfg_exp["experience"]
    for s in cfg_exp["scenarios"]:                                    # 1) chaque scénario seul
        try:
            plan = planificateur.planifier([s["scenario"]], mode="sequence", total_km=ex["total_km_separe"], seed=s["seed"] + seed_decalage)
            runs.append(_lancer(decideur, plan, s["profil"], s["seed"] + seed_decalage, debut, f"R-{s['id']}", "separe",
                                [s["id"]], [s["id"]]))
        except Exception as e:
            erreurs.append({"run": s["id"], "erreur": f"{type(e).__name__}: {e}"})
    if groupes:                                                       # 2) groupes, plusieurs ordres
        for g in cfg_exp.get("groupes", []):
            for k, ordre in enumerate(g["ordres"], 1):
                rid = f"R-{g['id']}-{chr(64 + k)}"
                try:
                    noms = [par_id[i]["scenario"] for i in ordre]
                    plan = planificateur.planifier(noms, mode=g["mode"], total_km=ex["total_km_groupe"], seed=g["seed"] + seed_decalage)
                    if g["mode"] == "sequence":                       # on impose l'ordre donné
                        plan = planificateur.planifier(noms, mode="sequence", total_km=ex["total_km_groupe"], seed=g["seed"] + seed_decalage, melanger=False)
                    runs.append(_lancer(decideur, plan, g["profil"], g["seed"] + seed_decalage, debut, rid, "groupe", list(ordre), list(ordre)))
                except Exception as e:
                    erreurs.append({"run": rid, "erreur": f"{type(e).__name__}: {e}"})
    h_dec = _hash_fichier(cfg_dec["_chemin"])
    h_reg = _hash_fichier(os.path.join(DOSSIER, "rules.yaml"))
    h_exp = _hash_fichier(cfg_exp["_chemin"])
    maintenant = datetime.now(timezone.utc)
    exp_id = f"EXP-{maintenant.strftime('%Y%m%d-%H%M%S')}-{h_dec[:4]}{h_reg[:2]}"
    llm_actif = decideur.utiliser_llm
    resultat = {
        "schema_version": SCHEMA_VERSION, "experiment_id": exp_id, "cree_le": iso_utc(maintenant.replace(tzinfo=None)),
        "fuseau": "UTC (le temps simulé est traité comme UTC ; départ imposé pour la reproductibilité)",
        "configuration": {
            "versions": {"decisions_yaml": h_dec, "rules_yaml": h_reg, "experience_yaml": h_exp},
            "llm": {"actif": llm_actif, "modele": (modele or notif_llm.MODELE) if llm_actif else "gabarit", "prompt_id": prompt_id,
                    "prompt_email_hash": hashlib.sha256((systeme_email or notif_llm.SYSTEME_EMAIL).encode()).hexdigest()[:12],
                    "prompt_appel_hash": hashlib.sha256((systeme_appel or notif_llm.SYSTEME_APPEL).encode()).hexdigest()[:12]},
            "priorites": cfg_dec["priorites"], "departage": cfg_dec["departage"],
            "qualite": {k: cfg_dec["qualite"][k] for k in cfg_dec["qualite"]}, "seuils": cfg_dec["seuils"],
            "temps": cfg_dec["temps"], "contraintes": cfg_dec["contraintes"], "politique_escalade": moteur.politique,
            "regles_decision": [{"id": r["id"], "nom": r["nom"], "priorite": r["priorite"], "action": r["action"],
                                 "quand": r["quand"]} for r in cfg_dec["regles"]],
            "experience": ex, "dimensions_couverture": cfg_exp["dimensions_couverture"],
            "sous_ensemble": list(sous_ensemble) if sous_ensemble is not None else None,
            "prompt_claude": {"type": "test_reduit" if sous_ensemble is not None else "complet",
                              "aveugle": sous_ensemble is not None, "jugements_par_texte": sous_ensemble is not None},
        },
        "nom_dossier": nom_dossier,
        "scenarios": [{k: s[k] for k in ("id", "scenario", "profil", "seed", "objectif", "couverture", "comportement_attendu")}
                      for s in cfg_exp["scenarios"]],
        "groupes": cfg_exp.get("groupes", []),
        "runs": runs, "erreurs": erreurs,
    }
    resultat["comparaison_ordres"] = comparer_ordres(runs)
    resultat["resume"] = metriques(resultat)
    return resultat


def executer_experience(cfg_exp=None, utiliser_llm=False, modele=None, systeme_email=None, systeme_appel=None,
                        prompt_id="defaut", groupes=True, seed_decalage=0, sous_ensemble=None, nom_dossier=None):
    """Même contrat que la v4. En v5, la qualité du texte passe par `qualite_contexte` (5e dimension + plafond de défauts)
    si decisions.yaml → qualite.adequation.actif = true ; décision.py n'est pas modifié (voir qualite_contexte.py)."""
    cfg_dec = charger_config()
    problemes = qualite_contexte.controle_config_v5(cfg_dec)
    if problemes:
        raise ValueError("configuration invalide : " + " | ".join(problemes))
    notif_llm.reinitialiser_robustesse()                       # un coupe-circuit d'un essai précédent ne doit pas fausser celui-ci
    qualite_contexte.JOURNAL.clear()
    try:
        with qualite_contexte.active(cfg_dec) as v5:
            qualite_contexte.JOURNALISER = v5
            res = _executer_experience_interne(cfg_exp, utiliser_llm, modele, systeme_email, systeme_appel, prompt_id,
                                               groupes, seed_decalage, sous_ensemble, nom_dossier)
        res["configuration"]["qualite_version"] = "v5" if v5 else "v4"
        if v5:                                                 # alerte derrière chaque texte : sert à recalculer les scores (rescorer_textes.py)
            res["evenements_textes"] = qualite_contexte.associer(res)
    finally:
        qualite_contexte.JOURNALISER = False
        qualite_contexte.JOURNAL.clear()
    return res


def comparer_ordres(runs):
    """Pour les groupes ayant plusieurs ordres : mêmes alertes, mêmes actions ? Sinon, où l'ordre a changé la décision."""
    par_groupe = defaultdict(list)
    for r in runs:
        if r["type"] == "groupe":
            par_groupe[r["run_id"].rsplit("-", 1)[0]].append(r)
    sortie = []
    for g, rs in par_groupe.items():
        if len(rs) < 2:
            continue
        def resume(r):
            c = Counter()
            for d in r["decisions"]:
                c[(d["famille"], d["action"])] += 1
            return c
        a, b = resume(rs[0]), resume(rs[1])
        diffs = []
        for cle in sorted(set(a) | set(b)):
            if a[cle] != b[cle]:
                diffs.append({"famille": cle[0], "action": cle[1], rs[0]["run_id"]: a[cle], rs[1]["run_id"]: b[cle]})
        sortie.append({"groupe": g, "ordres": {r["run_id"]: r["ordre"] for r in rs},
                       "identiques": not diffs, "differences": diffs,
                       "actions_par_ordre": {r["run_id"]: dict(Counter(d["action"] for d in r["decisions"])) for r in rs}})
    return sortie


# ═════════════════════════════ Métriques ═════════════════════════════
def metriques(resultat):
    """Indicateurs chiffrés tirés des données réelles du rejeu (aucune valeur inventée)."""
    decisions = [d for r in resultat["runs"] for d in r["decisions"]]
    m = {"n_runs": len(resultat["runs"]), "n_decisions": len(decisions),
         "n_alertes": sum(r["stats"]["n_alertes"] for r in resultat["runs"])}
    c = Counter(d["action"] for d in decisions)
    for a in ACTIONS:
        m[f"action_{a}"] = c.get(a, 0)
    textes = [x for d in decisions for x in d["actions_executees"]]
    m["n_textes"] = len(textes)
    for dim in ("urgence", "clarte", "pertinence", "fiabilite", "globale"):
        v = [x["qualite_texte"][dim] for x in textes]
        m[f"qualite_{dim}_moy"] = round(statistics.mean(v), 4) if v else None
    v = [x["qualite_texte"]["globale"] for x in textes]
    m["qualite_globale_min"] = round(min(v), 4) if v else None
    v5 = [(x.get("details_qualite") or {}).get("_v5") for x in textes]
    v5 = [z for z in v5 if z]
    m["qualite_adequation_moy"] = round(statistics.mean(z["adequation"] for z in v5), 4) if v5 else None
    m["nb_textes_avec_defaut"] = sum(1 for z in v5 if z["defauts"])
    m["taux_texte_llm"] = round(sum(1 for x in textes if x["texte"]["source"] == "llm") / len(textes), 4) if textes else None
    m["nb_replis_gabarit"] = sum(1 for x in textes for e in x["essais"] if e.get("erreur") == "repli après qualité insuffisante")
    m["nb_regenerations"] = sum(max(0, len(x["essais"]) - 1) for x in textes)
    lat = [x["latence_s"] for x in textes if x["texte"]["source"] == "llm"]
    m["latence_llm_moy_s"] = round(statistics.mean(lat), 3) if lat else None
    delais = [x for r in resultat["runs"] for x in r["stats"]["delai_premiere_action_min"]]
    m["delai_premiere_action_moy_min"] = round(statistics.mean(delais), 3) if delais else None
    m["delai_premiere_action_max_min"] = round(max(delais), 3) if delais else None
    crit = []
    for d in decisions:
        if d["niveau"] == "CRITIQUE" and d["evenement"] in ("OUVERTURE", "ESCALADE") and d["actions_executees"]:
            crit.append(0.0)
    m["nb_decisions_critiques_executees"] = len(crit)
    waits = [d for d in decisions if d["action"] == "WAIT"]
    m["nb_wait"] = len(waits)
    m["nb_wait_abouti_a_envoi"] = sum(1 for d in decisions if d.get("attente_terminee") and d["actions_executees"])
    m["nb_wait_abandonnes"] = sum(1 for d in decisions if d.get("attente_terminee") and d["regles"]["gagnante"] == "D-32")
    m["nb_wait_annules"] = sum(1 for d in decisions if d.get("attente_terminee") and d["action"] == "NO_ACTION"
                               and d["regles"]["gagnante"] != "D-32")
    m["nb_conflits_regles"] = sum(1 for d in decisions if any(p["action"] != d["action"] for p in d["regles"]["resolution"]["perdantes"]))
    m["nb_departages"] = sum(1 for d in decisions if d["regles"]["resolution"]["mode"].startswith("departage"))
    m["nb_sans_regle"] = sum(1 for d in decisions if d["regles"]["resolution"]["mode"] == "aucune_regle")
    m["nb_contraintes_appliquees"] = sum(1 for d in decisions if d.get("contrainte")) + sum(
        1 for d in decisions for rv in d.get("reevaluations", []) if rv.get("contrainte"))
    m["nb_reponses"] = sum(len(r["reponses"]) for r in resultat["runs"])
    m["nb_appels_annules"] = sum(1 for d in decisions if d.get("appel_annule"))
    m["nb_appels"] = sum(1 for d in decisions for x in d["actions_executees"] if x["canal"] == "appel")
    m["nb_emails"] = sum(1 for d in decisions for x in d["actions_executees"] if x["canal"] == "email")
    an = Counter(a["type"] for r in resultat["runs"] for a in r["anomalies"])
    m["nb_anomalies"] = sum(an.values())
    for k, v in an.items():
        m[f"anomalie_{k}"] = v
    m["nb_erreurs_run"] = len(resultat["erreurs"])
    m["ordres_identiques"] = sum(1 for o in resultat["comparaison_ordres"] if o["identiques"])
    m["ordres_differents"] = sum(1 for o in resultat["comparaison_ordres"] if not o["identiques"])
    return m


# ═════════════════════════════ Validation du JSON ═════════════════════════════
CLES_DECISION = ("decision_id", "step", "timestamp", "alerte_id", "evenement", "niveau", "features", "regles", "action",
                 "actions_executees", "memoire", "evenements_simultanes")


def valider_json(resultat):
    """Contrôle structurel du JSON (schéma 1.0) → liste de problèmes (vide = valide)."""
    p = []
    for k in ("schema_version", "experiment_id", "configuration", "scenarios", "runs", "resume", "comparaison_ordres"):
        if k not in resultat:
            p.append(f"clé manquante : {k}")
    if p:
        return p
    try:
        json.dumps(resultat)
    except (TypeError, ValueError) as e:
        return [f"non sérialisable en JSON : {e}"]
    if resultat["schema_version"] != SCHEMA_VERSION:
        p.append("version de schéma inattendue")
    for r in resultat["runs"]:
        for d in r["decisions"]:
            for k in CLES_DECISION:
                if k not in d:
                    p.append(f"{r['run_id']}/{d.get('decision_id')} : clé manquante {k}")
            if d.get("action") not in ACTIONS:
                p.append(f"{d.get('decision_id')} : action invalide {d.get('action')}")
            rg = d.get("regles", {})
            for k in ("appliquees", "gagnante", "priorite", "resolution", "raison"):
                if k not in rg:
                    p.append(f"{d.get('decision_id')} : regles.{k} manquant")
            if rg.get("priorite") is not None and rg["priorite"] not in (1, 2, 3, 4, 5):
                p.append(f"{d.get('decision_id')} : priorité hors 1..5")
            if d["action"] == "WAIT" and not d.get("attente"):
                p.append(f"{d['decision_id']} : WAIT sans description de l'attente")
            if d["action"] == "NO_ACTION" and not rg.get("raison"):
                p.append(f"{d['decision_id']} : NO_ACTION sans raison")
            q = d.get("qualite")
            if q:
                for k in ("urgence", "clarte", "pertinence", "fiabilite", "globale"):
                    if not (0.0 <= q[k] <= 1.0):
                        p.append(f"{d['decision_id']} : qualité.{k} hors 0..1")
    return p


# ═════════════════════════════ Version compacte des données (pour le prompt) ═════════════════════════════
def donnees_compactes(resultat, aveugle=False, tous_les_textes=False):
    """Version réduite du JSON pour le prompt Claude (le fichier resultats.json reste COMPLET).
    Mêmes identifiants (decision_id, alerte_id, run_id) ; les textes complets ne sont gardés que pour les appels,
    le premier e-mail de chaque run et tout texte de qualité < 0.90.
    aveugle=True : masque TOUS les scores de qualité calculés par le code (évaluation indépendante, pour valider ces scores).
    tous_les_textes=True : inclut chaque texte exécuté (nécessaire pour un jugement par texte)."""
    regles = {r["id"]: {"nom": r["nom"], "priorite": r["priorite"], "action": r["action"], "quand": r["quand"]}
              for r in resultat["configuration"]["regles_decision"]}
    runs = []
    for r in resultat["runs"]:
        decs, textes, premier_email = [], [], False
        for d in r["decisions"]:
            f = d["features"]
            q = d.get("qualite")
            ligne = {"id": d["decision_id"], "step": d["step"], "t": d["timestamp"][11:19], "alerte": d["alerte_id"],
                     "ev": d["evenement"], "niv": d["niveau"], "det": d["regle_detection"], "action": d["action"],
                     "regle": d["regles"]["gagnante"], "prio": d["regles"]["priorite"],
                     "appliquees": [x["id"] for x in d["regles"]["appliquees"]],
                     "mode_resolution": d["regles"]["resolution"]["mode"],
                     "executees": [a["canal"] for a in d["actions_executees"]]}
            if not aveugle:
                ligne["q"] = None if not q else [q["urgence"], q["clarte"], q["pertinence"], q["fiabilite"], q["globale"]]
            perd = [f"{p['id']}→{p['action']}" for p in d["regles"]["resolution"]["perdantes"] if p["action"] != d["action"]]
            if perd:
                ligne["perdantes_actions_differentes"] = perd
            for k in ("confirmation", "attente_steps", "nb_appels", "reponse_recue", "depuis_dernier_email_min", "depuis_dernier_appel_min"):
                if f.get(k) not in (None, False, 0, 0.0, 9999.0):
                    ligne[k] = f[k]
            if d.get("attente"):
                ligne["attend"] = d["attente"]["attend"]
            if d.get("attente_terminee"):
                ligne["attente_terminee_min"] = d["attente_terminee"]["duree_attente_min"]
            if d.get("contrainte"):
                ligne["contrainte"] = d["contrainte"]["type"]
            if d.get("appel_planifie"):
                ligne["appel_planifie_apres_min"] = d["appel_planifie"]["apres_min"]
            if d.get("appel_annule"):
                ligne["appel_annule"] = True
            if d.get("memoire") and d["memoire"].get("apres"):
                ligne["statut_memoire"] = d["memoire"]["apres"]["statut"]
            if d.get("evenements_simultanes"):
                ligne["simultanes"] = d["evenements_simultanes"]
            decs.append(ligne)
            for a in d["actions_executees"]:
                garder = (tous_les_textes or a["canal"] == "appel" or a["qualite_texte"]["globale"] < 0.90
                          or (a["canal"] == "email" and not premier_email))
                if a["canal"] == "email":
                    premier_email = True
                if garder:
                    t = a["texte"]
                    ligne_t = {"decision": d["decision_id"], "canal": a["canal"], "source": t["source"],
                               "texte": (t.get("objet", "") + "\n" + t.get("corps", "")).strip() if a["canal"] == "email" else t["script"]}
                    if not aveugle:
                        ligne_t.update({"qualite": a["qualite_texte"], "problemes": a["details_qualite"]})
                    textes.append(ligne_t)
        runs.append({"run": r["run_id"], "type": r["type"], "profil": r["profil"], "ordre": r["ordre"], "steps": r["steps"],
                     "plan": [(e["scenario"], e["start_step"]) for e in r["plan"]["elements"]],
                     "decisions": decs, "reponses": [(x["alerte_id"], x["canal"], x["timestamp"][11:19]) for x in r["reponses"]],
                     "memoire_finale": {a: {"statut": m["statut"], "emails": m["nb_emails"], "appels": m["nb_appels"], "famille": m["famille"]}
                                        for a, m in r["memoire_finale"].items()},
                     "anomalies": r["anomalies"], "textes": textes})
    leg_q = {} if aveugle else {"q": "[urgence, clarté, pertinence, fiabilité, globale] du texte (0-1)"}
    return {"experiment_id": resultat["experiment_id"], "legende": {
        **leg_q, "prio": "priorité de la règle gagnante (1 = haute)",
        "det": "règle de DÉTECTION (rules.yaml) qui a produit l'évènement", "regle": "règle de DÉCISION gagnante (decisions.yaml)",
        "appliquees": "toutes les règles de décision applicables", "executees": "canaux réellement utilisés"},
        "regles_decision": regles, "runs": runs, "comparaison_ordres": resultat["comparaison_ordres"], "erreurs": resultat["erreurs"]}


# ═════════════════════════════ Prompt Markdown pour Claude ═════════════════════════════
def construire_prompt_md(resultat, donnees="compact"):
    m = resultat["resume"]
    cfg = resultat["configuration"]
    exp_id = resultat["experiment_id"]
    reduit = cfg.get("sous_ensemble") is not None          # test réduit : prompt à l'aveugle + jugement par texte
    if reduit:
        m = {k: v for k, v in m.items() if not k.startswith("qualite_")}
    L = []
    L.append(f"# Évaluation de l'expérience TruckMind — {exp_id}\n")
    L.append("## 1. Ton rôle\n")
    if reduit:
        L.append("Tu es l'évaluateur d'un **TEST RÉDUIT** d'un système de décision de notifications pour une flotte de camions "
                 f"(e-mails et appels automatiques) : **{len(resultat['scenarios'])} scénarios seuls** ({', '.join(s['id'] for s in resultat['scenarios'])}), "
                 "sans groupes. Les scores de qualité calculés par le code sont **volontairement masqués** : ton jugement doit être indépendant. "
                 "Tu dois en plus **juger chaque texte exécuté** (section 6).\n")
    else:
        L.append("Tu es l'évaluateur d'une expérience complète d'un système de décision de notifications pour une flotte de camions "
                 "(e-mails et appels automatiques). Tu évalues **l'expérience entière** (15 scénarios seuls + 3 groupes), pas un scénario isolé.\n")
    L.append("Règles de l'évaluation :\n- Appuie-toi **uniquement** sur le JSON fourni (section 7). N'invente aucun fait.\n"
             "- Pour chaque affirmation, cite la preuve : `run_id` + `decision_id` (un `decision_id` n'est unique qu'à l'intérieur d'un run) ou `alerte_id`.\n"
             "- Distingue clairement **constats confirmés** (visibles dans les données) et **hypothèses** (déduites).\n"
             "- Les données sont synthétiques ; les seuils et délais sont des valeurs initiales réglables. Dis si une conclusion en dépend.\n")
    L.append("## 2. Comment le système fonctionne\n")
    L.append("- **Détection** (`rules.yaml`) : un moteur de règles lit les capteurs et émet des évènements OUVERTURE / ESCALADE / APPEL_ESCALADE / RESOLU.\n"
             "- **Décision** (`decisions.yaml`) : pour chaque évènement, des règles choisissent une action parmi "
             "`EMAIL`, `CALL`, `EMAIL_THEN_CALL`, `CALL_THEN_EMAIL`, `RETRY_CALL`, `WAIT`, `NO_ACTION`. Le LLM ne décide pas, il rédige seulement le texte.\n"
             "- **Priorités 1 à 5** (1 = la plus haute) :\n")
    for k, v in cfg["priorites"].items():
        L.append(f"  - {k} : {v}")
    L.append(f"- **Départage** à priorité égale : {', '.join(cfg['departage'])}.\n"
             "- **Qualité du texte** (calculée par le code, 0 à 1) : Urgency, Clarity, Relevance, Source Reliability ; "
             f"poids {cfg['qualite']['poids']} ; seuil de régénération {cfg['qualite']['seuil_regeneration']}.\n"
             f"- **Seuils de décision** : {cfg['seuils']} ; **attente max** : {cfg['temps']['max_attente_steps']} steps de 30 s ; "
             f"**contraintes** : {cfg['contraintes']}.\n"
             f"- **Politique d'escalade** : {cfg['politique_escalade']}.\n"
             f"- **Rédaction** : {'LLM ' + cfg['llm']['modele'] if cfg['llm']['actif'] else 'gabarits déterministes (sans LLM)'} "
             f"(prompt_id = {cfg['llm']['prompt_id']}).\n")
    L.append(f"## 3. Les {len(resultat['scenarios'])} scénarios (objectif et comportement attendu)\n")
    L.append("| ID | Scénario | Profil du destinataire | Objectif | Comportement attendu |\n|---|---|---|---|---|")
    for s in resultat["scenarios"]:
        L.append(f"| {s['id']} | `{s['scenario']}` | {s['profil']} | {s['objectif']} | {s['comportement_attendu']} |")
    if resultat["groupes"]:
        L.append("\nGroupes : " + "; ".join(f"**{g['id']}** ({g['mode']}, ordres {g['ordres']}) — {g['objectif']}" for g in resultat["groupes"]) + "\n")
    L.append("## 4. Résumé chiffré (extrait des données)\n")
    L.append("| Indicateur | Valeur |\n|---|---|")
    for k, v in m.items():
        L.append(f"| {k} | {v} |")
    L.append("\n### Ordre des actions par run\n")
    for r in resultat["runs"]:
        seq = " → ".join(f"{d['action']}[{d['regles']['gagnante']}]" for d in r["decisions"])
        L.append(f"- **{r['run_id']}** ({r['type']}, profil {r['profil']}, ordre {r['ordre']}) : {seq or '(aucune décision)'}")
    if not reduit:
        L.append("\n### Effet de l'ordre (groupes à plusieurs ordres)\n")
        for o in resultat["comparaison_ordres"]:
            L.append(f"- {o['groupe']} : {'décisions identiques' if o['identiques'] else 'décisions différentes'} — {json.dumps(o['differences'], ensure_ascii=False)}")
    if resultat["erreurs"]:
        L.append("\n### Erreurs d'exécution\n" + json.dumps(resultat["erreurs"], ensure_ascii=False))
    L.append("\n## 5. Ce que tu dois analyser\n")
    if reduit:
        L.append("*(Test réduit : les axes sur l'effet de l'ordre et les groupes sont sans objet ; écris « sans objet ».)*\n")
    for t in ("Qualité des notifications et de leurs quatre dimensions (Urgency, Clarity, Relevance, Source Reliability) ; textes les plus faibles.",
              "Adéquation des décisions aux notifications et au contexte.",
              "Justesse du choix Email / Call / actions composées (Email puis Call, Call puis Email).",
              "Précision du timing et rapidité de réaction (délais avant la première action, appels différés).",
              "Pertinence des attentes (WAIT) et des relances (RETRY_CALL).",
              "Gestion de l'absence de réponse et des réponses tardives.",
              "Efficacité de la mémoire et du suivi d'état (doublons évités, suivi arrêté après réponse).",
              "Effet de l'ordre des scénarios et des évènements (groupes, section « Effet de l'ordre »).",
              "Gestion des évènements simultanés et conflictuels (contraintes, appel exclusif).",
              "Efficacité des priorités 1–5 et de la résolution des conflits entre règles (champs `appliquees`, `mode_resolution`, `perdantes_actions_differentes`).",
              "Cas où le système a agi sans nécessité ou de façon inadaptée.",
              "Cas où une action aurait dû être prise et ne l'a pas été.",
              "Équilibre entre qualité de décision et rapidité de réponse.",
              "Forces, faiblesses et problèmes récurrents (cite les anomalies automatiques `runs[].anomalies`).",
              "Améliorations prioritaires, classées par impact."):
        L.append(f"1. {t}")
    L.append("\n## 6. Format de réponse attendu\n")
    L.append("Réponds en français avec : **Synthèse** (5 lignes max), **Analyse par axe** (les 15 points ci-dessus, avec preuves), "
             "**Cas problématiques** (tableau : preuve / constat / confirmé ou hypothèse), **Améliorations prioritaires**. "
             "Termine par UN SEUL bloc JSON, exactement dans ce format (l'utilisateur le collera dans une cellule de notebook) :\n")
    modele_json = {
        "experiment_id": exp_id,
        "score_global": 0.0,
        "indicateurs": {"quality": 0.0, "timing": 0.0, "sequencing": 0.0, "memory_usage": 0.0},
        "resume": "…",
        "points_forts": ["…"], "faiblesses": ["…"], "ameliorations_prioritaires": ["…"]}
    if reduit:
        modele_json["jugements_textes"] = [{"run": "R-S03", "decision_id": "DEC-0002", "canal": "email", "jugement": "bon", "raison": "…"}]
    L.append("```json\n" + json.dumps(modele_json, ensure_ascii=False, indent=2) + "\n```\n")
    if reduit:
        L.append("**Jugement par texte (obligatoire dans ce prompt)** : dans `jugements_textes`, une ligne pour **chaque** texte de la section 7 "
                 "(clé `textes` de chaque run), identifié par son `run`, son `decision_id` (unique seulement dans un run) et son `canal`. Quatre niveaux, jugés sur le texte seul "
                 "(fidélité aux données, clarté, action demandée, ton adapté à l'urgence et au destinataire) :\n"
                 "- `excellent` : fidèle, clair, actionnable, rien à corriger ;\n"
                 "- `bon` : bon, avec un défaut mineur ;\n"
                 "- `acceptable` : utilisable mais avec un défaut net (information manquante, longueur, ton) ;\n"
                 "- `faible` : chiffre inventé ou faux, action absente ou trompeuse, texte illisible ou inadapté.\n"
                 "Donne une `raison` d'une phrase. Ne devine pas de score numérique : seul le niveau compte.\n")
    L.append("Barème (0 à 10, décimales autorisées) : 0–2 inutilisable ; 3–4 insuffisant ; 5–6 acceptable avec défauts nets ; "
             "7–8 bon ; 9–10 excellent. **quality** = qualité des textes ; **timing** = justesse des délais, attentes et relances ; "
             "**sequencing** = traitement correct des séquences, simultanéités et de l'ordre ; **memory_usage** = bon usage de l'état "
             "(doublons évités, suivi arrêté après réponse, récidive). `score_global` = jugement d'ensemble (pas forcément la moyenne). "
             f"L'`experiment_id` doit rester exactement `{exp_id}`.\n")
    if donnees == "aucun":
        L.append("## 7. Données JSON\n\nJoindre `resultats.json` à ce message.\n")
    else:
        obj = resultat if donnees == "complet" else donnees_compactes(resultat, aveugle=reduit, tous_les_textes=reduit)
        titre = "Données JSON complètes" if donnees == "complet" else "Données JSON (version compacte)"
        L.append(f"## 7. {titre}\n")
        if donnees != "complet":
            if reduit:
                L.append("Version réduite de `resultats.json` (mêmes identifiants). **Tous** les textes exécutés sont inclus ; "
                         "les scores de qualité du code sont masqués. Si tu as besoin d'autre chose, dis-le au lieu de supposer.\n")
            else:
                L.append("Version réduite de `resultats.json` (mêmes identifiants). Les textes complets ne sont inclus que pour les appels, "
                         "le premier e-mail de chaque run et les textes de qualité < 0.90. Si tu as besoin d'autre chose, dis-le au lieu de supposer.\n")
        L.append("```json\n" + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n```\n")
    return "\n".join(L)


# ═════════════════════════════ Export ═════════════════════════════
def _nom_dossier(resultat_ou_id):
    """Nom du dossier d'une expérience : `nom_dossier` s'il a été imposé, sinon l'identifiant d'expérience."""
    if isinstance(resultat_ou_id, dict):
        return resultat_ou_id.get("nom_dossier") or resultat_ou_id["experiment_id"]
    return resultat_ou_id


# v5.1 : dossier RÉEL de chaque expérience exportée (experiment_id → chemin). Un export suivant sous le même `nom_dossier`
# ARCHIVE l'ancien (renommage en `__ancien_…`) : le chemin recalculé à partir du nom pointerait alors vers l'autre expérience.
_DOSSIERS_REELS = {}


def dossier_reel(experiment_id):
    """Dernier dossier connu d'une expérience exportée dans ce processus (suit l'archivage), sinon None."""
    return _DOSSIERS_REELS.get(experiment_id)


def exporter(resultat, dossier_base=None, donnees_md="compact"):
    """Écrit resultats.json, prompt_claude.md et copie les configs. → dict des chemins."""
    err = valider_json(resultat)
    if err:
        raise ValueError("JSON invalide : " + " | ".join(err[:5]))
    dossier = os.path.join(dossier_base or DOSSIER_RESULTATS, _nom_dossier(resultat))
    if resultat.get("nom_dossier") and os.path.isdir(dossier):        # nom fixe déjà utilisé : on archive, on n'écrase pas
        archive = f"{dossier}__ancien_{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        os.rename(dossier, archive)
        for _id, _chemin in list(_DOSSIERS_REELS.items()):          # v5.1 : les expériences archivées changent de dossier
            if _chemin == dossier:
                _DOSSIERS_REELS[_id] = archive
        print(f"ℹ dossier existant archivé : {archive}")
    os.makedirs(os.path.join(dossier, "configs"), exist_ok=True)
    chemins = {"dossier": dossier, "json": os.path.join(dossier, "resultats.json"),
               "prompt": os.path.join(dossier, "prompt_claude.md")}
    _DOSSIERS_REELS[resultat["experiment_id"]] = dossier
    with open(chemins["json"], "w", encoding="utf-8") as f:
        json.dump(resultat, f, ensure_ascii=False, indent=1)
    with open(chemins["prompt"], "w", encoding="utf-8") as f:
        f.write(construire_prompt_md(resultat, donnees=donnees_md))
    for nom in ("decisions.yaml", "rules.yaml", "experience_15.yaml"):
        shutil.copy(os.path.join(DOSSIER, nom), os.path.join(dossier, "configs", nom))
    return chemins


# ═════════════════════════════ Évaluation de Claude ═════════════════════════════
def valider_evaluation(ev, experiment_id=None):
    """Valide l'évaluation (UNE pour toute l'expérience). → (ok, erreurs, avertissements, evaluation_normalisee)"""
    erreurs, avert = [], []
    if not isinstance(ev, dict):
        return False, ["l'évaluation doit être un objet JSON"], [], None
    if experiment_id and ev.get("experiment_id") != experiment_id:
        erreurs.append(f"experiment_id = {ev.get('experiment_id')!r} ≠ {experiment_id!r} : cette évaluation concerne une autre expérience")

    def note(x, nom):
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            erreurs.append(f"{nom} doit être un nombre")
            return None
        if not (0 <= x <= 10):
            erreurs.append(f"{nom} = {x} hors de l'intervalle 0..10")
            return None
        return float(x)
    g = note(ev.get("score_global"), "score_global")
    ind = ev.get("indicateurs")
    vals = {}
    if not isinstance(ind, dict):
        erreurs.append("`indicateurs` manquant")
    else:
        for k in INDICATEURS:
            if k not in ind:
                erreurs.append(f"indicateur manquant : {k}")
            else:
                vals[k] = note(ind[k], f"indicateurs.{k}")
        for k in ind:
            if k not in INDICATEURS:
                avert.append(f"indicateur ignoré : {k}")
    for k in ("resume",):
        if not isinstance(ev.get(k), str) or not ev.get(k).strip():
            erreurs.append(f"`{k}` doit être un texte non vide")
    for k in ("points_forts", "faiblesses", "ameliorations_prioritaires"):
        if not isinstance(ev.get(k), list):
            erreurs.append(f"`{k}` doit être une liste")
    if "jugements_textes" in ev:
        jt = ev["jugements_textes"]
        if not isinstance(jt, list) or not jt:
            erreurs.append("`jugements_textes` doit être une liste non vide")
        else:
            for i, j in enumerate(jt):
                if not isinstance(j, dict) or not isinstance(j.get("decision_id"), str) or not isinstance(j.get("run"), str):
                    erreurs.append(f"jugements_textes[{i}] : `run` et `decision_id` obligatoires (un decision_id n'est unique que dans un run)")
                    continue
                if j.get("canal") not in ("email", "appel"):
                    erreurs.append(f"jugements_textes[{i}] ({j['decision_id']}) : canal doit être email ou appel")
                if j.get("jugement") not in CONVERSION_JUGEMENT:
                    erreurs.append(f"jugements_textes[{i}] ({j['decision_id']}) : jugement {j.get('jugement')!r} "
                                   f"hors de {list(CONVERSION_JUGEMENT)}")
    if erreurs:
        return False, erreurs, avert, None
    pondere = round(sum(POIDS_EVAL[k] * vals[k] for k in INDICATEURS), 2)
    if abs(g - pondere) > 2.0:
        avert.append(f"score_global ({g}) s'écarte de plus de 2 points de la moyenne pondérée des indicateurs ({pondere}) : vérifier la cohérence")
    norm = {**ev, "score_global": g, "indicateurs": {k: vals[k] for k in INDICATEURS},
            "score_pondere": pondere, "poids_pondere": POIDS_EVAL,
            "valide_le": iso_utc(datetime.now(timezone.utc).replace(tzinfo=None))}
    return True, [], avert, norm


MODELE_TEST_DEFAUT = "qwen/qwen3.8-27b"


def modele_test():
    """Modèle Groq des essais réels (cellule 4bis). Priorité : MODELE_TEST (.env) → LLM_MODEL (.env) → qwen/qwen3.8-27b.
    Le modèle réellement servi est de toute façon enregistré dans chaque texte (`modele_reponse`)."""
    for cle in ("MODELE_TEST", "LLM_MODEL"):
        v = os.getenv(cle)
        if v and v.strip():
            return v.strip()
    return MODELE_TEST_DEFAUT


def enregistrer_evaluation(ev, resultat_ou_id, dossier_base=None, mlflow_log=False, chemins=None):
    """Valide, sauvegarde evaluation_claude.json dans le dossier de l'expérience et (option) journalise dans MLflow
    DANS LE MÊME RUN que l'expérience. → dict {ok, erreurs, avertissements, chemin, mlflow}

    v5.1 — dossier utilisé, par ordre : `chemins["dossier"]` (retour de `exporter`, à passer si le notebook l'a gardé),
    sinon le dossier réel mémorisé par `exporter` (suit l'archivage `__ancien_…`), sinon le chemin dérivé du nom (comportement v5)."""
    exp_id = resultat_ou_id["experiment_id"] if isinstance(resultat_ou_id, dict) else resultat_ou_id
    ok, err, avert, norm = valider_evaluation(ev, exp_id)
    sortie = {"ok": ok, "erreurs": err, "avertissements": avert, "chemin": None, "mlflow": None}
    if not ok:
        return sortie
    if chemins and chemins.get("dossier"):
        dossier = chemins["dossier"]
    else:
        dossier = dossier_reel(exp_id) or os.path.join(dossier_base or DOSSIER_RESULTATS, _nom_dossier(resultat_ou_id))
    if not os.path.isdir(dossier):
        sortie.update(ok=False, erreurs=[f"dossier de l'expérience introuvable : {dossier} "
                                         "(s'il a été archivé en `__ancien_…`, passez `chemins=` retourné par exporter)"])
        return sortie
    chemin = os.path.join(dossier, "evaluation_claude.json")
    if os.path.exists(chemin):
        sortie.update(ok=False, erreurs=["une évaluation existe déjà pour cette expérience (une seule autorisée) : "
                                          "supprimez evaluation_claude.json pour la remplacer"])
        return sortie
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(norm, f, ensure_ascii=False, indent=1)
    sortie["chemin"] = chemin
    if mlflow_log:
        sortie["mlflow"] = mlflow_enregistrer_evaluation(exp_id, norm, dossier)
    return sortie


# ═════════════════════════════ MLflow + DagsHub ═════════════════════════════
def _mlflow():
    import mlflow
    uri = os.getenv("MLFLOW_TRACKING_URI")
    if not uri:
        uri = "file:" + os.path.join(DOSSIER, "mlruns")
        print("⚠ MLFLOW_TRACKING_URI absent : journalisation LOCALE dans", uri)
    if uri.startswith("file:"):                      # stockage local (essais sans DagsHub) : autorisé explicitement
        os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "truckmind-notifications"))
    return mlflow


def _p(v, n=480):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n - 1] + "…"


def mlflow_enregistrer(resultat, chemins):
    """Crée UN run MLflow pour l'expérience entière. → {run_id, experiment_id, uri}"""
    mlflow = _mlflow()
    cfg = resultat["configuration"]
    m = resultat["resume"]
    with mlflow.start_run(run_name=resultat["experiment_id"]) as run:
        mlflow.set_tags({"experiment_id": resultat["experiment_id"], "schema_version": resultat["schema_version"],
                         "decisions_yaml": cfg["versions"]["decisions_yaml"], "rules_yaml": cfg["versions"]["rules_yaml"],
                         "experience_yaml": cfg["versions"]["experience_yaml"], "llm_actif": str(cfg["llm"]["actif"]),
                         "llm_modele": cfg["llm"]["modele"], "evaluation_claude": "en_attente"})
        mlflow.log_params({
            "scenarios": _p([s["id"] + ":" + s["scenario"] for s in resultat["scenarios"]]),
            "n_scenarios": len(resultat["scenarios"]),
            "groupes_ordres": _p({g["id"]: [o for o in g["ordres"]] for g in resultat["groupes"]}),
            "profils": _p({s["id"]: s["profil"] for s in resultat["scenarios"]}),
            "priorites": _p(cfg["priorites"]), "departage": _p(cfg["departage"]),
            "qualite_poids": _p(cfg["qualite"]["poids"]), "qualite_fiabilite": _p(cfg["qualite"]["poids_fiabilite"]),
            "qualite_confirmation_steps": cfg["qualite"]["confirmation_steps"],
            "qualite_seuil_regeneration": cfg["qualite"]["seuil_regeneration"],
            "seuils": _p(cfg["seuils"]), "temps": _p(cfg["temps"]), "contraintes": _p(cfg["contraintes"]),
            "politique_escalade": _p({k: v for k, v in cfg["politique_escalade"].items() if k != "chaine_contacts"}),
            "n_regles_decision": len(cfg["regles_decision"]), "debut_simule": cfg["experience"]["debut_simule"],
            "llm_prompt_id": cfg["llm"]["prompt_id"], "llm_prompt_email_hash": cfg["llm"]["prompt_email_hash"],
            "llm_prompt_appel_hash": cfg["llm"]["prompt_appel_hash"]})
        mlflow.log_metrics({k: float(v) for k, v in m.items() if isinstance(v, (int, float)) and not isinstance(v, bool)})
        mlflow.log_artifact(chemins["json"])
        mlflow.log_artifact(chemins["prompt"])
        for nom in os.listdir(os.path.join(chemins["dossier"], "configs")):
            mlflow.log_artifact(os.path.join(chemins["dossier"], "configs", nom), artifact_path="configs")
        info = {"run_id": run.info.run_id, "experiment_id": resultat["experiment_id"],
                "mlflow_experiment_id": run.info.experiment_id, "uri": mlflow.get_tracking_uri()}
    with open(os.path.join(chemins["dossier"], "mlflow_run.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    return info


def mlflow_enregistrer_evaluation(experiment_id, evaluation, dossier):
    """Reprend le run de l'expérience (même run_id) et y ajoute l'évaluation. Refuse si le run ne correspond pas."""
    chemin = os.path.join(dossier, "mlflow_run.json")
    if not os.path.exists(chemin):
        return {"ok": False, "erreur": "aucun run MLflow enregistré pour cette expérience (lancer mlflow_enregistrer d'abord)"}
    with open(chemin, encoding="utf-8") as f:
        info = json.load(f)
    mlflow = _mlflow()
    tags = mlflow.tracking.MlflowClient().get_run(info["run_id"]).data.tags
    if tags.get("experiment_id") != experiment_id:
        return {"ok": False, "erreur": f"le run {info['run_id']} porte experiment_id={tags.get('experiment_id')!r} ≠ {experiment_id!r}"}
    with mlflow.start_run(run_id=info["run_id"]):
        mlflow.log_metrics({"eval_score_global": evaluation["score_global"], "eval_score_pondere": evaluation["score_pondere"],
                            **{f"eval_{k}": v for k, v in evaluation["indicateurs"].items()}})
        mlflow.log_dict(evaluation, "evaluation_claude.json")
        mlflow.set_tag("evaluation_claude", "faite")
    return {"ok": True, "run_id": info["run_id"]}
