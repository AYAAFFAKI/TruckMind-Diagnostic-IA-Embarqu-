"""
tests_v51.py — Vérifications de la v5.1 (4 corrections). Sans réseau, sans clé Groq, sans MLflow réel.

    python tests_v51.py          # lance tout et affiche ✓ / ✗  (attendu : 11/11)
    pytest tests_v51.py          # compatible pytest

Répartition :  BP1 modèle de test (2) · BP2 dossier de l'évaluation (3) · BP3 libellés et seuil (4) · BP4 structure `plan` (1)
               · BP5 rapport PDF de voyage, paysage (1 — v5.1.1, demande reportlab : pip install reportlab).
tests_decision.py (19) et tests_qualite_v5.py (16 avec --long) ne sont PAS modifiés.
"""
import json
import os
import re
import shutil
import sys
import tempfile

import yaml

import experience as ex
import notif_llm

DOSSIER = os.path.dirname(os.path.abspath(__file__))


class _Env:
    """Modifie des variables d'environnement le temps d'un bloc, puis les remet comme avant."""

    def __init__(self, **kw):
        self.kw, self.avant = kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.avant[k] = os.environ.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def __exit__(self, *a):
        for k, v in self.avant.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ───────────── BP1 — MODELE_TEST lu depuis le .env ─────────────
def test_bp1_modele_test_priorite():
    """MODELE_TEST l'emporte sur LLM_MODEL, qui l'emporte sur la valeur par défaut ; les espaces sont ignorés."""
    with _Env(MODELE_TEST="modele-a", LLM_MODEL="modele-b"):
        assert ex.modele_test() == "modele-a"
    with _Env(MODELE_TEST=None, LLM_MODEL="  modele-b  "):
        assert ex.modele_test() == "modele-b"
    with _Env(MODELE_TEST="   ", LLM_MODEL="modele-b"):
        assert ex.modele_test() == "modele-b", "une valeur vide ne doit pas masquer LLM_MODEL"


def test_bp1_modele_test_defaut_et_documentation():
    """Sans variable : « qwen/qwen3.8-27b ». Le .env.example documente l'ordre ; le notebook n'a plus de nom en dur."""
    with _Env(MODELE_TEST=None, LLM_MODEL=None):
        assert ex.modele_test() == "qwen/qwen3.8-27b"
    with open(os.path.join(DOSSIER, ".env.example"), encoding="utf-8") as f:
        env = f.read()
    assert "MODELE_TEST" in env and "LLM_MODEL" in env and "qwen/qwen3.8-27b" in env
    with open(os.path.join(DOSSIER, "experience_decision.ipynb"), encoding="utf-8") as f:
        nb = json.load(f)
    cellule = next("".join(c["source"]) for c in nb["cells"] if "Cellule 4bis" in "".join(c["source"]))
    assert "MODELE_TEST = ex.modele_test()" in cellule and 'MODELE_TEST = "' not in cellule


# ───────────── BP2 — enregistrer_evaluation trouve le bon dossier ─────────────
def _evaluation(exp_id):
    return {"experiment_id": exp_id, "score_global": 8.0,
            "indicateurs": {"quality": 7.0, "timing": 8.5, "sequencing": 8.5, "memory_usage": 8.0},
            "resume": "test", "points_forts": [], "faiblesses": [], "ameliorations_prioritaires": []}


class _EspionMlflow:
    """Remplace ex.mlflow_enregistrer_evaluation : retient le dossier reçu et vérifie qu'il contient mlflow_run.json."""

    def __init__(self):
        self.dossiers, self.ancien = [], None

    def __enter__(self):
        self.ancien = ex.mlflow_enregistrer_evaluation

        def faux(experiment_id, evaluation, dossier):
            self.dossiers.append(dossier)
            return {"ok": os.path.exists(os.path.join(dossier, "mlflow_run.json")), "run_id": "faux"}
        ex.mlflow_enregistrer_evaluation = faux
        return self

    def __exit__(self, *a):
        ex.mlflow_enregistrer_evaluation = self.ancien


def _deux_exports_meme_nom(base):
    """Reproduit le bug v5 : A exporté (+ run MLflow), puis B exporté sous le MÊME nom → A est archivé en __ancien_…"""
    a = ex.executer_experience(sous_ensemble=["S01"], nom_dossier="T51")
    ch_a = ex.exporter(a, dossier_base=base)
    with open(os.path.join(ch_a["dossier"], "mlflow_run.json"), "w", encoding="utf-8") as f:
        json.dump({"run_id": "r", "experiment_id": a["experiment_id"]}, f)
    b = ex.executer_experience(sous_ensemble=["S01"], nom_dossier="T51")
    if b["experiment_id"] == a["experiment_id"]:           # l'identifiant est à la seconde près : deux essais rapprochés se confondent
        b["experiment_id"] += "-B"
    ch_b = ex.exporter(b, dossier_base=base)
    assert a["experiment_id"] != b["experiment_id"]
    assert not os.path.exists(os.path.join(ch_b["dossier"], "mlflow_run.json")), "B ne doit pas avoir le run de A"
    return a, ch_a, b, ch_b


def test_bp2_evaluation_dossier_archive():
    """Sans `chemins=`, l'évaluation de A (archivé) va dans le dossier archivé de A, où se trouve son mlflow_run.json."""
    base = tempfile.mkdtemp()
    try:
        a, ch_a, b, ch_b = _deux_exports_meme_nom(base)
        with _EspionMlflow() as esp:
            s = ex.enregistrer_evaluation(_evaluation(a["experiment_id"]), a, dossier_base=base, mlflow_log=True)
        assert s["ok"], s
        assert "__ancien_" in s["chemin"], "l'évaluation de A ne doit pas être écrite dans le dossier actif (celui de B)"
        assert os.path.dirname(s["chemin"]) == esp.dossiers[0]
        assert s["mlflow"]["ok"], "mlflow_run.json de A doit être trouvé"
        assert not os.path.exists(os.path.join(ch_b["dossier"], "evaluation_claude.json"))
        # B (dossier actif) reste évaluable séparément
        with _EspionMlflow():
            sb = ex.enregistrer_evaluation(_evaluation(b["experiment_id"]), b, dossier_base=base)
        assert sb["ok"] and os.path.dirname(sb["chemin"]) == ch_b["dossier"]
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_bp2_evaluation_chemins_explicite():
    """`chemins["dossier"]` (retour de exporter) a priorité sur tout chemin dérivé ou mémorisé."""
    base = tempfile.mkdtemp()
    try:
        a, ch_a, b, ch_b = _deux_exports_meme_nom(base)
        archive = ex.dossier_reel(a["experiment_id"])
        ex._DOSSIERS_REELS.pop(a["experiment_id"], None)                       # simule un notebook sans mémoire (autre processus)
        with _EspionMlflow() as esp:
            s = ex.enregistrer_evaluation(_evaluation(a["experiment_id"]), a, dossier_base=base, mlflow_log=True,
                                          chemins={"dossier": archive})
        assert s["ok"] and s["chemin"] == os.path.join(archive, "evaluation_claude.json")
        assert esp.dossiers == [archive] and s["mlflow"]["ok"]
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_bp2_evaluation_dossier_introuvable():
    """Aucun dossier : erreur explicite qui indique `chemins=`, rien n'est écrit, pas d'exception."""
    base = tempfile.mkdtemp()
    try:
        s = ex.enregistrer_evaluation(_evaluation("EXP-INCONNUE"), "EXP-INCONNUE", dossier_base=base)
        assert not s["ok"] and s["chemin"] is None
        assert any("introuvable" in e and "chemins=" in e for e in s["erreurs"]), s["erreurs"]
        assert os.listdir(base) == []
    finally:
        shutil.rmtree(base, ignore_errors=True)


# ───────────── BP3 — libellés lisibles et seuil chiffré ─────────────
def _regles():
    with open(os.path.join(DOSSIER, "rules.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)["regles"]


def _alerte(regle, evenement="OUVERTURE", valeur=38.5):
    """Alerte construite comme le fait rules_engine._base_evt, à partir d'une règle de rules.yaml (aucun nom de scénario)."""
    return {"alerte_id": "ALR-00001", "timestamp": "2026-01-15T08:07:00Z", "step": 1, "camion": "Volvo_FH_001",
            "evenement": evenement, "niveau": regle["niveau"], "regle_id": regle["id"], "regle_nom": regle["nom"],
            "famille": regle["famille"], "domaine": regle["domaine"], "capteur": regle["capteur"],
            "valeur_mesuree": valeur, "unite": regle.get("unite", ""), "seuil_depasse": regle["seuil"],
            "description_technique": regle["description"], "action_recommandee": regle["action"],
            "destinataires": list(regle["destinataires"]), "canaux": list(regle["canaux"]), "appel_apres_min": None,
            "contexte": {"chauffeur": "Chauffeur A", "client": "Client X", "vitesse_kmh": 60.0},
            **({"duree_alerte_min": 12.0} if evenement == "RESOLU" else {})}


def test_bp3_aucune_cle_technique_dans_les_gabarits():
    """Pour chacune des 28 règles, e-mail d'ouverture ET de clôture : aucune clé capteur brute, libellé présent."""
    regles = _regles()
    assert len(regles) >= 28
    for r in regles:
        assert r["capteur"] in notif_llm.LIBELLES_CAPTEURS, f"capteur sans libellé : {r['capteur']}"
        libelle = notif_llm.LIBELLES_CAPTEURS[r["capteur"]]
        for evt in ("OUVERTURE", "RESOLU"):
            corps = notif_llm._gabarit_email(_alerte(r, evt))["corps"]
            assert r["capteur"] not in corps, f"{r['id']} {evt} : clé technique « {r['capteur']} » dans le texte"
            assert libelle in corps, f"{r['id']} {evt} : libellé « {libelle} » absent"
            assert not re.search(r"\b[a-z]+_[a-z_]+\b", corps), f"{r['id']} {evt} : identifiant technique dans le texte"
    assert "_" not in notif_llm.libelle_capteur("capteur_inconnu_x"), "repli : jamais de clé brute"


def test_bp3_seuil_numerique_limite_legale():
    """« > limite légale » devient « > limite légale de 36 t » à l'ouverture comme à la clôture ; idempotent."""
    r = next(x for x in _regles() if x["id"] == "R-SURC-02")
    assert r["seuil"] == "> limite légale", "rules.yaml (protégé) garde son texte : la correction est dans notif_llm"
    with _Env(LIMITE_LEGALE_T=None):
        for evt in ("OUVERTURE", "RESOLU"):
            corps = notif_llm._gabarit_email(_alerte(r, evt))["corps"]
            lignes_seuil = [l for l in corps.split("\n") if "seuil" in l.lower()]       # le NOM de la règle contient aussi « limite légale »
            assert lignes_seuil and all("limite légale de 36 t" in l for l in lignes_seuil), (evt, lignes_seuil)
        a = _alerte(r)
        assert notif_llm.seuil_lisible(a) == "> limite légale de 36 t"
        a["seuil_depasse"] = notif_llm.seuil_lisible(a)
        assert notif_llm.seuil_lisible(a) == "> limite légale de 36 t", "le remplacement doit être idempotent"
        envoye = notif_llm.alerte_pour_llm(_alerte(r))                         # ce que le LLM reçoit
        assert envoye["seuil_depasse"] == "> limite légale de 36 t" and envoye["capteur"] == "Charge transportée"
        assert 36.0 in notif_llm._autorises(_alerte(r)), "le contrôle anti-invention doit autoriser « 36 »"


def test_bp3_seuil_suit_le_env():
    """LIMITE_LEGALE_T=30 dans le .env : le texte annonce 30 t (pas de valeur codée en dur)."""
    r = next(x for x in _regles() if x["id"] == "R-SURC-02")
    with _Env(LIMITE_LEGALE_T="30"):
        corps = notif_llm._gabarit_email(_alerte(r))["corps"]
        assert "limite légale de 30 t" in corps and "36" not in corps


def test_bp3_autres_seuils_inchanges():
    """Seuils déjà chiffrés (ou sans valeur dans l'alerte) : texte identique à rules.yaml, sans « None » ni clé brute."""
    for r in _regles():
        if "limite légale" in r["seuil"]:
            continue
        assert notif_llm.seuil_lisible(_alerte(r)) == r["seuil"], r["id"]
    corps = notif_llm._gabarit_email(_alerte(next(x for x in _regles() if x["id"] == "R-TEMP-03"), valeur=110.8))["corps"]
    assert "Température moteur : 110.8 °C (seuil : ≥ 110 °C)" in corps


# ───────────── BP4 — structure réelle de `plan` ─────────────
def test_bp4_structure_plan_documentee():
    """`runs[].plan` est un dict {id, mode, total_km, elements[{instance, scenario, start_step, fin_step}]},
    et GUIDE §4.5 le dit (et non « une liste »)."""
    res = ex.executer_experience(sous_ensemble=["S01"], nom_dossier="T51")
    plan = res["runs"][0]["plan"]
    assert isinstance(plan, dict) and set(plan) == {"id", "mode", "total_km", "elements"}
    assert plan["elements"] and set(plan["elements"][0]) == {"instance", "scenario", "start_step", "fin_step"}
    with open(os.path.join(DOSSIER, "GUIDE_PHASE1_DECISION_FR.md"), encoding="utf-8") as f:
        guide = f.read()
    paragraphe = guide[guide.index("### 4.5"):guide.index("### 4.6")]
    for mot in ("id", "mode", "total_km", "elements", "instance", "scenario", "start_step", "fin_step"):
        assert f"`{mot}`" in paragraphe, f"§4.5 ne documente pas `{mot}`"


# ───────────── BP5 — rapport PDF de voyage (v5.1.1) ─────────────
def test_bp5_rapport_pdf_voyage_paysage():
    """R-S05 → 1 PDF : le fichier existe, pèse entre 10 et 200 Ko, est en PAYSAGE et compte au moins 8 pages
    (comptage des objets /Type /Page dans le fichier : aucune dépendance supplémentaire)."""
    import rapport_voyage as rv
    base = tempfile.mkdtemp()
    try:
        res = ex.executer_experience(sous_ensemble=["S05"], nom_dossier="T51")
        chemin = os.path.join(base, "R-S05.pdf")
        assert rv.generer_pdf_voyage(res, "R-S05", chemin, evaluation=_evaluation(res["experiment_id"])) == chemin
        assert os.path.exists(chemin)
        taille = os.path.getsize(chemin)
        assert 10 * 1024 < taille <= 200 * 1024, f"taille inattendue : {taille} octets"
        with open(chemin, "rb") as f:
            brut = f.read()
        assert brut.startswith(b"%PDF")
        pages = len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", brut))
        assert pages >= 8, f"{pages} page(s) seulement"
        boites = re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+([0-9.]+)\s+([0-9.]+)\s*\]", brut)
        assert boites and all(float(w) > float(h) for w, h in boites), "le PDF doit être en paysage (largeur > hauteur)"
        try:
            rv.generer_pdf_voyage(res, "R-INCONNU", os.path.join(base, "x.pdf"))
            raise AssertionError("un run inconnu doit lever ValueError")
        except ValueError:
            pass
    finally:
        shutil.rmtree(base, ignore_errors=True)


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_")]

if __name__ == "__main__":
    ok = 0
    for f in TESTS:
        try:
            f()
            print("✓", f.__name__)
            ok += 1
        except Exception as e:                                                   # noqa: BLE001
            import traceback
            print("✗", f.__name__, ":", type(e).__name__, e)
            traceback.print_exc()
    print(f"\n{ok}/{len(TESTS)} tests réussis")
    sys.exit(0 if ok == len(TESTS) else 1)
