"""
tests_decision.py — Vérifications de la phase 1 (sans LLM, sans réseau, ~10 s).

    python tests_decision.py            # lance tout et affiche ✓ / ✗
    python tests_decision.py --long     # ajoute la non-régression du banc d'essai (≈ 45 s)
    pytest tests_decision.py            # compatible pytest

Chaque test correspond à un point de la liste de vérification du cahier des charges.
"""
import copy
import json
import os
import shutil
import sys
import tempfile

import decision
import experience as ex

_CACHE = {}


def resultat():
    """Une seule exécution de l'expérience partagée par les tests (elle est déterministe sans LLM)."""
    if "r" not in _CACHE:
        _CACHE["r"] = ex.executer_experience()
    return _CACHE["r"]


def run_de(rid):
    return next(r for r in resultat()["runs"] if r["run_id"] == rid)


# ───────────── 1. Chargement des fichiers ─────────────
def test_chargement_configurations():
    cfg = decision.charger_config()
    assert decision.controle_config(cfg) == []
    exp = ex.charger_experience()
    assert ex.controle_experience(exp) == []
    assert len(exp["scenarios"]) == 15


# ───────────── 2. Qualité du texte ─────────────
def _alerte_type():
    r = run_de("R-S05")
    from rules_engine import MoteurRegles  # noqa: F401  (import pour montrer la dépendance)
    return r


def test_qualite_dimensions():
    d = next(x for x in run_de("R-S04")["decisions"] if x["actions_executees"])
    for a in d["actions_executees"]:
        q = a["qualite_texte"]
        for k in ("urgence", "clarte", "pertinence", "fiabilite", "globale"):
            assert 0.0 <= q[k] <= 1.0
    # un mauvais texte (nombre inventé, markdown, sections absentes) doit être nettement moins bien noté
    import banc_essai, planificateur
    from datetime import datetime
    from rules_engine import MoteurRegles
    m = MoteurRegles()
    plan = planificateur.planifier(["moteur__extreme_rapide"], mode="sequence", total_km=240.0, seed=1)
    run = banc_essai.executer_plan(plan, seed=3, profil="reactif", moteur=m, debut=datetime(2026, 1, 15, 8))
    evt = next(e for e in run["events"] if e["niveau"] == "CRITIQUE")
    cfg = decision.charger_config()
    import notif_llm
    bon = decision.evaluer_qualite(notif_llm.generer_email(evt, utiliser_llm=False), evt, "email", None, cfg)
    mauvais = decision.evaluer_qualite({"objet": "important", "corps": "**URGENT** la valeur est 987654 !"}, evt, "email", None, cfg)
    assert bon["globale"] > 0.8 and mauvais["globale"] < 0.5, (bon["globale"], mauvais["globale"])
    assert mauvais["nombres_inconnus"], "le nombre inventé doit être détecté"
    appel_mauvais = decision.evaluer_qualite({"script": "Alerte 50% à 12°C"}, evt, "appel", None, cfg)
    assert appel_mauvais["clarte"] < 0.5


# ───────────── 3. Priorités 1 à 5 ─────────────
def test_priorites_1_a_5():
    cfg = decision.charger_config()
    assert set(cfg["priorites"]) == {1, 2, 3, 4, 5}
    utilisees = {r["priorite"] for r in cfg["regles"]}
    assert utilisees == {1, 2, 3, 4, 5}, f"toutes les priorités doivent servir : {utilisees}"
    bad = copy.deepcopy(cfg)
    bad["regles"][0]["priorite"] = 6
    assert any("hors 1..5" in p for p in decision.controle_config(bad))


# ───────────── 4. Choix de la règle, départage, aucune règle ─────────────
def _feats(**kw):
    f = dict(decision._defauts())
    f.update(kw)
    return f


def test_choix_regle_et_priorite():
    cfg = decision.charger_config()
    r = decision.choisir(_feats(evenement="OUVERTURE", niveau="CRITIQUE", appel_immediat=True, email_prevu=True), cfg)
    assert r["gagnante"] == "D-10" and r["action"] == "CALL_THEN_EMAIL"
    # conflit : une réponse reçue (priorité 1) l'emporte sur l'appel immédiat (priorité 2)
    r = decision.choisir(_feats(evenement="OUVERTURE", niveau="CRITIQUE", appel_immediat=True, email_prevu=True, reponse_recue=True), cfg)
    assert r["gagnante"] == "D-01" and r["action"] == "NO_ACTION"
    perdante = next(p for p in r["resolution"]["perdantes"] if p["id"] == "D-10")
    assert "priorité" in perdante["raison"]


def test_departage_deterministe():
    cfg = decision.charger_config()
    cfg = copy.deepcopy(cfg)
    base = {"priorite": 3, "action": "EMAIL", "raison": "x"}
    mk = lambda i, q, a: {**base, "id": i, "nom": i, "quand": q, "action": a, "_code": compile(q, i, "eval"),
                          "specificite": q.count(" and ") + 1}
    # même priorité : la plus spécifique gagne
    cfg["regles"] = [mk("Z-1", "evenement == 'OUVERTURE'", "EMAIL"), mk("A-1", "evenement == 'OUVERTURE' and niveau == 'CRITIQUE'", "CALL")]
    r = decision.choisir(_feats(evenement="OUVERTURE", niveau="CRITIQUE"), cfg)
    assert r["gagnante"] == "A-1" and r["resolution"]["mode"] == "departage_specificite"
    # même priorité et même spécificité : l'identifiant le plus petit gagne, quel que soit l'ordre dans le fichier
    for ordre in (("B-2", "A-2"), ("A-2", "B-2")):
        cfg["regles"] = [mk(i, "evenement == 'OUVERTURE'", "EMAIL" if i == "A-2" else "CALL") for i in ordre]
        r = decision.choisir(_feats(evenement="OUVERTURE"), cfg)
        assert r["gagnante"] == "A-2" and r["resolution"]["mode"] == "departage_identifiant"


def test_aucune_regle():
    cfg = decision.charger_config()
    r = decision.choisir(_feats(evenement="INCONNU"), cfg)
    assert r["gagnante"] is None and r["action"] == "NO_ACTION" and r["resolution"]["mode"] == "aucune_regle"
    assert "aucune_regle" in r["raison"]


# ───────────── 5. Mémoire ─────────────
def test_memoire_mise_a_jour():
    r = run_de("R-S04")
    mem = r["memoire_finale"]
    for a, fiche in mem.items():
        ds = [d for d in r["decisions"] if d["alerte_id"] == a]
        emails = sum(1 for d in ds for x in d["actions_executees"] if x["canal"] == "email")
        appels = sum(1 for d in ds for x in d["actions_executees"] if x["canal"] == "appel")
        assert fiche["nb_emails"] == emails and fiche["nb_appels"] == appels
        for d in ds:                                              # avant/après cohérents
            if d["memoire"]["avant"]:
                assert d["memoire"]["apres"]["nb_actions"] >= d["memoire"]["avant"]["nb_actions"]


# ───────────── 6. Réponse → arrêt du suivi ─────────────
def test_reponse_arrete_le_suivi():
    r = run_de("R-S07")
    rep = next(d for d in r["decisions"] if d["evenement"] == "REPONSE")
    assert rep["action"] == "NO_ACTION" and rep["regles"]["gagnante"] == "D-01" and rep["appel_annule"]
    for d in r["decisions"]:
        if d["alerte_id"] == rep["alerte_id"] and d["timestamp"] > rep["timestamp"] and d["evenement"] != "RESOLU":
            assert not d["actions_executees"], "aucune action après la réponse"


# ───────────── 7. Attente et relance ─────────────
def test_attente_et_relance():
    r10 = run_de("R-S10")
    waits = [d for d in r10["decisions"] if d["action"] == "WAIT"]
    assert waits and all(w["attente"]["attend"] and w["attente"]["prochaine_reevaluation"] for w in waits)
    assert any(d.get("attente_terminee") and d["action"] == "NO_ACTION" for d in r10["decisions"]), "attente abandonnée (source non confirmée)"
    assert not any(d["action"] != "WAIT" and d["actions_executees"] and d["regle_detection"] == "R-TEMP-01" and d["step"] < 20
                   for d in r10["decisions"]), "aucun e-mail sur une sonde instable avant la récidive"
    cfg = decision.charger_config()                                  # expiration du délai d'attente (D-32), testée directement
    f = _feats(evenement="OUVERTURE", niveau="WARNING", email_prevu=True, fiabilite=0.5, qualite=0.9, attente_steps=4, max_attente_steps=4)
    r = decision.choisir(f, cfg)
    assert r["gagnante"] == "D-32" and r["action"] == "NO_ACTION"
    r = decision.choisir({**f, "attente_steps": 1}, cfg)
    assert r["gagnante"] == "D-31" and r["action"] == "WAIT" and r["attend"] and r["reevaluation_steps"] == 1
    assert any(d.get("attente_terminee") and d["actions_executees"] for d in run_de("R-S02")["decisions"]), "attente confirmée → e-mail"
    s04 = [d["action"] for d in run_de("R-S04")["decisions"]]
    assert "EMAIL_THEN_CALL" in s04 and "CALL" in s04 and "RETRY_CALL" in s04


# ───────────── 8. Actions conflictuelles / dupliquées ─────────────
def test_pas_de_doublon_ni_conflit():
    for r in resultat()["runs"]:
        assert not [a for a in r["anomalies"] if a["type"] in ("action_dupliquee", "action_apres_reponse")], (r["run_id"], r["anomalies"])
        appels_par_step = {}
        for d in r["decisions"]:
            if any(x["canal"] == "appel" for x in d["actions_executees"]):
                appels_par_step.setdefault((d["camion"], d["step"]), []).append(d["alerte_id"])
        assert all(len(v) == 1 for v in appels_par_step.values()), f"{r['run_id']} : 2 appels au même step"
    assert resultat()["resume"]["nb_contraintes_appliquees"] >= 1, "la contrainte d'appel exclusif doit servir au moins une fois"


# ───────────── 9. Effet de l'ordre ─────────────
def test_effet_ordre():
    ids = {r["run_id"] for r in resultat()["runs"]}
    assert {"R-G1-A", "R-G1-B", "R-G3-A", "R-G3-B"} <= ids
    a, b = run_de("R-G1-A")["plan"]["elements"], run_de("R-G1-B")["plan"]["elements"]
    assert [e["scenario"] for e in a] != [e["scenario"] for e in b], "les deux ordres doivent différer réellement"
    assert resultat()["comparaison_ordres"], "la comparaison des ordres doit être produite"


# ───────────── 10. Scénarios seuls et combinés ─────────────
def test_runs_seuls_et_combines():
    runs = resultat()["runs"]
    assert sum(r["type"] == "separe" for r in runs) == 15
    assert sum(r["type"] == "groupe" for r in runs) == 5
    assert resultat()["erreurs"] == []
    simult = run_de("R-G2-A")
    assert len(simult["plan"]["elements"]) == 2 and simult["plan"]["mode"].startswith("che")


# ───────────── 11. JSON ─────────────
def test_json_valide():
    r = resultat()
    assert ex.valider_json(r) == []
    json.dumps(r)
    cass = copy.deepcopy(r)
    del cass["runs"][0]["decisions"][0]["regles"]["gagnante"]
    assert ex.valider_json(cass), "un JSON incomplet doit être détecté"
    cass = copy.deepcopy(r)
    cass["runs"][0]["decisions"][0]["action"] = "TELEPORTER"
    assert any("action invalide" in p for p in ex.valider_json(cass))


# ───────────── 12. Markdown ─────────────
def test_markdown_prompt():
    r = resultat()
    md = ex.construire_prompt_md(r)
    assert r["experiment_id"] in md and "```json" in md and "score_global" in md
    for k in ("Urgency", "Priorités 1 à 5", "Effet de l'ordre", "memory_usage"):
        assert k in md
    assert len(md) < 250_000, "le prompt doit rester envoyable à Claude"
    parts = md.split("## 7. Données JSON (version compacte)")[1]
    bloc = parts.split("```json\n")[1].split("\n```")[0]
    assert json.loads(bloc)["experiment_id"] == r["experiment_id"]


# ───────────── 13. Évaluation unique ─────────────
def _eval(exp_id, **kw):
    e = {"experiment_id": exp_id, "score_global": 7.5,
         "indicateurs": {"quality": 8, "timing": 7, "sequencing": 7.5, "memory_usage": 7},
         "resume": "ok", "points_forts": ["a"], "faiblesses": ["b"], "ameliorations_prioritaires": ["c"]}
    e.update(kw)
    return e


def test_evaluation_validation_et_unicite():
    r = resultat()
    ok, err, av, norm = ex.valider_evaluation(_eval(r["experiment_id"]), r["experiment_id"])
    assert ok and norm["score_pondere"] == round(0.35 * 8 + 0.25 * 7 + 0.2 * 7.5 + 0.2 * 7, 2)
    assert not ex.valider_evaluation(_eval(r["experiment_id"], score_global=11), r["experiment_id"])[0]
    assert not ex.valider_evaluation(_eval("EXP-AUTRE"), r["experiment_id"])[0]
    assert not ex.valider_evaluation(_eval(r["experiment_id"], indicateurs={"quality": 8}), r["experiment_id"])[0]
    assert not ex.valider_evaluation(_eval(r["experiment_id"], score_global="bon"), r["experiment_id"])[0]
    _, _, av, _ = ex.valider_evaluation(_eval(r["experiment_id"], score_global=2.0), r["experiment_id"])
    assert any("s'écarte" in x for x in av)
    base = tempfile.mkdtemp()
    try:
        ex.exporter(r, dossier_base=base)
        s1 = ex.enregistrer_evaluation(_eval(r["experiment_id"]), r, dossier_base=base)
        assert s1["ok"] and os.path.exists(s1["chemin"])
        s2 = ex.enregistrer_evaluation(_eval(r["experiment_id"]), r, dossier_base=base)
        assert not s2["ok"] and "une seule" in s2["erreurs"][0]
    finally:
        shutil.rmtree(base, ignore_errors=True)


# ───────────── 14. MLflow : expérience + évaluation dans le MÊME run ─────────────
def test_mlflow_meme_run():
    try:
        import mlflow  # noqa: F401
    except ImportError:
        print("   (mlflow non installé : test ignoré)")
        return
    r = resultat()
    base = tempfile.mkdtemp()
    ancien = {k: os.environ.get(k) for k in ("MLFLOW_TRACKING_URI", "MLFLOW_EXPERIMENT_NAME")}
    os.environ["MLFLOW_TRACKING_URI"] = "file:" + os.path.join(base, "mlruns")
    os.environ["MLFLOW_EXPERIMENT_NAME"] = "test-truckmind"
    try:
        chemins = ex.exporter(r, dossier_base=base)
        info = ex.mlflow_enregistrer(r, chemins)
        res = ex.enregistrer_evaluation(_eval(r["experiment_id"]), r, dossier_base=base, mlflow_log=True)
        assert res["ok"] and res["mlflow"]["ok"] and res["mlflow"]["run_id"] == info["run_id"]
        import mlflow as ml
        run = ml.tracking.MlflowClient().get_run(info["run_id"])
        assert run.data.tags["experiment_id"] == r["experiment_id"] and run.data.tags["evaluation_claude"] == "faite"
        assert run.data.metrics["eval_score_global"] == 7.5 and "qualite_globale_moy" in run.data.metrics
        assert "decisions_yaml" in run.data.tags and "priorites" in run.data.params
        # un run qui ne correspond pas à l'expérience est refusé
        faux = _eval(r["experiment_id"])
        ok, _, _, norm = ex.valider_evaluation(faux, r["experiment_id"])
        with open(os.path.join(chemins["dossier"], "mlflow_run.json"), encoding="utf-8") as f:
            j = json.load(f)
        ml.tracking.MlflowClient().set_tag(j["run_id"], "experiment_id", "EXP-AUTRE")
        assert not ex.mlflow_enregistrer_evaluation(r["experiment_id"], norm, chemins["dossier"])["ok"]
    finally:
        for k, v in ancien.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(base, ignore_errors=True)


# ───────────── 14 bis. LLM simulé : régénération puis repli sur le gabarit ─────────────
def test_llm_simule_regeneration_et_repli():
    import notif_llm
    from datetime import datetime
    import banc_essai, planificateur
    from rules_engine import MoteurRegles
    appels = {"n": 0}

    def faux_llm(systeme, utilisateur, **kw):
        appels["n"] += 1
        if appels["n"] % 5 == 0:
            raise RuntimeError("panne API simulée")
        return json.dumps({"objet": "important", "corps": "**URGENT** valeur 987654"})      # mauvais texte à chaque fois
    ancien = (notif_llm.llm_disponible, notif_llm.appeler_llm)
    notif_llm.llm_disponible, notif_llm.appeler_llm = (lambda: True), faux_llm
    try:
        m = MoteurRegles()
        d = decision.Decideur(m, utiliser_llm=True)
        assert d.utiliser_llm
        plan = planificateur.planifier(["moteur__extreme_rapide"], mode="sequence", total_km=240.0, seed=1)
        run = banc_essai.executer_plan(plan, seed=3, profil="reactif", decideur=d, debut=datetime(2026, 1, 15, 8))
        textes = [a for x in run["decisions"] for a in x["actions_executees"]]
        assert textes and all(t["texte"]["source"] == "gabarit" for t in textes), "mauvais textes LLM → gabarit"
        assert all(len(t["essais"]) >= 2 or t["essais"][0].get("erreur") for t in textes), "régénération ou erreur tracée"
        assert any(len(t["essais"]) >= 2 for t in textes), "au moins une régénération tracée"
        assert any(e.get("erreur") for t in textes for e in t["essais"]), "les erreurs sont tracées"
        assert all(t["qualite_texte"]["globale"] > 0.8 for t in textes)
    finally:
        notif_llm.llm_disponible, notif_llm.appeler_llm = ancien


# ───────────── 15. Reproductibilité ─────────────
def test_reproductible_sans_llm():
    a = resultat()
    b = ex.executer_experience()
    seq = lambda r: [[(d["action"], d["regles"]["gagnante"], d["timestamp"]) for d in run["decisions"]] for run in r["runs"]]
    assert seq(a) == seq(b)


# ───────────── 16. Non-régression du banc d'essai (option --long) ─────────────
def test_non_regression_banc_essai(long=False):
    from banc_essai import executer_batch, synthese
    from planificateur import planifier, plan_vide
    from scenarios import SCENARIOS
    solo = [planifier([n], seed=3) for n, d in SCENARIOS.items() if "attendu" in d]
    normaux = [plan_vide(seed=s) for s in range(10)]
    L, R, _ = executer_batch(solo + normaux, profils=("absent",), seeds=(7,), verbeux=False)
    s = synthese(L, R)
    assert s["detection_%"] == 100.0 and s["niveau_exact_%"] == 100.0 and s["appel_exact_%"] == 100.0
    assert s["alertes_sur_trajets_normaux"] == 0 and s["fausses_alertes_total"] == 0


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    echecs = 0
    for nom, f in tests:
        try:
            f()
            print(f"✓ {nom}")
        except Exception as e:                       # noqa: BLE001
            echecs += 1
            import traceback
            print(f"✗ {nom} : {type(e).__name__}: {e}")
            traceback.print_exc(limit=3)
    print(f"\n{len(tests) - echecs}/{len(tests)} tests réussis")
    sys.exit(1 if echecs else 0)
