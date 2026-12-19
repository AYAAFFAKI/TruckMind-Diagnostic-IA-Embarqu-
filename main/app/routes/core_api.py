"""TruckMind v6 — Core APIs: companies, dashboard, finance, logistics, quality, reports."""
from flask import Blueprint, request, send_file
from app.db import execute_write, query_all, query_one
from app.errors import AppError, ok
from app.schemas.validators import get_company_id, require_str
from app.services.business_config import MOROCCO_CITIES
from app.services.finance_service import get_finance_summary, get_profitability_by_vehicle
from app.services.quality_service import get_quality_overview, list_quality_evaluations
from app.services.logistics_service import get_logistics_reference_metrics
from app.services.report_service import generate_html_trip_report, generate_summary_pdf, list_reports, resolve_report_file

bp = Blueprint("core_api", __name__, url_prefix="/api")


@bp.route("/companies")
def api_companies():
    rows = query_all(
        """SELECT c.id, c.name, c.code, c.ville_siege, c.is_demo, c.description,
                  (SELECT COUNT(*) FROM vehicles v WHERE v.company_id = c.id) AS nb_vehicules,
                  (SELECT COUNT(*) FROM drivers d WHERE d.company_id = c.id) AS nb_chauffeurs,
                  (SELECT COUNT(*) FROM employees e WHERE e.company_id = c.id) AS nb_employes,
                  (SELECT COUNT(*) FROM missions m WHERE m.company_id = c.id) AS nb_missions
           FROM companies c
           ORDER BY c.id"""
    )
    return ok(rows, meta={"segmentation": "demo_deterministic_by_vehicule_id"})


@bp.route("/dashboard/overview")
def api_dashboard_overview():
    cid = get_company_id()
    veh = query_one(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN statut_operationnel='disponible' THEN 1 ELSE 0 END) AS disponibles,
                  SUM(CASE WHEN statut_operationnel='en_mission' THEN 1 ELSE 0 END) AS en_mission,
                  SUM(CASE WHEN statut_operationnel='en_maintenance' THEN 1 ELSE 0 END) AS en_maintenance,
                  SUM(CASE WHEN statut_operationnel='immobilise' THEN 1 ELSE 0 END) AS immobilises
           FROM vehicles WHERE company_id = ?""",
        (cid,),
    ) or {}
    drv = query_one("SELECT COUNT(*) AS total FROM drivers WHERE company_id = ?", (cid,)) or {}
    mis = query_one(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN statut IN ('en_cours','planifiee','en_attente') THEN 1 ELSE 0 END) AS actives,
                  SUM(CASE WHEN statut='terminee' THEN 1 ELSE 0 END) AS terminees,
                  SUM(CASE WHEN statut='en_retard' THEN 1 ELSE 0 END) AS en_retard
           FROM missions WHERE company_id = ?""",
        (cid,),
    ) or {}
    maint = query_one(
        """SELECT COUNT(*) AS total,
                  ROUND(AVG(score_predictif), 3) AS score_moyen,
                  SUM(CASE WHEN score_predictif > 0.8 THEN 1 ELSE 0 END) AS critiques,
                  SUM(CASE WHEN type_maintenance='preventive' THEN 1 ELSE 0 END) AS preventives,
                  SUM(CASE WHEN type_maintenance='corrective' THEN 1 ELSE 0 END) AS correctives
           FROM maintenance WHERE company_id = ?""",
        (cid,),
    ) or {}
    notifs = query_one(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN is_read=0 THEN 1 ELSE 0 END) AS non_lues,
                  SUM(CASE WHEN niveau='CRITIQUE' AND is_resolved=0 THEN 1 ELSE 0 END) AS critiques_actives
           FROM notifications WHERE company_id = ?""",
        (cid,),
    ) or {}
    fin = get_finance_summary(cid)["fleet"]
    qual = get_quality_overview()
    total_v = veh.get("total") or 0
    dispo_v = veh.get("disponibles") or 0
    return ok({
        "company_id": cid,
        "kpis": {
            "vehicules_total": total_v,
            "vehicules_disponibles": dispo_v,
            "vehicules_en_mission": veh.get("en_mission") or 0,
            "vehicules_en_maintenance": veh.get("en_maintenance") or 0,
            "taux_disponibilite_pct": round((dispo_v / total_v) * 100, 1) if total_v else 0.0,
            "chauffeurs_total": drv.get("total") or 0,
            "missions_actives": mis.get("actives") or 0,
            "missions_terminees": mis.get("terminees") or 0,
            "missions_en_retard": mis.get("en_retard") or 0,
            "alertes_critiques": notifs.get("critiques_actives") or 0,
            "notifications_non_lues": notifs.get("non_lues") or 0,
            "revenus_estimes_mad": fin.get("revenus_estimes_mad") or 0,
            "depenses_totales_mad": fin.get("cout_total_mad") or 0,
            "rentabilite_nette_mad": fin.get("rentabilite_nette_mad") or 0,
            "score_predictif_moyen": maint.get("score_moyen") or 0,
            "qualite_globale": (qual.get("dimensions") or {}).get("globale"),
        },
        "charts": {
            "vehicules_par_statut": veh,
            "maintenance_par_type": {
                "preventive": maint.get("preventives") or 0,
                "corrective": maint.get("correctives") or 0,
            },
            "finance_repartition": {
                "entretien_mad": fin.get("cout_entretien_mad") or 0,
                "carburant_mad": fin.get("cout_carburant_mad") or 0,
                "revenus_mad": fin.get("revenus_estimes_mad") or 0,
            },
            "qualite_dimensions": qual.get("dimensions") or {},
        },
    }, meta={"company_id": cid, "data_origin": "real_db_and_reference"})


@bp.route("/finance/summary")
def api_finance_summary():
    cid = get_company_id()
    return ok(get_finance_summary(cid), meta={"company_id": cid})


@bp.route("/finance/profitability")
def api_finance_profitability():
    cid = get_company_id()
    limit = min(int(request.args.get("limit", 15)), 100)
    return ok(get_profitability_by_vehicle(cid, limit), meta={"company_id": cid, "currency": "MAD"})


@bp.route("/logistics/overview")
def api_logistics_overview():
    cid = get_company_id()
    missions = query_one(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN statut='en_cours' THEN 1 ELSE 0 END) AS en_cours,
                  SUM(CASE WHEN statut='planifiee' THEN 1 ELSE 0 END) AS planifiees,
                  SUM(CASE WHEN statut='terminee' THEN 1 ELSE 0 END) AS terminees,
                  SUM(CASE WHEN statut='en_retard' THEN 1 ELSE 0 END) AS en_retard,
                  ROUND(COALESCE(SUM(distance_estimee_km), 0), 1) AS distance_totale_km
           FROM missions WHERE company_id = ?""",
        (cid,),
    ) or {}
    trips = query_one(
        """SELECT COUNT(*) AS nb_trajets,
                  ROUND(AVG(distance_estimee_km), 1) AS distance_moy_km,
                  ROUND(AVG(delais_livraison_h), 2) AS delai_moy_h
           FROM trips WHERE company_id = ?""",
        (cid,),
    ) or {}
    dispo_veh = query_all(
        """SELECT vehicule_id, immatriculation, capacite_charge_t
           FROM vehicles WHERE company_id = ? AND statut_operationnel = 'disponible'
           ORDER BY vehicule_id LIMIT 10""",
        (cid,),
    )
    dispo_drv = query_all(
        """SELECT chauffeur_id, nom, experience_annees
           FROM drivers WHERE company_id = ? AND statut_disponibilite = 'disponible'
           ORDER BY experience_annees DESC LIMIT 10""",
        (cid,),
    )
    return ok({
        "missions": missions,
        "trips_historique": trips,
        "cities": MOROCCO_CITIES,
        "vehicules_disponibles_sample": dispo_veh,
        "chauffeurs_recommandes": dispo_drv,
        "reference_logistique": get_logistics_reference_metrics(cid),
        "note_optimisation": "Recommandation basée sur la disponibilité réelle et l'expérience (tri SQL simple, pas d'algorithme d'optimisation combinatoire).",
    }, meta={"company_id": cid})


@bp.route("/quality/overview")
def api_quality_overview():
    return ok(get_quality_overview())


@bp.route("/quality/evaluations")
def api_quality_evaluations():
    limit = min(int(request.args.get("limit", 50)), 200)
    return ok(list_quality_evaluations(limit))


@bp.route("/report")
def api_legacy_html_report():
    """Backward-compatible v5 HTML report endpoint."""
    cid = get_company_id()
    rows = query_all(
        """SELECT created_at, niveau, titre, message
           FROM notifications WHERE company_id = ?
           ORDER BY id DESC LIMIT 100""",
        (cid,),
    )
    return generate_html_trip_report(rows, cid)


@bp.route("/reports")
def api_reports_list():
    cid = get_company_id()
    rtype = request.args.get("type", "").strip()
    search = request.args.get("q", "").strip()
    return ok(list_reports(cid, rtype, search), meta={"company_id": cid})


@bp.route("/reports/generate", methods=["POST"])
def api_reports_generate():
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    rtype = require_str({"type": data.get("type", "flotte")}, "type", 40)
    info = generate_summary_pdf(cid, rtype)
    execute_write(
        """INSERT INTO reports_history (company_id, report_type, filename, nature, size_bytes)
           VALUES (?, ?, ?, 'generated', ?)""",
        (cid, info["report_type"], info["filename"], info["size_bytes"]),
    )
    execute_write(
        """INSERT INTO audit_logs (company_id, entity_type, entity_id, action, actor_role)
           VALUES (?, 'report', ?, 'GENERATE', 'system')""",
        (cid, info["filename"]),
    )
    return ok(info, status_code=201)


@bp.route("/reports/download/<path:filename>")
def api_reports_download(filename: str):
    target = resolve_report_file(filename)
    return send_file(str(target), as_attachment=False, mimetype="application/pdf")


@bp.route("/settings", methods=["GET"])
def api_settings_get():
    from app.services.business_config import PARAMS_IMPACT
    return ok({
        "params": dict(PARAMS_IMPACT),
        "company_id": get_company_id(),
    })


@bp.route("/settings", methods=["POST"])
def api_settings_update():
    from app.services.business_config import PARAMS_IMPACT
    data = request.get_json(silent=True) or {}
    editable = (
        "prix_gazole_mad_l",
        "conso_l_par_km",
        "vitesse_nominale_kmh",
        "limite_legale_t",
        "penalite_retard_mad_h",
        "remorquage_mad",
        "amende_surcharge_par_tonne_mad",
    )
    updated = {}
    for k in editable:
        if k in data and data[k] not in (None, ""):
            try:
                v = float(data[k])
                if v > 0:
                    PARAMS_IMPACT[k] = v
                    updated[k] = v
            except (TypeError, ValueError):
                raise AppError(f"Valeur invalide pour '{k}'.", 400, "VALIDATION_ERROR")
    return ok({"updated": updated, "params": dict(PARAMS_IMPACT)})
