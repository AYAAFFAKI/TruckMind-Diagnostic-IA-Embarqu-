"""TruckMind v6 — Logistics metrics aggregated from SQLite and frozen reference runs."""
import json
from pathlib import Path
from flask import current_app
from app.db import query_one


def get_logistics_reference_metrics(company_id: str) -> dict:
    """Compute logistics KPIs without modifying the frozen reference experiment.

    `progression_pct` never reaches 95% in the frozen 20-run extract, so the
    exact completion-rate formula is exposed as unavailable. A clearly labelled
    proxy based on the final delivery margin per run is provided instead.
    """
    active_eta = query_one(
        """SELECT ROUND(AVG(COALESCE(NULLIF(remaining_eta_h, 0), duree_estimee_h)), 2) AS eta_moy_h
           FROM missions WHERE company_id = ? AND statut IN ('en_cours', 'en_retard')""",
        (company_id,),
    ) or {}

    result = {
        "pct_livraisons_a_heure_exact": None,
        "pct_livraisons_a_heure_proxy": None,
        "retard_moyen_min": None,
        "temps_attente_moyen_min": None,
        "alertes_total": 0,
        "alertes_traitees": 0,
        "alertes_non_repondues": 0,
        "alertes_actives": 0,
        "delai_premiere_action_moy_min": None,
        "eta_moyen_actif_h": active_eta.get("eta_moy_h"),
        "nb_runs_reference": 0,
        "data_origin": "estimated_reference",
        "note": "Le taux exact à progression >=95% est indisponible car l'extrait figé s'arrête avant la fin des trajets; le proxy utilise la marge de livraison finale de chaque run.",
    }

    ref_path: Path = current_app.config["RESULTATS_JSON_PATH"]
    if not ref_path.exists():
        result["data_origin"] = "unavailable"
        return result
    try:
        raw = json.loads(ref_path.read_text(encoding="utf-8"))
    except Exception:
        result["data_origin"] = "unavailable"
        return result

    runs = raw.get("runs") or []
    resume = raw.get("resume") or {}
    result["nb_runs_reference"] = len(runs)
    result["delai_premiere_action_moy_min"] = resume.get("delai_premiere_action_moy_min")
    result["alertes_total"] = int(resume.get("n_alertes") or 0)

    wait_count = int(resume.get("nb_wait") or resume.get("action_WAIT") or 0)
    if runs:
        result["temps_attente_moyen_min"] = round((wait_count * 0.5) / len(runs), 2)

    # Exact requested formula: events whose progression is at least 95%.
    exact_total = 0
    exact_on_time = 0
    for item in (raw.get("evenements_textes") or {}).values():
        evt = item.get("evt") or {}
        ctx = evt.get("contexte") or {}
        progress = ctx.get("progression_pct")
        margin = ctx.get("marge_livraison_min")
        if isinstance(progress, (int, float)) and progress >= 95 and isinstance(margin, (int, float)):
            exact_total += 1
            exact_on_time += 1 if margin >= 0 else 0
    if exact_total:
        result["pct_livraisons_a_heure_exact"] = round(exact_on_time * 100.0 / exact_total, 1)

    final_margins = []
    for run in runs:
        margins = [
            (dec.get("features") or {}).get("marge_livraison_min")
            for dec in (run.get("decisions") or [])
        ]
        margins = [float(m) for m in margins if isinstance(m, (int, float))]
        if margins:
            final_margins.append(margins[-1])
    if final_margins:
        on_time = sum(1 for margin in final_margins if margin >= 0)
        result["pct_livraisons_a_heure_proxy"] = round(on_time * 100.0 / len(final_margins), 1)
        result["retard_moyen_min"] = round(sum(max(0.0, -margin) for margin in final_margins) / len(final_margins), 1)

    # Alert-memory rollup. Alert IDs can repeat between independent runs, so count
    # each run's memory independently rather than merging by alert_id globally.
    treated = unanswered = active = 0
    for run in runs:
        for mem in (run.get("memoire_finale") or {}).values():
            if not mem.get("cloturee"):
                active += 1
            elif (mem.get("nb_emails") or 0) + (mem.get("nb_appels") or 0) > 0:
                treated += 1
            if mem.get("reponse") is None:
                unanswered += 1
    result["alertes_traitees"] = treated
    result["alertes_non_repondues"] = unanswered
    result["alertes_actives"] = active
    return result
