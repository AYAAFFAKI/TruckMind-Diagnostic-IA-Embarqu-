"""TruckMind v6 — Operational Quality Service (5D scores from real evaluations)."""
import json
from pathlib import Path
from flask import current_app
from app.db import query_all, query_one


def get_quality_overview() -> dict:
    """Return real 5D quality metrics from SQLite `quality_evaluations` and `resultats.json`."""
    row = query_one(
        """SELECT
               COUNT(*) AS total_evaluations,
               ROUND(AVG(urgence), 3) AS urgence_moy,
               ROUND(AVG(clarte), 3) AS clarte_moy,
               ROUND(AVG(pertinence), 3) AS pertinence_moy,
               ROUND(AVG(fiabilite), 3) AS fiabilite_moy,
               ROUND(AVG(globale), 3) AS globale_moy,
               SUM(CASE WHEN source_texte IS NOT NULL AND source_texte != 'llm' THEN 1 ELSE 0 END) AS nb_replis_gabarit,
               SUM(CASE WHEN defauts_json IS NOT NULL AND defauts_json != '[]' THEN 1 ELSE 0 END) AS nb_textes_defauts
           FROM quality_evaluations"""
    )

    ref_summary = {}
    ref_path: Path = current_app.config["RESULTATS_JSON_PATH"]
    if ref_path.exists():
        try:
            raw = json.loads(ref_path.read_text(encoding="utf-8"))
            ref_summary = {
                "experiment_id": raw.get("experiment_id"),
                "cree_le": raw.get("cree_le"),
                "resume": raw.get("resume") or {},
                "n_scenarios": len(raw.get("scenarios") or []),
                "n_runs": len(raw.get("runs") or []),
                "n_erreurs": len(raw.get("erreurs") or []),
            }
        except Exception:
            ref_summary = {}

    if not row or not row.get("total_evaluations"):
        return {
            "available": bool(ref_summary),
            "dimensions": ref_summary.get("resume") or {},
            "reference": ref_summary,
            "data_origin": "unavailable" if not ref_summary else "real",
        }

    return {
        "available": True,
        "total_evaluations": row["total_evaluations"],
        "dimensions": {
            "urgence": row["urgence_moy"],
            "clarte": row["clarte_moy"],
            "pertinence": row["pertinence_moy"],
            "fiabilite": row["fiabilite_moy"],
            "globale": row["globale_moy"],
        },
        "nb_replis_gabarit": row["nb_replis_gabarit"] or 0,
        "nb_textes_defauts": row["nb_textes_defauts"] or 0,
        "reference": ref_summary,
        "data_origin": "real",
    }


def list_quality_evaluations(limit: int = 50) -> list:
    return query_all(
        """SELECT id, run_id, alerte_id, canal, urgence, clarte, pertinence,
                  fiabilite, globale, source_texte, defauts_json, evaluated_at
           FROM quality_evaluations
           ORDER BY id DESC
           LIMIT ?""",
        (min(limit, 200),),
    )
