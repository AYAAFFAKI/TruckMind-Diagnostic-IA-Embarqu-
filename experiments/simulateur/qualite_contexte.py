"""
qualite_contexte.py — v5 : 5e dimension « Adéquation au contexte » + plafond de défauts.

POURQUOI (constat §7ter) : le score du code donnait 1,000 à des textes que Claude jugeait « bon » ou « acceptable ».
Quand les 4 dimensions valent déjà 1,0, une moyenne pondérée vaut 1,0 quels que soient les poids : on ne peut pas
corriger ce « plafond de saturation » en redistribuant les poids. Il faut une dimension qui voie autre chose
(le TON par rapport à la gravité, la COHÉRENCE avec l'état de l'alerte, la lisibilité des valeurs) et un PLAFOND :
un défaut explicite ne doit pas pouvoir être « noyé » dans la moyenne.

COMMENT (sans toucher à decision.py) : decision.py appelle `evaluer_qualite` par son nom de module. Ce fichier fournit
`evaluer_qualite_v5`, qui appelle d'abord l'originale (4 dimensions, inchangées) puis ajoute la 5e dimension et le plafond.
On la branche avec `active(cfg)` (le temps d'un rejeu) ou `activer(cfg)` (définitif pour le processus).
experience.executer_experience() l'active automatiquement si decisions.yaml → qualite.adequation.actif = true.

Tout est calculé PAR LE CODE, de façon déterministe, à partir du texte et du JSON de l'alerte. Aucun nom de scénario.
"""
import contextlib
import json
import re

import decision
import notif_llm

_ORIGINALE = decision.evaluer_qualite            # capturée à l'import, avant tout branchement

# Journal des textes notés (alerte complète + texte) : permet de RECALCULER plus tard le score d'un texte déjà généré
# (rescorer_textes.py) sans rappeler le LLM. Rempli seulement pendant executer_experience().
JOURNAL = []
JOURNALISER = False

# Mots qui déclenchent une consigne d'urgence ; tolérés seulement si la consigne de la RÈGLE les contient déjà.
# (formes impératives seulement : « Immobilisation estimée à 90 min » dans un bloc d'impact n'est pas un ordre)
MOTS_ALARMISTES = ("immobilisez", "arrêtez", "arretez", "stoppez", "évacuez", "evacuez", "immédiatement", "immediatement", "danger")
# Formules qui minimisent : incompatibles avec une alerte CRITIQUE encore ouverte.
MOTS_RASSURANTS = ("aucune action requise", "pas d'inquiétude", "pas d'inquietude", "pas de panique", "à titre informatif",
                   "a titre informatif", "rien d'urgent", "sans gravité", "sans gravite")
# Formules qui annoncent un retour à la normale : incompatibles avec une alerte encore ouverte.
_RE_CLOTURE = re.compile(r"(?<!non )(?<!pas )(?:revenue? à la normale|revenue? a la normale|alerte levée|alerte levee|"
                         r"\brésolue?\b|\bresolue?\b|\brétablie?\b|\bretablie?\b|retour à la normale|retour a la normale)")
_UNITES_COMPTAGE = r"(?:alertes?|incidents?|événements?|evenements?|fois|capteurs?|appels?|ouvertures?)"
_RE_FLOTTANT_COMPTAGE = re.compile(r"\b\d+\.0\s+" + _UNITES_COMPTAGE + r"\b", re.I)

CONTROLES_BLOQUANTS = ("ton_proportionne", "etat_coherent", "action_coherente_cloture", "valeurs_lisibles")
CONTROLES_SOUPLES = ("faits_obligatoires", "action_conforme_regle", "identifiant_non_brut")


def _mots_significatifs(texte, n=6):
    return {m for m in re.findall(r"[a-zéèêàùîôç]{%d,}" % n, (texte or "").lower())}


def controles_adequation(texte, evt, canal):
    """→ dict nom → bool (True = contrôle réussi). Les 4 premiers sont BLOQUANTS (plafond), les 3 autres comptent seulement dans le score."""
    if canal == "email":
        brut = f"{texte.get('objet', '')}\n{texte.get('corps', '')}"
    else:
        brut = texte.get("script", "")
    low = brut.lower()
    evenement, niveau = evt["evenement"], evt["niveau"]
    ouverte = evenement != "RESOLU"
    action_regle = (evt.get("action_recommandee") or "").lower()
    desc_regle = (evt.get("description_technique") or "").lower()
    autorise = action_regle + " " + desc_regle

    alarmiste = [m for m in MOTS_ALARMISTES if m in low and m not in autorise]
    ton_ok = True
    if not ouverte or niveau == "INFO" or niveau == "WARNING":        # clôture / info / warning : pas plus alarmiste que la règle
        ton_ok = not alarmiste
    if ouverte and niveau == "CRITIQUE":                              # critique ouverte : pas de formule rassurante
        ton_ok = ton_ok and not any(m in low for m in MOTS_RASSURANTS)

    etat_ok = True
    if ouverte and _RE_CLOTURE.search(low):                            # alerte ouverte qui annonce sa propre résolution (« non résolue » est correct)
        etat_ok = False
    if not ouverte and canal == "email" and "action recommandée" in low and "aucune action" not in low:
        etat_ok = False                                               # clôture qui garde une section « action recommandée »

    cloture_ok = True
    if not ouverte and action_regle:
        debut = action_regle[:30]
        cloture_ok = debut not in low                                 # la consigne d'urgence de l'alerte ne doit pas être recopiée

    valeurs_ok = not _RE_FLOTTANT_COMPTAGE.search(brut)

    # ── contrôles souples ──
    mots = decision._mots_cles(evt)
    valeur = evt.get("valeur_mesuree")
    nombres = notif_llm._nombres(brut)
    # notif_llm._nombres ignore le signe « - » : on compare donc les valeurs absolues (marge de livraison négative, etc.)
    valeur_ok = valeur is None or any(abs(abs(x) - abs(valeur)) <= 0.51 for x in nombres)
    capteur_ok = (not mots) or any(m in low for m in mots)
    seuil_ok = canal != "email" or "seuil" in low or str(evt.get("seuil_depasse", "")).lower()[:12] in low
    faits_ok = capteur_ok and valeur_ok and seuil_ok

    significatifs = _mots_significatifs(action_regle)
    conforme_ok = (not ouverte) or (not significatifs) or any(m in low for m in significatifs)

    brut_id = evt["camion"]
    id_ok = ("_" not in brut_id) or (brut_id.lower() not in low)

    return {"ton_proportionne": ton_ok, "etat_coherent": etat_ok, "action_coherente_cloture": cloture_ok,
            "valeurs_lisibles": valeurs_ok, "faits_obligatoires": faits_ok, "action_conforme_regle": conforme_ok,
            "identifiant_non_brut": id_ok}


def evaluer_qualite_v5(texte, evt, canal, confirmation_n=None, cfg=None):
    """Même contrat que decision.evaluer_qualite, plus : `adequation`, `globale_brute`, `defauts`.
    `globale` est la moyenne pondérée à 5 dimensions (poids_v5), PLAFONNÉE si un contrôle bloquant échoue."""
    cfg = cfg or decision.charger_config()
    base = _ORIGINALE(texte, evt, canal, confirmation_n, cfg)
    cq = cfg["qualite"]
    ad = cq.get("adequation") or {}
    if not ad.get("actif"):
        return base
    if JOURNALISER:
        JOURNAL.append({"canal": canal, "texte": json.loads(json.dumps(texte, default=str)),
                        "evt": json.loads(json.dumps(evt, default=str))})
    res = controles_adequation(texte, evt, canal)
    adequation = sum(1 for v in res.values() if v) / len(res)
    defauts = [n for n in CONTROLES_BLOQUANTS if not res[n]]
    p = cq["poids_v5"]
    brute = (p["urgence"] * base["urgence"] + p["clarte"] * base["clarte"] + p["pertinence"] * base["pertinence"]
             + p["fiabilite"] * base["fiabilite"] + p["adequation"] * adequation)
    globale = min(brute, ad["plafond_defaut"]) if defauts else brute
    det = dict(base["details"])
    det["adequation"] = [n for n, v in res.items() if not v]
    det["_v5"] = {"adequation": round(adequation, 3), "globale_brute": round(brute, 3), "defauts": defauts}
    return {**base, "adequation": round(adequation, 3), "globale_brute": round(brute, 3), "defauts": defauts,
            "globale": round(globale, 3), "details": det}


def controle_config_v5(cfg):
    """Contrôle de cohérence de la partie v5 de decisions.yaml → liste de problèmes (vide = OK)."""
    p = []
    cq = cfg.get("qualite", {})
    ad = cq.get("adequation")
    if not ad:
        return p
    if ad.get("actif"):
        w = cq.get("poids_v5")
        if not w or set(w) != {"urgence", "clarte", "pertinence", "fiabilite", "adequation"}:
            p.append("qualite.poids_v5 doit contenir urgence, clarte, pertinence, fiabilite, adequation")
        elif abs(sum(w.values()) - 1.0) > 1e-9:
            p.append(f"qualite.poids_v5 : la somme vaut {sum(w.values()):.3f}, attendu 1.0")
        pl = ad.get("plafond_defaut")
        if pl is None or not (cq["seuil_regeneration"] > 0 and pl < cq["seuil_regeneration"]):
            p.append("qualite.adequation.plafond_defaut doit être < seuil_regeneration, sinon un défaut ne déclenche pas la régénération")
        elif pl <= cfg["seuils"]["seuil_qualite_envoi"]:
            p.append("qualite.adequation.plafond_defaut doit être > seuil_qualite_envoi, sinon un défaut seul bloquerait un WARNING")
    return p


def est_active():
    return decision.evaluer_qualite is evaluer_qualite_v5


def activer(cfg=None):
    """Branche la qualité v5 pour tout le processus (si decisions.yaml l'autorise). → True si branchée."""
    cfg = cfg or decision.charger_config()
    if (cfg["qualite"].get("adequation") or {}).get("actif"):
        decision.evaluer_qualite = evaluer_qualite_v5
        return True
    return False


def desactiver():
    decision.evaluer_qualite = _ORIGINALE


@contextlib.contextmanager
def active(cfg=None):
    """`with qualite_contexte.active(cfg): ...` — branche le temps du bloc, puis restaure l'état précédent."""
    avant = decision.evaluer_qualite
    activer(cfg)
    try:
        yield est_active()
    finally:
        decision.evaluer_qualite = avant


def _contenu(texte, canal):
    return (texte.get("objet", "") + "\n" + texte.get("corps", "")) if canal == "email" else texte.get("script", "")


def associer(resultat):
    """Relie chaque texte exécuté du `resultat` à l'alerte qui l'a motivé (via le JOURNAL).
    → {"run|decision_id|canal": {"evt": alerte complète, "alerte_id", "evenement", "niveau", "timestamp"}}"""
    sortie, utilises = {}, set()
    for run in resultat["runs"]:
        for d in run["decisions"]:
            for a in d["actions_executees"]:
                c = _contenu(a["texte"], a["canal"])
                for i, j in enumerate(JOURNAL):
                    if i not in utilises and j["canal"] == a["canal"] and _contenu(j["texte"], j["canal"]) == c \
                            and j["evt"].get("alerte_id") == d["alerte_id"]:
                        utilises.add(i)
                        sortie[f"{run['run_id']}|{d['decision_id']}|{a['canal']}"] = {
                            "evt": j["evt"], "alerte_id": d["alerte_id"], "evenement": d["evenement"],
                            "niveau": d["niveau"], "timestamp": d["timestamp"]}
                        break
    return sortie
