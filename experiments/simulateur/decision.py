"""
decision.py — Couche de DÉCISION de TruckMind : « que fait-on de cet évènement ? »

Place dans la chaîne :
    truck_sim → rules_engine (rules.yaml : y a-t-il un incident ?)
              → decision.Decideur (decisions.yaml : quelle action ?)  ← ce fichier
              → notif_llm (rédaction du texte) → banc_essai / experience (mesure)

Ce que fait le Decideur pour chaque évènement du moteur :
  1. rédige le texte candidat (LLM ou gabarit) et mesure sa QUALITÉ par le code (4 dimensions) ;
  2. calcule les « features » (temps, mémoire, réponse, simultanéité) ;
  3. applique les règles de decisions.yaml → règles applicables, priorités, gagnante, conflits ;
  4. applique les contraintes (un seul appel par step, intervalle minimal entre appels) ;
  5. exécute (simulé) l'action, met à jour la MÉMOIRE, et journalise TOUT dans un enregistrement JSON.

Aucune règle ne lit le nom d'un scénario.
"""
import copy
import os
import re
import time
from datetime import datetime, timedelta

import yaml

import notif_llm

DOSSIER = os.path.dirname(os.path.abspath(__file__))

ACTIONS = ("EMAIL", "CALL", "EMAIL_THEN_CALL", "CALL_THEN_EMAIL", "RETRY_CALL", "WAIT", "NO_ACTION")
LIBELLES = {"EMAIL": "Email only", "CALL": "Call only", "EMAIL_THEN_CALL": "Email then Call",
            "CALL_THEN_EMAIL": "Call then Email", "RETRY_CALL": "Retry Call", "WAIT": "Wait", "NO_ACTION": "No Action"}
ACTIONS_APPEL = ("CALL", "CALL_THEN_EMAIL", "RETRY_CALL")
ACTIONS_EMAIL = ("EMAIL", "EMAIL_THEN_CALL", "CALL_THEN_EMAIL")
GRAND = 9999.0          # « jamais arrivé » pour les durées (minutes)


def iso_utc(dt):
    """Format unique de tous les horodatages : ISO-8601 en UTC (le temps simulé est traité comme UTC)."""
    return None if dt is None else dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# ═══════════════════════════════ Configuration ═══════════════════════════════
def charger_config(chemin=None):
    chemin = chemin or os.path.join(DOSSIER, "decisions.yaml")
    with open(chemin, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_chemin"] = chemin
    for r in cfg["regles"]:
        r["_code"] = compile(r["quand"], r["id"], "eval")
        r["specificite"] = r["quand"].count(" and ") + 1
    return cfg


def controle_config(cfg):
    """Contrôle de cohérence de decisions.yaml → liste de problèmes (vide = OK)."""
    p = []
    ids = [r["id"] for r in cfg["regles"]]
    if len(ids) != len(set(ids)):
        p.append("identifiants de règles en double")
    for r in cfg["regles"]:
        if r["priorite"] not in (1, 2, 3, 4, 5):
            p.append(f"{r['id']} : priorité {r['priorite']} hors 1..5")
        if r["action"] not in ACTIONS:
            p.append(f"{r['id']} : action inconnue {r['action']}")
        if r["action"] == "WAIT" and not r.get("attend"):
            p.append(f"{r['id']} : une règle WAIT doit dire ce qu'elle attend (champ `attend`)")
    for niv in (1, 2, 3, 4, 5):
        if niv not in cfg["priorites"]:
            p.append(f"priorité {niv} non documentée")
    if set(cfg["priorites"]) != {1, 2, 3, 4, 5}:
        p.append("`priorites` doit contenir exactement 1..5")
    if cfg.get("sans_regle", {}).get("action") not in ACTIONS:
        p.append("`sans_regle.action` invalide")
    return p


# ═══════════════════════════════ Qualité du texte ═══════════════════════════════
_SYMBOLES_VOIX = ("°", "%", "MAD", "/", "*", "#")
_MARQ_DEST = {
    "maintenance": ("seuil", "°c", "psi", "technique", "inspect", "contr", "vérif", "verif", "refroid", "pression", "frein"),
    "logistique": ("client", "chauffeur", "livraison", "retard", "marge", "itinéraire", "mission", "arrêt", "arret"),
    "finance": ("mad", "coût", "cout", "exposition", "estimé", "estime", "dirham", "perte"),
}


def _frac(verifs):
    """verifs = liste de (nom, bool) → (score 0..1, noms des contrôles ratés)"""
    if not verifs:
        return 1.0, []
    ok = sum(1 for _, b in verifs if b)
    return ok / len(verifs), [n for n, b in verifs if not b]


def _mots_cles(evt):
    mots = {m for m in re.findall(r"[a-zéèêàùîô]{5,}", evt["regle_nom"].lower())}
    mots |= {m for m in re.findall(r"[a-zéèêàùîô]{5,}", evt["capteur"].replace("_", " ").lower())}
    return mots


def evaluer_qualite(texte, evt, canal, confirmation_n=None, cfg=None):
    """Qualité d'un texte généré, calculée PAR LE CODE, 4 dimensions entre 0 et 1.

    texte : {"objet","corps"} pour un e-mail ; {"script"} pour un appel.
    confirmation_n : nb de lectures consécutives confirmant la source (None = source déjà établie).
    → {"urgence","clarte","pertinence","fiabilite","globale","details":{dim: [contrôles ratés]},"nombres_inconnus":[...]}
    """
    cfg = cfg or charger_config()
    cq = cfg["qualite"]
    if canal == "email":
        objet, corps = texte.get("objet", ""), texte.get("corps", "")
        brut = f"{objet}\n{corps}"
    else:
        objet, corps = "", texte.get("script", "")
        brut = corps
    low = brut.lower()
    nombres = notif_llm._nombres(brut)
    autorises = notif_llm._autorises(evt)
    inconnus = sorted({x for x in nombres if not any(abs(x - a) <= 0.51 for a in autorises)})
    valeur_ok = evt.get("valeur_mesuree") is None or any(abs(x - evt["valeur_mesuree"]) <= 0.51 for x in nombres)
    camion = evt["camion"].lower()
    camion_ok = camion in low or camion.replace("_", " ") in low
    mots = _mots_cles(evt)
    mot_ok = (not mots) or any(m in low for m in mots)
    evenement, niveau = evt["evenement"], evt["niveau"]
    det = {}

    if canal == "email":
        limite = 130 if niveau == "CRITIQUE" else 100
        clarte, det["clarte"] = _frac([
            ("markdown", "**" not in brut and "#" not in brut),
            ("longueur", len(corps.split()) <= limite * 1.15),
            ("section_donnees", "données clés" in low or "donnees cles" in low),
            ("section_action", evenement == "RESOLU" or "action recommandée" in low or "action recommandee" in low),
            ("signature", "truckmind" in low),
            ("objet", objet.startswith("[") and len(objet) <= 90),
            ("valeur_mesuree", valeur_ok),
        ] + ([("section_impact", "impact" in low)] if (evt.get("impact") or {}).get("details") else []))
        marq = [("niveau_dans_objet", niveau in objet.upper() or (evenement == "RESOLU" and any(
            m in objet.lower() for m in ("résolu", "resolu", "levée", "levee", "normale", "info"))))]
        if evenement != "RESOLU":
            marq.append(("action_presente", "action recommandée" in low or "action recommandee" in low))
        if evt.get("appel_apres_min"):
            marq.append(("annonce_appel", "appel" in low))
        if evenement == "RESOLU":
            marq.append(("mention_resolution", any(m in low for m in ("normale", "levée", "levee", "résolu", "resolu", "rétabli"))))
        if evenement == "ESCALADE":
            marq.append(("mention_aggravation", any(m in low for m in ("aggrav", "escalad", "empir", "dégrad", "degrad", "plus grave"))))
        urgence, det["urgence"] = _frac(marq)
        angle = [d for d in evt["destinataires"] if d in _MARQ_DEST]
        perti = [("camion_cite", camion_ok), ("regle_ou_capteur", mot_ok)]
        if angle:
            perti.append(("angle_destinataire", any(any(m in low for m in _MARQ_DEST[d]) for d in angle)))
        pertinence, det["pertinence"] = _frac(perti)
    else:
        mots_texte = len(corps.split())
        clarte, det["clarte"] = _frac([
            ("longueur", mots_texte <= 45 * 1.35),
            ("lisible_a_voix_haute", not any(s in corps for s in _SYMBOLES_VOIX)),
            ("confirmation_touche_1", low.strip().rstrip(".").endswith("appuyez sur 1 pour confirmer la prise en charge")),
            ("valeur_mesuree", valeur_ok),
        ])
        marq = [("alerte_critique", "alerte critique" in low)]
        if evenement == "APPEL_ESCALADE":
            marq.append(("non_prise_en_charge", any(m in low for m in ("pas prise en charge", "sans prise en charge", "non prise en charge"))))
            if evt.get("tentative_appel", 1) >= 2:
                marq.append(("relance_contact_suivant", "premier appel" in low or "contact suivant" in low))
        urgence, det["urgence"] = _frac(marq)
        pertinence, det["pertinence"] = _frac([("camion_cite", camion_ok), ("regle_ou_capteur", mot_ok)])

    ancrage = max(0.0, 1.0 - 0.25 * len(inconnus))
    if confirmation_n is None:
        conf = 1.0
    else:
        conf = min(1.0, confirmation_n / float(cq["confirmation_steps"]))
    det["fiabilite"] = ([f"nombres_inconnus:{inconnus}"] if inconnus else []) + ([f"confirmation:{conf:.2f}"] if conf < 1 else [])
    pf = cq["poids_fiabilite"]
    fiabilite = pf["ancrage"] * ancrage + pf["confirmation"] * conf
    p = cq["poids"]
    globale = p["urgence"] * urgence + p["clarte"] * clarte + p["pertinence"] * pertinence + p["fiabilite"] * fiabilite
    r = lambda x: round(x, 3)
    return {"urgence": r(urgence), "clarte": r(clarte), "pertinence": r(pertinence), "fiabilite": r(fiabilite),
            "globale": r(globale), "details": det, "nombres_inconnus": inconnus}


# ═══════════════════════════════ Choix de la règle ═══════════════════════════════
def choisir(features, cfg):
    """Évalue toutes les règles. Renvoie :
    {"appliquees": [...], "gagnante": id|None, "priorite": n|None, "action", "raison", "attend", "reevaluation_steps",
     "resolution": {"mode", "perdantes": [{"id","raison"}]}, "erreurs": [...]}
    Ordre de départage : priorité (1 gagne) → spécificité (plus de conditions gagne) → identifiant alphabétique."""
    env = dict(features)
    env.update(cfg.get("seuils", {}))
    appl, erreurs = [], []
    for r in cfg["regles"]:
        try:
            if bool(eval(r["_code"], {"__builtins__": {}}, env)):
                appl.append(r)
        except Exception as e:                       # une règle cassée n'empêche pas les autres
            erreurs.append(f"{r['id']}: {e}")
    appl.sort(key=lambda r: (r["priorite"], -r["specificite"], r["id"]))
    liste = [{"id": r["id"], "priorite": r["priorite"], "action": r["action"], "specificite": r["specificite"]} for r in appl]
    if not appl:
        sr = cfg["sans_regle"]
        return {"appliquees": [], "gagnante": None, "priorite": None, "action": sr["action"], "raison": sr["raison"],
                "attend": None, "reevaluation_steps": None, "erreurs": erreurs,
                "resolution": {"mode": "aucune_regle", "perdantes": []}}
    g = appl[0]
    perdantes = []
    mode = "regle_unique" if len(appl) == 1 else "priorite"
    for r in appl[1:]:
        if r["priorite"] > g["priorite"]:
            why = f"priorité {r['priorite']} moins haute que {g['priorite']} ({g['id']})"
        elif r["specificite"] < g["specificite"]:
            why = f"même priorité {g['priorite']} mais moins spécifique ({r['specificite']} < {g['specificite']}) : départage par spécificité"
            mode = "departage_specificite"
        else:
            why = f"même priorité et même spécificité : départage par identifiant ({g['id']} < {r['id']})"
            mode = "departage_identifiant"
        if r["action"] == g["action"]:
            why += " (même action : sans effet)"
        perdantes.append({"id": r["id"], "action": r["action"], "raison": why})
    return {"appliquees": liste, "gagnante": g["id"], "priorite": g["priorite"], "action": g["action"],
            "raison": g["raison"], "attend": g.get("attend"), "reevaluation_steps": g.get("reevaluation_steps"),
            "erreurs": erreurs, "resolution": {"mode": mode, "perdantes": perdantes}}


# ═══════════════════════════════ Décideur (état + exécution) ═══════════════════════════════
class Decideur:
    """Un Decideur par rejeu. Il garde la MÉMOIRE des alertes et les décisions en attente (WAIT)."""

    def __init__(self, moteur, cfg=None, utiliser_llm=False, modele=None, systeme_email=None, systeme_appel=None,
                 prompt_id="defaut"):
        self.moteur = moteur
        self.cfg = cfg or charger_config()
        self.utiliser_llm = bool(utiliser_llm and notif_llm.llm_disponible())
        self.modele = modele
        self.systeme_email = systeme_email
        self.systeme_appel = systeme_appel
        self.prompt_id = prompt_id
        self.reinitialiser()

    def reinitialiser(self):
        self.fiches = {}                 # MÉMOIRE par alerte
        self.dernier_appel_contact = {}  # (camion, contact) → datetime
        self.en_attente = []             # décisions WAIT à réévaluer
        self.decisions = []
        self.reponses = []
        self._n = 0

    # ───────────── mémoire ─────────────
    def _fiche(self, evt):
        f = self.fiches.get(evt["alerte_id"])
        if f is None:
            f = {"alerte_id": evt["alerte_id"], "camion": evt["camion"], "famille": evt["famille"],
                 "nb_emails": 0, "nb_appels": 0, "dernier_email": None, "dernier_appel": None,
                 "niveau_dernier_email": None, "reponse": None, "statut": "aucune_action",
                 "appel_planifie": None, "historique": [], "cloturee": False}
            self.fiches[evt["alerte_id"]] = f
        return f

    @staticmethod
    def _snap(f):
        return {"nb_emails": f["nb_emails"], "nb_appels": f["nb_appels"], "dernier_email": iso_utc(f["dernier_email"]),
                "dernier_appel": iso_utc(f["dernier_appel"]), "niveau_dernier_email": f["niveau_dernier_email"],
                "statut": f["statut"], "reponse": f["reponse"],
                "appel_planifie": f["appel_planifie"], "nb_actions": len(f["historique"])}

    # ───────────── texte + qualité ─────────────
    def _generer(self, canal, evt, confirmation_n):
        """Génère un texte, mesure sa qualité, régénère puis retombe sur le gabarit si besoin."""
        cq = self.cfg["qualite"]
        essais = []
        texte = q = None
        for k in range(cq["max_regenerations"] + 1):
            t0 = time.perf_counter()
            try:
                if canal == "email":
                    texte = notif_llm.generer_email(evt, utiliser_llm=self.utiliser_llm, modele=self.modele, systeme=self.systeme_email)
                else:
                    texte = notif_llm.generer_appel(evt, utiliser_llm=self.utiliser_llm, modele=self.modele, systeme=self.systeme_appel)
                erreur = None
            except Exception as e:                       # panne API : on bascule sur le gabarit
                texte = (notif_llm.generer_email(evt, utiliser_llm=False) if canal == "email"
                         else notif_llm.generer_appel(evt, utiliser_llm=False))
                erreur = f"{type(e).__name__}: {e}"
            lat = time.perf_counter() - t0
            q = evaluer_qualite(texte, evt, canal, confirmation_n, self.cfg)
            essais.append({"source": texte["source"], "qualite": q["globale"], "latence_s": round(lat, 3), "erreur": erreur})
            if texte["source"] != "llm" or q["globale"] >= cq["seuil_regeneration"]:
                break
        if texte["source"] == "llm" and q["globale"] < cq["seuil_regeneration"]:       # dernier recours : gabarit
            texte = (notif_llm.generer_email(evt, utiliser_llm=False) if canal == "email"
                     else notif_llm.generer_appel(evt, utiliser_llm=False))
            q = evaluer_qualite(texte, evt, canal, confirmation_n, self.cfg)
            essais.append({"source": "gabarit", "qualite": q["globale"], "latence_s": 0.0, "erreur": "repli après qualité insuffisante"})
        sortie = {k: v for k, v in texte.items() if k != "brut"}
        sortie["modele"] = (self.modele or notif_llm.MODELE) if texte["source"] == "llm" else "gabarit"
        sortie["prompt_id"] = self.prompt_id
        return {"canal": canal, "texte": sortie, "qualite": q, "essais": essais,
                "latence_s": round(sum(e["latence_s"] for e in essais), 3)}

    def _confirmation_n(self, evt):
        if evt["evenement"] in ("RESOLU", "APPEL_ESCALADE"):
            return None
        et = self.moteur.etat_regles.get((evt["camion"], evt["regle_id"]))
        return et["vrai"] if et else 0

    def _candidat(self, evt):
        """Texte candidat qui sert à mesurer la qualité AVANT de décider (e-mail s'il est prévu, sinon appel)."""
        if "email" in evt["canaux"]:
            return self._generer("email", evt, self._confirmation_n(evt))
        if "appel" in evt["canaux"] or evt["evenement"] == "APPEL_ESCALADE":
            return self._generer("appel", evt, self._confirmation_n(evt))
        return None

    # ───────────── features ─────────────
    def _features(self, evt, ts, f, cand, attente_steps, disparue, n_simult, remplacee=False):
        pol = self.moteur.politique
        sec = lambda d: GRAND if d is None else (ts - d).total_seconds() / 60.0
        conf_n = self._confirmation_n(evt)
        cq = self.cfg["qualite"]
        if cand is not None:                              # qualité recalculée avec la confirmation ACTUELLE de la source
            q = evaluer_qualite(cand["texte"], evt, cand["canal"], conf_n, self.cfg)
        else:
            q = {"urgence": 1.0, "clarte": 1.0, "pertinence": 1.0, "globale": 1.0,
                 "fiabilite": 1.0 if conf_n is None else min(1.0, conf_n / cq["confirmation_steps"]) * cq["poids_fiabilite"]["confirmation"] + cq["poids_fiabilite"]["ancrage"]}
        ctx = evt.get("contexte", {})
        mem = self.moteur._memoire(evt["camion"], ts)
        passes = [d for d in (f["dernier_email"], f["dernier_appel"]) if d]
        dernier = max(passes) if passes else None
        return {
            "evenement": evt["evenement"], "niveau": evt["niveau"],
            "niveau_max": evt.get("niveau_max_atteint", evt["niveau"]), "famille": evt["famille"], "domaine": evt["domaine"],
            "tentative": evt.get("tentative_appel", 0), "appel_immediat": "appel" in evt["canaux"] and evt["evenement"] != "APPEL_ESCALADE",
            "appel_differe": bool(evt.get("appel_apres_min")), "appel_differe_min": evt.get("appel_apres_min") or 0,
            "email_prevu": "email" in evt["canaux"],
            "urgence": q["urgence"], "clarte": q["clarte"], "pertinence": q["pertinence"], "fiabilite": q["fiabilite"],
            "qualite": q["globale"], "confirmation": 1.0 if conf_n is None else round(min(1.0, conf_n / cq["confirmation_steps"]), 3),
            "attente_steps": attente_steps, "max_attente_steps": self.cfg["temps"]["max_attente_steps"],
            "depuis_dernier_email_min": round(sec(f["dernier_email"]), 2), "depuis_dernier_appel_min": round(sec(f["dernier_appel"]), 2),
            "depuis_derniere_action_min": round(sec(dernier), 2), "relance_appel_min": pol["relance_appel_min"],
            "nb_emails": f["nb_emails"], "nb_appels": f["nb_appels"], "reponse_recue": f["reponse"] is not None,
            "email_deja_envoye": f["nb_emails"] > 0, "niveau_dernier_email": f["niveau_dernier_email"], "disparue": disparue, "remplacee": remplacee,
            "nb_critiques_actifs": mem.get("nb_critiques_actifs", 0), "nb_evenements_simultanes": n_simult,
            "client_strategique": bool(ctx.get("client_strategique")), "marge_livraison_min": ctx.get("marge_livraison_min"),
        }

    # ───────────── cycle principal ─────────────
    def etape(self, evts, ts, step):
        """Appelé à chaque step APRÈS moteur.evaluer. Réévalue les WAIT, décide les nouveaux évènements,
        applique les contraintes, exécute. → liste des décisions DÉFINITIVES de ce step (WAIT inclus)."""
        brouillons = []
        nouvelles = {e["alerte_id"] for e in evts if e["evenement"] in ("OUVERTURE", "ESCALADE")}
        for h in list(self.en_attente):                                   # 1) réévaluation des attentes
            b = self._reevaluer(h, ts, step, remplacee=h["evt"]["alerte_id"] in nouvelles)
            if b is not None:
                brouillons.append(b)
        ids = [e["alerte_id"] for e in evts]
        for evt in evts:                                                  # 2) nouveaux évènements
            brouillons.append(self._nouveau(evt, ts, step, len(evts), ids))
        self._contraintes(brouillons, ts, step)                           # 3) contraintes entre actions
        sortie = []
        for b in brouillons:                                              # 4) exécution + mémoire
            d = self._executer(b, ts, step)
            if d is not None:
                sortie.append(d)
        self.decisions.extend(sortie)
        return sortie

    def _nouveau(self, evt, ts, step, n_simult, ids):
        f = self._fiche(evt)
        if f.get("ouverte") is None:
            f["ouverte"] = ts
        if evt["evenement"] == "ESCALADE" and f["reponse"] is not None:   # comme le moteur : une aggravation exige une NOUVELLE prise en charge
            f["historique"].append({"timestamp": iso_utc(ts), "action": "REPONSE_INVALIDEE",
                                    "raison": "aggravation : l'ancien accusé ne couvre plus la situation", "reponse": f["reponse"]})
            f["reponse"] = None
            f["statut"] = "waiting"
        cand = self._candidat(evt)
        feats = self._features(evt, ts, f, cand, 0, False, n_simult)
        res = choisir(feats, self.cfg)
        return {"evt": evt, "fiche": f, "cand": cand, "feats": feats, "res": res, "origine": None, "step_depart": step,
                "simultanes": [i for i in ids if i != evt["alerte_id"]], "avant": self._snap(f), "contrainte": None, "attente_steps": 0}

    def _reevaluer(self, h, ts, step, remplacee=False):
        evt, f = h["evt"], h["fiche"]
        ouvert = any(e["alerte_id"] == evt["alerte_id"] for e in self.moteur.familles.values())
        att = step - h["step_depart"]
        feats = self._features(evt, ts, f, h["cand"], att, not ouvert, 0, remplacee)
        res = choisir(feats, self.cfg)
        h["decision"]["reevaluations"].append({
            "step": step, "timestamp": iso_utc(ts), "action": res["action"], "regle": res["gagnante"],
            "fiabilite": feats["fiabilite"], "qualite": feats["qualite"], "attente_steps": att})
        if res["action"] == "WAIT":
            return None                                                   # on continue d'attendre
        return {"evt": evt, "fiche": f, "cand": h["cand"], "feats": feats, "res": res, "origine": h, "step_depart": h["step_depart"],
                "simultanes": [], "avant": self._snap(f), "contrainte": None, "attente_steps": att}

    def _contraintes(self, brouillons, ts, step):
        ct = self.cfg.get("contraintes", {})
        if not ct:
            return
        max_c = self.cfg["temps"]["max_attente_contrainte_steps"]
        appels = [b for b in brouillons if b["res"]["action"] in ACTIONS_APPEL]
        appels.sort(key=lambda b: (b["res"]["priorite"], b["evt"]["alerte_id"]))
        pris = {}
        for b in appels:
            evt = b["evt"]
            motif = None
            if ct.get("appel_exclusif_par_step") and evt["camion"] in pris:
                motif = {"type": "appel_exclusif_par_step", "detail": f"un appel est déjà exécuté ce step pour {pris[evt['camion']]} : "
                                                                         f"on n'appelle pas deux fois le même contact en parallèle"}
            if motif is None and ct.get("intervalle_min_entre_appels_min"):
                for c in evt["destinataires"]:
                    d = self.dernier_appel_contact.get((evt["camion"], c))
                    if d is not None and (ts - d).total_seconds() / 60.0 < ct["intervalle_min_entre_appels_min"]:
                        motif = {"type": "intervalle_min_entre_appels",
                                 "detail": f"dernier appel au contact « {c} » il y a {(ts - d).total_seconds() / 60.0:.1f} min "
                                           f"(< {ct['intervalle_min_entre_appels_min']} min)"}
                        break
            if motif is not None and b["attente_steps"] >= max_c:
                motif = None                                              # une alerte critique ne doit pas être différée sans fin
            if motif is None:
                pris[evt["camion"]] = evt["alerte_id"]
            else:
                b["contrainte"] = {**motif, "action_initiale": b["res"]["action"], "regle_initiale": b["res"]["gagnante"]}
                b["res"] = {**b["res"], "action": "WAIT", "raison": "Action différée par une contrainte : " + motif["detail"],
                            "attend": "créneau d'appel libre", "reevaluation_steps": 1}
                b["par_contrainte"] = True

    # ───────────── exécution ─────────────
    def _executer(self, b, ts, step):
        evt, f, res, cand = b["evt"], b["fiche"], b["res"], b["cand"]
        action = res["action"]
        self._n += 1
        feats_enreg = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in b["feats"].items()}
        dec = {
            "decision_id": f"DEC-{self._n:04d}", "step": step, "timestamp": iso_utc(ts), "alerte_id": evt["alerte_id"],
            "camion": evt["camion"], "famille": evt["famille"], "evenement": evt["evenement"], "niveau": evt["niveau"],
            "regle_detection": evt["regle_id"], "reevaluation_de": b["origine"]["decision"]["decision_id"] if b["origine"] else None,
            "qualite": None if cand is None else {**{k: cand["qualite"][k] for k in ("urgence", "clarte", "pertinence", "fiabilite", "globale")},
                                                 "canal_mesure": cand["canal"], "details": cand["qualite"]["details"]},
            "features": feats_enreg,
            "regles": {"appliquees": res["appliquees"], "gagnante": res["gagnante"], "priorite": res["priorite"],
                       "resolution": res["resolution"], "raison": res["raison"]},
            "action": action, "action_libelle": LIBELLES[action], "contrainte": b["contrainte"],
            "actions_executees": [], "attente": None, "appel_planifie": None, "reevaluations": [],
            "evenements_simultanes": b["simultanes"], "erreurs": res["erreurs"],
        }
        if action == "WAIT" and b["origine"] is not None:                 # toujours différée : on garde la décision d'origine
            b["origine"]["decision"]["reevaluations"][-1]["contrainte"] = b["contrainte"]
            self._n -= 1
            return None
        if action == "WAIT":
            dec["attente"] = {"attend": res["attend"], "reevaluation_apres_steps": res["reevaluation_steps"],
                              "prochaine_reevaluation": iso_utc(ts + timedelta(seconds=30 * (res["reevaluation_steps"] or 1))),
                              "delai_max_steps": self.cfg["temps"]["max_attente_steps"]}
            f["statut"] = "waiting"
            f["historique"].append({"timestamp": iso_utc(ts), "action": "WAIT", "raison": res["raison"]})
            dec["memoire"] = {"avant": b["avant"], "apres": self._snap(f)}
            self.en_attente.append({"decision": dec, "evt": evt, "fiche": f, "cand": cand, "step_depart": b["step_depart"],
                                    "par_contrainte": b.get("par_contrainte", False)})
            return dec
        if b["origine"] is not None:                                      # fin d'une attente
            self.en_attente = [h for h in self.en_attente if h is not b["origine"]]
            dec["attente_terminee"] = {"depuis_decision": b["origine"]["decision"]["decision_id"],
                                       "duree_attente_min": round((ts - self._ts(b["origine"]["decision"]["timestamp"])).total_seconds() / 60.0, 2)}
        if action in ACTIONS_EMAIL:
            canal_email = cand if (cand and cand["canal"] == "email") else self._generer("email", evt, self._confirmation_n(evt))
            dec["actions_executees"].append(self._action("email", ts, canal_email, "envoye"))
            f["nb_emails"] += 1
            f["dernier_email"] = ts
            if evt["evenement"] != "RESOLU":
                f["niveau_dernier_email"] = evt["niveau"]
        if action in ACTIONS_APPEL:
            appel = cand if (cand and cand["canal"] == "appel") else self._generer("appel", evt, None if evt["evenement"] == "APPEL_ESCALADE" else self._confirmation_n(evt))
            dec["actions_executees"].append(self._action("appel", ts, appel, "passe"))
            f["nb_appels"] += 1
            f["dernier_appel"] = ts
            f["appel_planifie"] = None
            for c in evt["destinataires"]:
                self.dernier_appel_contact[(evt["camion"], c)] = ts
        if action == "CALL_THEN_EMAIL":                                   # l'appel passe d'abord, l'e-mail suit : on remet l'ordre
            dec["actions_executees"].sort(key=lambda a: 0 if a["canal"] == "appel" else 1)
        if action == "EMAIL_THEN_CALL":
            delai = evt["appel_apres_min"]
            dec["appel_planifie"] = {"apres_min": delai, "echeance": iso_utc(ts + timedelta(minutes=delai)),
                                     "annule_si": "prise en charge reçue avant l'échéance"}
            f["appel_planifie"] = dict(dec["appel_planifie"])
        if action in ("EMAIL", "CALL", "EMAIL_THEN_CALL", "CALL_THEN_EMAIL", "RETRY_CALL") and f["reponse"] is None:
            f["statut"] = "waiting"
        if action == "RETRY_CALL" and f["reponse"] is None:
            f["statut"] = "no_response"                                   # le précédent appel est resté sans réponse
        if action == "NO_ACTION" and f["statut"] == "waiting" and f["nb_emails"] + f["nb_appels"] == 0:
            f["statut"] = "non_notifiee"                                  # attente abandonnée : jamais notifiée
        if evt["evenement"] == "RESOLU":
            f["cloturee"] = True
            if f["reponse"] is None and f["nb_emails"] + f["nb_appels"] > 0:
                f["statut"] = "resolue_sans_reponse"
        f["historique"].append({"timestamp": iso_utc(ts), "action": action, "regle": res["gagnante"],
                                "canaux": [a["canal"] for a in dec["actions_executees"]]})
        dec["memoire"] = {"avant": b["avant"], "apres": self._snap(f)}
        return dec

    @staticmethod
    def _ts(s):
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _action(canal, ts, g, statut):
        return {"canal": canal, "timestamp": iso_utc(ts), "statut": statut, "texte": g["texte"],
                "qualite_texte": {k: g["qualite"][k] for k in ("urgence", "clarte", "pertinence", "fiabilite", "globale")},
                "details_qualite": g["qualite"]["details"], "essais": g["essais"], "latence_s": g["latence_s"]}

    # ───────────── réponses du destinataire ─────────────
    def reponse(self, alerte_id, canal, ts, step):
        """Le destinataire a pris en charge l'alerte. Met à jour la mémoire et annule les suivis devenus inutiles."""
        f = self.fiches.get(alerte_id)
        if f is None or f["reponse"] is not None:
            return None
        passes = [d for d in (f["dernier_email"], f["dernier_appel"]) if d]
        f["reponse"] = {"timestamp": iso_utc(ts), "canal": canal,
                        "delai_depuis_derniere_action_min": round((ts - max(passes)).total_seconds() / 60.0, 2) if passes else None}
        f["statut"] = "success"
        self.reponses.append({"alerte_id": alerte_id, "canal": canal, "timestamp": iso_utc(ts), "step": step})
        planifie = f["appel_planifie"]
        f["appel_planifie"] = None
        if planifie is None:
            return None
        feats = {"evenement": "REPONSE", "reponse_recue": True, "disparue": False}
        res = choisir({**_defauts(), **feats}, self.cfg)
        self._n += 1
        dec = {"decision_id": f"DEC-{self._n:04d}", "step": step, "timestamp": iso_utc(ts), "alerte_id": alerte_id,
               "camion": f["camion"], "famille": f["famille"], "evenement": "REPONSE", "niveau": "INFO", "regle_detection": "-",
               "reevaluation_de": None, "qualite": None, "features": feats,
               "regles": {"appliquees": res["appliquees"], "gagnante": res["gagnante"], "priorite": res["priorite"],
                          "resolution": res["resolution"], "raison": res["raison"] + f" Appel planifié pour {planifie['echeance']} annulé."},
               "action": res["action"], "action_libelle": LIBELLES[res["action"]], "contrainte": None, "actions_executees": [],
               "attente": None, "appel_planifie": None, "reevaluations": [], "evenements_simultanes": [], "erreurs": res["erreurs"],
               "memoire": {"avant": None, "apres": self._snap(f)}, "appel_annule": planifie}
        f["historique"].append({"timestamp": iso_utc(ts), "action": "NO_ACTION", "regle": res["gagnante"], "canaux": [],
                                "note": "réponse reçue, appel planifié annulé"})
        self.decisions.append(dec)
        return dec

    # ───────────── fin de rejeu ─────────────
    def finaliser(self):
        """Statuts finaux : alertes toujours en attente sans réponse. → mémoire finale JSON-able."""
        for h in self.en_attente:
            h["decision"]["attente"]["issue"] = "toujours en attente à la fin du rejeu"
        for f in self.fiches.values():
            if f["reponse"] is None and f["statut"] == "waiting":
                f["statut"] = "no_response"
        return {a: {**self._snap(f), "camion": f["camion"], "famille": f["famille"], "cloturee": f["cloturee"],
                    "historique": f["historique"]} for a, f in self.fiches.items()}


def _defauts():
    """Valeurs neutres pour les features d'un évènement synthétique (REPONSE)."""
    return {"evenement": "", "niveau": "INFO", "niveau_max": "INFO", "famille": "", "domaine": "", "tentative": 0,
            "appel_immediat": False, "appel_differe": False, "appel_differe_min": 0, "email_prevu": False,
            "urgence": 1.0, "clarte": 1.0, "pertinence": 1.0, "fiabilite": 1.0, "qualite": 1.0, "confirmation": 1.0,
            "attente_steps": 0, "max_attente_steps": 4, "depuis_dernier_email_min": GRAND, "depuis_dernier_appel_min": GRAND,
            "depuis_derniere_action_min": GRAND, "relance_appel_min": 10, "nb_emails": 0, "nb_appels": 0, "reponse_recue": False,
            "email_deja_envoye": False, "niveau_dernier_email": None, "disparue": False, "remplacee": False, "nb_critiques_actifs": 0,
            "nb_evenements_simultanes": 0, "client_strategique": False, "marge_livraison_min": None}
