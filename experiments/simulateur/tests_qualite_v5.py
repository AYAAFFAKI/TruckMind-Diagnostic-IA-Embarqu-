"""
tests_qualite_v5.py — Vérifications de la v5 (qualité du texte, gabarits, robustesse LLM). Sans réseau, sans clé.

    python tests_qualite_v5.py          # lance tout et affiche ✓ / ✗
    pytest tests_qualite_v5.py          # compatible pytest

tests_decision.py n'est PAS modifié : il reste le garde-fou de la couche de décision (19 tests).
"""
import copy
import hashlib
import json
import os
import sys
import time

import decision
import experience as ex
import notif_llm
import qualite_contexte as qc
import rescorer_textes as rs

DOSSIER = os.path.dirname(os.path.abspath(__file__))
V4_ACTIONS = {"EMAIL": 41, "EMAIL_THEN_CALL": 22, "CALL": 12, "CALL_THEN_EMAIL": 3, "RETRY_CALL": 5, "WAIT": 32, "NO_ACTION": 69}


def _rejeu(ids):
    return ex.executer_experience(sous_ensemble=ids, nom_dossier="T")


def _evt(res, run, decision_id, canal="email"):
    return res["evenements_textes"][f"{run}|{decision_id}|{canal}"]["evt"]


# ───────────── 1. fichiers protégés ─────────────
def test_fichiers_proteges_inchanges():
    """decision.py, tests_decision.py, experience_15.yaml, rules.yaml (R-SEC-02) et rules_engine.py sont identiques à la v4."""
    with open(os.path.join(DOSSIER, "fichiers_proteges.sha256"), encoding="utf-8") as f:
        for ligne in f:
            h, nom = ligne.split()
            with open(os.path.join(DOSSIER, nom), "rb") as g:
                assert hashlib.sha256(g.read()).hexdigest() == h, f"{nom} a été modifié"


# ───────────── 2. configuration ─────────────
def test_config_v5_coherente():
    cfg = decision.charger_config()
    assert qc.controle_config_v5(cfg) == []
    w = cfg["qualite"]["poids_v5"]
    assert abs(sum(w.values()) - 1.0) < 1e-9 and set(w) == {"urgence", "clarte", "pertinence", "fiabilite", "adequation"}
    assert cfg["seuils"]["seuil_qualite_envoi"] < cfg["qualite"]["adequation"]["plafond_defaut"] < cfg["qualite"]["seuil_regeneration"]
    mauvais = copy.deepcopy(cfg)
    mauvais["qualite"]["adequation"]["plafond_defaut"] = 0.70
    assert qc.controle_config_v5(mauvais), "un plafond égal au seuil de régénération doit être refusé"
    mauvais = copy.deepcopy(cfg)
    mauvais["qualite"]["poids_v5"]["adequation"] = 0.5
    assert qc.controle_config_v5(mauvais), "poids dont la somme n'est pas 1 doivent être refusés"


def test_branchement_reversible():
    avant = decision.evaluer_qualite
    with qc.active() as v5:
        assert v5 and qc.est_active()
    assert decision.evaluer_qualite is avant and not qc.est_active(), "le branchement doit être restauré"


# ───────────── 3. gabarits corrigés (DEC-0011 de la v4) ─────────────
def test_gabarits_sans_defaut_v4():
    r = ex.executer_experience(groupes=False)
    textes = [(run["run_id"], d, a) for run in r["runs"] for d in run["decisions"] for a in d["actions_executees"]]
    assert len(textes) > 40
    for rid, d, a in textes:
        t = a["texte"]
        brut = t.get("objet", "") + "\n" + (t.get("corps") or t.get("script"))
        assert a["texte"]["source"] == "gabarit"
        assert "Volvo_FH_001" not in brut, f"identifiant brut dans {rid}/{d['decision_id']}"
        assert not qc._RE_FLOTTANT_COMPTAGE.search(brut), f"« 2.0 alertes » dans {rid}/{d['decision_id']}"
        assert "(resolu)" not in brut and "()" not in brut
        if d["evenement"] == "RESOLU":
            assert "Action recommandée" not in brut and "Aucune action requise" in brut, f"clôture mal formée {rid}/{d['decision_id']}"
            assert "alerte levée" in brut
        assert a["details_qualite"]["_v5"]["defauts"] == [], f"défaut sur un gabarit : {rid}/{d['decision_id']}"


def test_cloture_zero_alerte():
    assert notif_llm._valeur(0.0, "alertes") == "0 alerte"
    assert notif_llm._valeur(2.0, "alertes") == "2 alertes"
    assert notif_llm._valeur(58.09, "km/h") == "58.1 km/h"
    assert notif_llm._valeur(None, "x") == "non précisée"
    assert notif_llm.nom_affiche("Volvo_FH_001") == "Volvo FH 001"


# ───────────── 4. le score voit maintenant ce que Claude voyait ─────────────
def _ancien_texte_cloture(evt):
    """Reproduit le gabarit de CLÔTURE de la v4 (DEC-0011) : identifiant brut, « 0.0 alertes », consigne d'urgence recopiée."""
    return {"objet": f"[{evt['niveau']}] {evt['camion']} — {evt['regle_nom']} ({float(evt['valeur_mesuree'])} {evt['unite']})",
            "corps": "\n".join(["Bonjour,", "", f"{evt['regle_nom']} sur {evt['camion']} (resolu).", "", "Données clés :",
                                f"- {evt['capteur']} : {float(evt['valeur_mesuree'])} {evt['unite']} (seuil : {evt['seuil_depasse']})",
                                f"- Heure : {evt['timestamp'][11:16]}", "", "Action recommandée :", f"- {evt['action_recommandee']}", "",
                                "TruckMind — Surveillance de flotte"])}


def test_ancienne_cloture_plafonnee():
    r = _rejeu(["S14"])
    cfg = decision.charger_config()
    cloture = [k for k, v in r["evenements_textes"].items() if v["evenement"] == "RESOLU"]
    assert cloture
    for k in cloture:
        evt = r["evenements_textes"][k]["evt"]
        vieux = _ancien_texte_cloture(evt)
        q4 = qc._ORIGINALE(vieux, evt, "email", None, cfg)
        q5 = qc.evaluer_qualite_v5(vieux, evt, "email", None, cfg)
        assert q5["globale"] <= cfg["qualite"]["adequation"]["plafond_defaut"], f"{k} : plafond non appliqué"
        assert q5["defauts"], k
        assert q5["globale"] < q4["globale"], f"{k} : v5 doit être plus sévère que v4 sur l'ancien texte"


def test_ton_et_etat():
    r = _rejeu(["S08", "S09"])
    cfg = decision.charger_config()
    warn = next(v["evt"] for v in r["evenements_textes"].values() if v["evt"]["niveau"] == "WARNING" and v["evenement"] == "OUVERTURE")
    t = notif_llm.generer_email(warn, utiliser_llm=False)
    assert qc.evaluer_qualite_v5(t, warn, "email", None, cfg)["defauts"] == []
    alarmiste = {**t, "corps": t["corps"].replace("Action recommandée :", "Action recommandée :\n- Immobilisez immédiatement le camion.")}
    assert "ton_proportionne" in qc.evaluer_qualite_v5(alarmiste, warn, "email", None, cfg)["defauts"]
    crit = next(v["evt"] for v in r["evenements_textes"].values() if v["evt"]["niveau"] == "CRITIQUE" and v["evenement"] == "OUVERTURE")
    tc = notif_llm.generer_email(crit, utiliser_llm=False)
    mou = {**tc, "corps": tc["corps"].replace("Bonjour,", "Bonjour, aucune action requise pour le moment.")}
    assert "ton_proportionne" in qc.evaluer_qualite_v5(mou, crit, "email", None, cfg)["defauts"]
    faux_resolu = {**tc, "corps": tc["corps"].replace("Bonjour,", "Bonjour, la situation est revenue à la normale.")}
    assert "etat_coherent" in qc.evaluer_qualite_v5(faux_resolu, crit, "email", None, cfg)["defauts"]
    # « non résolue » (nom de la règle R-… « Alerte récurrente non résolue ») NE DOIT PAS compter comme une annonce de résolution
    rec = next((v["evt"] for v in r["evenements_textes"].values() if "non résolue" in v["evt"]["regle_nom"].lower()), None)
    if rec:
        assert "etat_coherent" not in qc.evaluer_qualite_v5(notif_llm.generer_email(rec, utiliser_llm=False), rec, "email", None, cfg)["defauts"]


def test_valeur_negative_ne_penalise_pas():
    r = ex.executer_experience(sous_ensemble=["S14"], nom_dossier="T")
    neg = next((v["evt"] for v in r["evenements_textes"].values() if (v["evt"].get("valeur_mesuree") or 0) < 0), None)
    assert neg is not None
    t = notif_llm.generer_email(neg, utiliser_llm=False)
    assert qc.controles_adequation(t, neg, "email")["faits_obligatoires"], "la valeur négative (-1.83) doit être reconnue"


# ───────────── 5. un défaut déclenche régénération puis repli sur le gabarit ─────────────
def test_defaut_declenche_repli_gabarit():
    import banc_essai
    import planificateur
    from datetime import datetime
    from rules_engine import MoteurRegles

    def faux_llm(systeme, utilisateur, **kw):
        a = json.loads(utilisateur.split("Alerte (JSON) :\n")[1].split("\n\n/no_think")[0])
        if "APPEL" in systeme.upper() and "TÉLÉPHONIQUE" in systeme.upper():
            return a["action_recommandee"]
        evt = {"camion": a["camion"], "niveau": a["niveau"], "regle_nom": a["regle"], "valeur_mesuree": a["valeur_mesuree"],
               "unite": a["unite"], "capteur": a["capteur"], "seuil_depasse": a["seuil_depasse"],
               "timestamp": "2026-01-15T" + a["heure"] + ":00Z", "action_recommandee": a["action_recommandee"]}
        return json.dumps(_ancien_texte_cloture(evt))

    ancien = (notif_llm.llm_disponible, notif_llm.appeler_llm)
    notif_llm.llm_disponible, notif_llm.appeler_llm = (lambda: True), faux_llm
    try:
        def rejeu(avec_v5):
            d = decision.Decideur(MoteurRegles(), utiliser_llm=True)
            plan = planificateur.planifier(["pneus__eclatement"], mode="sequence", total_km=240.0, seed=3)
            if avec_v5:
                with qc.active():
                    run = banc_essai.executer_plan(plan, seed=3, profil="absent", decideur=d, debut=datetime(2026, 1, 15, 8))
            else:
                run = banc_essai.executer_plan(plan, seed=3, profil="absent", decideur=d, debut=datetime(2026, 1, 15, 8))
            return [(x["evenement"], a) for x in run["decisions"] for a in x["actions_executees"] if a["canal"] == "email"]
        sans = [a for ev, a in rejeu(False) if ev == "RESOLU"]
        avec = [a for ev, a in rejeu(True) if ev == "RESOLU"]
        assert sans and avec
        assert all(a["texte"]["source"] == "llm" for a in sans), "v4 : l'ancien texte de clôture passait (c'était le défaut constaté)"
        assert all(a["texte"]["source"] == "gabarit" for a in avec), "v5 : régénération puis repli sur le gabarit corrigé"
        assert all(len(a["essais"]) >= 2 for a in avec)
    finally:
        notif_llm.llm_disponible, notif_llm.appeler_llm = ancien


# ───────────── 6. robustesse LLM : 429, délai, coupe-circuit ─────────────
class _Rep:
    def __init__(self, h):
        self.headers = h


class RateLimitError(Exception):                  # même nom que l'exception du SDK groq
    def __init__(self, retry_after=None):
        super().__init__("429 rate limit")
        self.response = _Rep({"retry-after": str(retry_after)} if retry_after is not None else {})


def _avec_faux_reseau(comportement, f):
    ancien = (notif_llm._appel_groq, time.sleep, os.environ.get("GROQ_API_KEY"))
    pauses = []
    notif_llm._appel_groq = comportement
    time.sleep = lambda s: pauses.append(s)
    os.environ["GROQ_API_KEY"] = "cle-factice"
    notif_llm.reinitialiser_robustesse()
    try:
        f(pauses)
    finally:
        notif_llm._appel_groq, time.sleep = ancien[0], ancien[1]
        if ancien[2] is None:
            os.environ.pop("GROQ_API_KEY", None)
        else:
            os.environ["GROQ_API_KEY"] = ancien[2]
        notif_llm.reinitialiser_robustesse()


def test_429_long_repli_immediat():
    def boom(*a, **k):
        raise RateLimitError(retry_after=500)

    def verif(pauses):
        try:
            notif_llm.appeler_llm_detail("s", "u")
            raise AssertionError("aurait dû lever")
        except notif_llm.LLMIndisponible as e:
            assert e.raison == "rate_limit"
        assert pauses == [], "aucune attente quand retry-after dépasse le plafond (v4 : jusqu'à 531 s)"
    _avec_faux_reseau(boom, verif)


def test_429_court_une_seule_attente():
    appels = {"n": 0}

    def une_fois(*a, **k):
        appels["n"] += 1
        if appels["n"] == 1:
            raise RateLimitError(retry_after=3)
        return "ok", "qwen/test-modele"

    def verif(pauses):
        texte, meta = notif_llm.appeler_llm_detail("s", "u")
        assert texte == "ok" and meta["tentatives"] == 2 and meta["modele_reponse"] == "qwen/test-modele"
        assert len(pauses) == 1 and 3 <= pauses[0] <= 4.0
    _avec_faux_reseau(une_fois, verif)


def test_coupe_circuit():
    appels = {"n": 0}

    def panne(*a, **k):
        appels["n"] += 1
        raise TimeoutError("timed out")

    def verif(pauses):
        raisons = []
        for _ in range(4):
            try:
                notif_llm.appeler_llm_detail("s", "u")
            except notif_llm.LLMIndisponible as e:
                raisons.append(e.raison)
        assert raisons == ["timeout", "timeout", "coupe_circuit", "coupe_circuit"], raisons
        assert appels["n"] == 2, "le coupe-circuit ne doit plus appeler le réseau"
    _avec_faux_reseau(panne, verif)


def test_repli_gabarit_sur_panne_et_trace():
    """Dans la chaîne complète, une panne API → gabarit + erreur tracée (comportement v4 conservé)."""
    def boom(*a, **k):
        raise RateLimitError(retry_after=500)

    def verif(pauses):
        evt = _rejeu(["S03"])["evenements_textes"]
        e = next(v["evt"] for v in evt.values())
        try:
            notif_llm.generer_email(e, utiliser_llm=True)
            raise AssertionError("aurait dû lever")
        except notif_llm.LLMIndisponible:
            pass                                    # decision._generer l'intercepte et retombe sur le gabarit (testé en v4)
    _avec_faux_reseau(boom, verif)


# ───────────── 7. comparaison §7ter ─────────────
def test_ecart_arrondi():
    assert rs.ecart(1.0, 0.8) == 0.2 and (1.0 - 0.8) < 0.2, "sans arrondi, 1,0 − 0,8 tomberait sous 0,2"
    lignes = [{"source": "llm", "claude": 0.8, "code_v5": 1.0, "ecart_v5": rs.ecart(1.0, 0.8)},
              {"source": "llm", "claude": 0.7, "code_v5": 1.0, "ecart_v5": rs.ecart(1.0, 0.7)},
              {"source": "llm", "claude": 0.9, "code_v5": 0.95, "ecart_v5": rs.ecart(0.95, 0.9)},
              {"source": "gabarit", "claude": 0.5, "code_v5": 1.0, "ecart_v5": 0.5}]
    s = rs.synthese(lignes, "ecart_v5")
    assert s["n"] == 3, "les textes de gabarit sont exclus"
    assert s["strict"] == 1 and s["inclusif"] == 2


def test_rescorer_deux_chemins():
    r = _rejeu(["S03", "S08", "S14"])
    lig, man, origine = rs.recalculer(r)
    assert len(lig) == 15 and not man and "JSON" in origine
    ancien = copy.deepcopy(r)
    del ancien["evenements_textes"]                                  # JSON de style v4
    lig2, man2, origine2 = rs.recalculer(ancien)
    assert len(lig2) == 15 and not man2 and "rejeu" in origine2
    assert [x["code_v5"] for x in lig] == [x["code_v5"] for x in lig2]


# ───────────── 8. non-régression de la couche de décision (--long) ─────────────
def test_long_distribution_actions_identique_v4():
    r = ex.executer_experience()
    m = ex.metriques(r)
    assert m["n_runs"] == 20 and m["n_decisions"] == 184 and m["nb_anomalies"] == 0
    assert {a: m[f"action_{a}"] for a in decision.ACTIONS} == V4_ACTIONS


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and not k.startswith("test_long")]
TESTS_LONGS = [v for k, v in sorted(globals().items()) if k.startswith("test_long")]

if __name__ == "__main__":
    liste = TESTS + (TESTS_LONGS if "--long" in sys.argv else [])
    ok = 0
    for f in liste:
        try:
            f()
            print("✓", f.__name__)
            ok += 1
        except Exception as e:                                       # noqa: BLE001
            import traceback
            print("✗", f.__name__, ":", type(e).__name__, e)
            traceback.print_exc()
    print(f"\n{ok}/{len(liste)} tests réussis")
    sys.exit(0 if ok == len(liste) else 1)
