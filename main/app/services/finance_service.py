"""TruckMind v6 — Finance & Profitability Service (MAD).

Reuses cost family structure from `rapport_voyage._bilan` and `config_metier.PARAMS_IMPACT`.
Explicitly separates `real` (SQLite fleet_costs/trips), `estimated` (expenses/revenues/missions),
and `simulated` entries.
"""
import json
from collections import Counter
from pathlib import Path
from flask import current_app
from app.db import query_all, query_one
from app.services.business_config import COST_FAMILY_LABELS, PARAMS_IMPACT


def get_finance_summary(company_id: str) -> dict:
    fc = query_one(
        """SELECT
               COUNT(*) AS nb_enregistrements,
               ROUND(COALESCE(SUM(cout_entretien_mad), 0), 2) AS cout_entretien_mad,
               ROUND(COALESCE(SUM(cout_carburant_total_mad), 0), 2) AS cout_carburant_mad,
               ROUND(COALESCE(SUM(rentabilite_nette_mad), 0), 2) AS rentabilite_nette_mad,
               ROUND(COALESCE(AVG(rentabilite_nette_mad), 0), 2) AS rentabilite_moy_mad,
               ROUND(COALESCE(SUM(temps_arret_entretien_h), 0), 1) AS temps_arret_h,
               ROUND(COALESCE(SUM(valeur_actuelle_mad), 0), 2) AS valeur_flotte_actuelle_mad
           FROM fleet_costs
           WHERE company_id = ?""",
        (company_id,),
    ) or {}

    tr = query_one(
        """SELECT
               ROUND(COALESCE(SUM(revenu_estime_mad), 0), 2) AS revenus_trajets_mad,
               ROUND(COALESCE(SUM(cout_carburant_mad), 0), 2) AS carburant_trajets_mad
           FROM trips
           WHERE company_id = ?""",
        (company_id,),
    ) or {}

    exp_extra = query_all(
        """SELECT nature, ROUND(COALESCE(SUM(montant_mad), 0), 2) AS total
           FROM expenses WHERE company_id = ? GROUP BY nature""",
        (company_id,),
    )
    rev_extra = query_all(
        """SELECT nature, ROUND(COALESCE(SUM(montant_mad), 0), 2) AS total
           FROM revenues WHERE company_id = ? GROUP BY nature""",
        (company_id,),
    )

    exp_by_nature = {r["nature"]: r["total"] for r in exp_extra}
    rev_by_nature = {r["nature"]: r["total"] for r in rev_extra}

    cout_total_flotte = round(
        (fc.get("cout_entretien_mad") or 0) + (fc.get("cout_carburant_mad") or 0) + sum(exp_by_nature.values()),
        2,
    )
    revenus_totaux = round((tr.get("revenu_estime_mad") or 0) if "revenu_estime_mad" in tr else (tr.get("revenus_trajets_mad") or 0) + sum(rev_by_nature.values()), 2)
    revenus_totaux = round((tr.get("revenus_trajets_mad") or 0) + sum(rev_by_nature.values()), 2)

    # Nominal vs actual breakdown from reference experiment runs (clearly flagged as reference/estimated)
    nominal_vs_reel = []
    ref_path: Path = current_app.config["RESULTATS_JSON_PATH"]
    cout_incidents_moy_run = None
    total_incidents_runs = None
    if ref_path.exists():
        try:
            raw = json.loads(ref_path.read_text(encoding="utf-8"))
            fam_totals = Counter()
            runs = raw.get("runs") or []
            # In the frozen v5.1.1 result file, financial impacts are attached
            # to `evenements_textes[*].evt.impact`, not to the decision objects.
            for item in (raw.get("evenements_textes") or {}).values():
                evt = item.get("evt") or {}
                imp = evt.get("impact")
                if isinstance(imp, dict) and isinstance(imp.get("cout_estime_mad"), (int, float)):
                    fam = evt.get("famille") or item.get("famille") or "autres"
                    fam = {"temperature_moteur": "moteur", "livraison": "retard_livraison"}.get(fam, fam)
                    fam_totals[fam] += float(imp["cout_estime_mad"])
            # Backward-compatible fallback for older result exports.
            if not fam_totals:
                for run in runs:
                    for dec in run.get("decisions") or []:
                        imp = dec.get("impact")
                        if isinstance(imp, dict) and isinstance(imp.get("cout_estime_mad"), (int, float)):
                            fam = dec.get("famille") or "autres"
                            fam_totals[fam] += float(imp["cout_estime_mad"])
            if fam_totals:
                total_incidents_runs = round(sum(fam_totals.values()), 2)
                cout_incidents_moy_run = round(total_incidents_runs / max(len(runs), 1), 2)
                for fam, val in fam_totals.most_common():
                    nominal_vs_reel.append({
                        "poste": COST_FAMILY_LABELS.get(fam, fam),
                        "famille": fam,
                        "nominal_mad": 0.0,
                        "reel_mad": round(val, 2),
                        "ecart_mad": round(val, 2),
                        "data_origin": "estimated",
                    })
        except Exception:
            pass

    # Fuel comparison (DB fleet_costs)
    nominal_carburant = round(fc.get("cout_carburant_mad") or 0, 2)
    if nominal_carburant:
        nominal_vs_reel.insert(0, {
            "poste": "Carburant flotte (DB)",
            "famille": "carburant",
            "nominal_mad": nominal_carburant,
            "reel_mad": nominal_carburant,
            "ecart_mad": 0.0,
            "data_origin": "real",
        })

    fam_amounts = {
        row.get("famille"): float(row.get("reel_mad") or 0.0)
        for row in nominal_vs_reel
        if row.get("data_origin") == "estimated"
    }
    reference_indicateurs = {
        "amendes_mad": round(fam_amounts.get("surcharge", 0.0), 2),
        "penalites_mad": round(fam_amounts.get("retard_livraison", 0.0), 2),
        "reparations_mad": round(sum(fam_amounts.get(f, 0.0) for f in ("moteur", "freins", "pneus", "batterie")), 2),
        "data_origin": "estimated" if fam_amounts else "unavailable",
    }

    return {
        "company_id": company_id,
        "currency": "MAD",
        "fleet": {
            "cout_entretien_mad": fc.get("cout_entretien_mad", 0),
            "cout_carburant_mad": fc.get("cout_carburant_mad", 0),
            "cout_total_mad": cout_total_flotte,
            "revenus_estimes_mad": revenus_totaux,
            "rentabilite_nette_mad": fc.get("rentabilite_nette_mad", 0),
            "rentabilite_moy_mad": fc.get("rentabilite_moy_mad", 0),
            "temps_arret_h": fc.get("temps_arret_h", 0),
            "valeur_flotte_actuelle_mad": fc.get("valeur_flotte_actuelle_mad", 0),
        },
        "extra_expenses_by_nature": exp_by_nature,
        "extra_revenues_by_nature": rev_by_nature,
        "reference_incidents": {
            "total_mad": total_incidents_runs,
            "moyen_par_run_mad": cout_incidents_moy_run,
            "data_origin": "estimated" if total_incidents_runs is not None else "unavailable",
        },
        "reference_indicateurs": reference_indicateurs,
        "nominal_vs_reel": nominal_vs_reel,
        "parametres": {
            "prix_gazole_mad_l": PARAMS_IMPACT["prix_gazole_mad_l"],
            "conso_l_par_km": PARAMS_IMPACT["conso_l_par_km"],
            "vitesse_nominale_kmh": PARAMS_IMPACT["vitesse_nominale_kmh"],
        },
        "data_origin": "mixed (real DB + estimated reference)",
    }


def get_profitability_by_vehicle(company_id: str, limit: int = 15) -> list:
    return query_all(
        """SELECT v.vehicule_id, v.immatriculation, v.statut_operationnel,
                  ROUND(SUM(fc.cout_entretien_mad), 2) AS cout_entretien_mad,
                  ROUND(SUM(fc.cout_carburant_total_mad), 2) AS cout_carburant_mad,
                  ROUND(SUM(fc.rentabilite_nette_mad), 2) AS rentabilite_nette_mad,
                  ROUND(SUM(fc.temps_arret_entretien_h), 1) AS temps_arret_h
           FROM fleet_costs fc
           JOIN vehicles v ON fc.vehicule_id = v.vehicule_id
           WHERE fc.company_id = ?
           GROUP BY v.vehicule_id
           ORDER BY rentabilite_nette_mad DESC
           LIMIT ?""",
        (company_id, min(limit, 100)),
    )
