"""TruckMind v6 — Fleet, Drivers & Employees API (strictly multi-company)."""
from flask import Blueprint, request
from app.db import execute_write, query_all, query_one
from app.errors import AppError, ok
from app.schemas.validators import (
    VEHICLE_STATUSES,
    get_company_id,
    get_pagination,
    optional_float,
    require_str,
    validate_enum,
)

bp = Blueprint("fleet_api", __name__, url_prefix="/api")

_SORT_MAP = {
    "vehicule_id": "v.vehicule_id",
    "score_max": "score_max",
    "kilometrage_km": "v.kilometrage_km",
    "annee_fabrication": "v.annee_fabrication",
}


@bp.route("/vehicles", methods=["GET"])
def list_vehicles():
    cid = get_company_id()
    page, per_page, offset = get_pagination(default_per_page=24, max_per_page=100)
    search = request.args.get("q", "").strip()
    statut = request.args.get("statut", "").strip()
    sort_col = _SORT_MAP.get(request.args.get("sort", "vehicule_id"), "v.vehicule_id")
    order = "DESC" if request.args.get("order", "asc").lower() == "desc" else "ASC"

    where = "v.company_id = ?"
    params = [cid]
    if search:
        where += " AND (v.vehicule_id LIKE ? OR COALESCE(v.immatriculation,'') LIKE ? OR v.modele LIKE ?)"
        like = f"%{search}%"
        params.extend([like, like, like])
    if statut:
        where += " AND v.statut_operationnel = ?"
        params.append(validate_enum(statut, VEHICLE_STATUSES, "statut"))

    total = query_one(f"SELECT COUNT(*) AS n FROM vehicles v WHERE {where}", params)["n"]
    rows = query_all(
        f"""SELECT v.vehicule_id, v.company_id, v.immatriculation, v.marque, v.modele,
                   v.annee_fabrication, v.kilometrage_km, v.capacite_charge_t,
                   v.statut_operationnel, v.chauffeur_id, v.data_origin,
                   COALESCE((SELECT MAX(m.score_predictif) FROM maintenance m WHERE m.vehicule_id = v.vehicule_id), 0) AS score_max,
                   (SELECT COUNT(*) FROM maintenance m WHERE m.vehicule_id = v.vehicule_id) AS nb_maintenances,
                   (SELECT COUNT(*) FROM maintenance m WHERE m.vehicule_id = v.vehicule_id AND m.anomalie_detectee = 1) AS nb_anomalies
            FROM vehicles v
            WHERE {where}
            ORDER BY {sort_col} {order}
            LIMIT ? OFFSET ?""",
        params + [per_page, offset],
    )
    return ok(rows, meta={"company_id": cid, "page": page, "per_page": per_page, "total": total})


@bp.route("/vehicles", methods=["POST"])
def create_vehicle():
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    vid = require_str(data, "vehicule_id", 24).upper()
    if query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id = ?", (vid,)):
        raise AppError(f"Le véhicule '{vid}' existe déjà.", 409, "DUPLICATE_VEHICLE")
    immat = str(data.get("immatriculation") or "").strip() or None
    marque = str(data.get("marque") or "Volvo").strip()[:40]
    modele = str(data.get("modele") or "FH/FM").strip()[:40]
    annee = int(optional_float(data, "annee_fabrication", 1990, 2030) or 2024)
    km = optional_float(data, "kilometrage_km", 0, 5_000_000) or 0.0
    cap = optional_float(data, "capacite_charge_t", 1, 80) or 36.0
    statut = validate_enum(data.get("statut_operationnel", "disponible"), VEHICLE_STATUSES, "statut_operationnel")

    execute_write(
        """INSERT INTO vehicles (vehicule_id, company_id, immatriculation, marque, modele,
               annee_fabrication, kilometrage_km, capacite_charge_t, statut_operationnel, data_origin)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'real')""",
        (vid, cid, immat, marque, modele, annee, km, cap, statut),
    )
    execute_write(
        """INSERT INTO audit_logs (company_id, entity_type, entity_id, action, actor_role)
           VALUES (?, 'vehicle', ?, 'CREATE', 'user')""",
        (cid, vid),
    )
    return ok(query_one("SELECT * FROM vehicles WHERE vehicule_id = ?", (vid,)), status_code=201)


@bp.route("/vehicles/<vehicule_id>", methods=["GET"])
@bp.route("/vehicle/<vehicule_id>", methods=["GET"])
def get_vehicle_detail(vehicule_id: str):
    cid = get_company_id()
    vid = vehicule_id.upper()
    v = query_one("SELECT * FROM vehicles WHERE vehicule_id = ? AND company_id = ?", (vid, cid))
    if not v:
        raise AppError(f"Véhicule '{vid}' introuvable pour l'entreprise '{cid}'.", 404, "VEHICLE_NOT_FOUND")
    maint = query_all(
        """SELECT id, date, dtc, action, type_maintenance, priorite, etat_freins,
                  qualite_huile, score_predictif, niveau_risque, anomalie_detectee,
                  temperature_moteur, pression_pneus, consommation_carburant,
                  etat_batterie, niveaux_vibration
           FROM maintenance WHERE vehicule_id = ? AND company_id = ?
           ORDER BY date DESC LIMIT 20""",
        (vid, cid),
    )
    costs = query_one(
        """SELECT ROUND(SUM(cout_entretien_mad),2) AS entretien_mad,
                  ROUND(SUM(cout_carburant_total_mad),2) AS carburant_mad,
                  ROUND(SUM(rentabilite_nette_mad),2) AS rentabilite_mad
           FROM fleet_costs WHERE vehicule_id = ? AND company_id = ?""",
        (vid, cid),
    )
    trips = query_all(
        """SELECT t.id, t.trajet_id_externe, t.date, t.distance_estimee_km,
                  t.cout_carburant_mad, t.revenu_estime_mad, r.route_nom
           FROM trips t LEFT JOIN routes r ON t.route_id = r.route_id
           WHERE t.vehicule_id = ? AND t.company_id = ?
           ORDER BY t.date DESC LIMIT 10""",
        (vid, cid),
    )
    alerts = query_all(
        """SELECT ma.id, m.date, t.parametre, t.lampe, t.niveau_alerte, ma.valeur_mesuree, ma.depassement
           FROM maintenance_alerts ma
           JOIN maintenance m ON ma.maintenance_id = m.id
           JOIN thresholds t ON ma.threshold_id = t.id
           WHERE m.vehicule_id = ? AND m.company_id = ?
           ORDER BY m.date DESC LIMIT 20""",
        (vid, cid),
    )
    return ok({
        "vehicle": v,
        "maintenance": maint,
        "costs": costs,
        "trips": trips,
        "alerts": alerts,
    }, meta={"company_id": cid})


@bp.route("/vehicles/<vehicule_id>", methods=["PUT", "PATCH"])
def update_vehicle(vehicule_id: str):
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    vid = vehicule_id.upper()
    existing = query_one("SELECT * FROM vehicles WHERE vehicule_id = ? AND company_id = ?", (vid, cid))
    if not existing:
        raise AppError(f"Véhicule '{vid}' introuvable.", 404, "VEHICLE_NOT_FOUND")

    new_statut = existing["statut_operationnel"]
    if "statut_operationnel" in data:
        new_statut = validate_enum(data["statut_operationnel"], VEHICLE_STATUSES, "statut_operationnel")
    immat = data.get("immatriculation", existing["immatriculation"])
    km = optional_float(data, "kilometrage_km", 0, 5_000_000)
    if km is None:
        km = existing["kilometrage_km"]
    chauffeur_id = data.get("chauffeur_id", existing["chauffeur_id"])

    execute_write(
        """UPDATE vehicles SET immatriculation=?, kilometrage_km=?, statut_operationnel=?, chauffeur_id=?
           WHERE vehicule_id=? AND company_id=?""",
        (immat, km, new_statut, chauffeur_id, vid, cid),
    )
    if new_statut != existing["statut_operationnel"]:
        execute_write(
            """INSERT INTO vehicle_status_history (vehicule_id, company_id, ancien_statut, nouveau_statut, raison)
               VALUES (?, ?, ?, ?, ?)""",
            (vid, cid, existing["statut_operationnel"], new_statut, data.get("raison", "Mise à jour manuelle")),
        )
    return ok(query_one("SELECT * FROM vehicles WHERE vehicule_id = ?", (vid,)))


@bp.route("/vehicles/<vehicule_id>", methods=["DELETE"])
def delete_vehicle(vehicule_id: str):
    cid = get_company_id()
    vid = vehicule_id.upper()
    existing = query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id = ? AND company_id = ?", (vid, cid))
    if not existing:
        raise AppError(f"Véhicule '{vid}' introuvable.", 404, "VEHICLE_NOT_FOUND")
    active_mission = query_one(
        "SELECT id FROM missions WHERE vehicule_id = ? AND company_id = ? AND statut = 'en_cours'",
        (vid, cid),
    )
    if active_mission:
        raise AppError("Impossible de supprimer un véhicule en mission active.", 409, "VEHICLE_IN_MISSION")
    execute_write("DELETE FROM vehicles WHERE vehicule_id = ? AND company_id = ?", (vid, cid))
    return ok({"deleted": vid})


@bp.route("/fleet/stats")
def legacy_fleet_stats():
    cid = get_company_id()
    stats = query_one(
        """SELECT COUNT(*) AS total,
                  ROUND(AVG(score_predictif), 4) AS avg_score,
                  ROUND(MIN(score_predictif), 4) AS min_score,
                  ROUND(MAX(score_predictif), 4) AS max_score,
                  SUM(CASE WHEN score_predictif > 0.8 THEN 1 ELSE 0 END) AS nb_critique,
                  SUM(CASE WHEN score_predictif > 0.5 AND score_predictif <= 0.8 THEN 1 ELSE 0 END) AS nb_eleve,
                  SUM(CASE WHEN score_predictif > 0.2 AND score_predictif <= 0.5 THEN 1 ELSE 0 END) AS nb_modere,
                  SUM(CASE WHEN score_predictif <= 0.2 THEN 1 ELSE 0 END) AS nb_faible,
                  SUM(CASE WHEN anomalie_detectee = 1 THEN 1 ELSE 0 END) AS nb_anomalies,
                  SUM(CASE WHEN entretien_necessaire = 1 THEN 1 ELSE 0 END) AS nb_entretien
           FROM maintenance WHERE company_id = ?""",
        (cid,),
    )
    return ok({"global": stats}, meta={"company_id": cid})


@bp.route("/fleet/top-risk")
def legacy_fleet_top_risk():
    cid = get_company_id()
    limit = min(int(request.args.get("limit", 10)), 50)
    rows = query_all(
        """SELECT vehicule_id, MAX(score_predictif) AS score_max, COUNT(*) AS nb_interventions,
                  MAX(date) AS derniere_intervention, AVG(qualite_huile) AS avg_huile,
                  SUM(CASE WHEN anomalie_detectee = 1 THEN 1 ELSE 0 END) AS nb_anomalies
           FROM maintenance WHERE company_id = ?
           GROUP BY vehicule_id ORDER BY score_max DESC LIMIT ?""",
        (cid, limit),
    )
    for r in rows:
        s = r["score_max"] or 0
        r["niveau_risque"] = "CRITIQUE" if s > 0.8 else ("ELEVE" if s > 0.5 else ("MODERE" if s > 0.2 else "FAIBLE"))
    return ok({"vehicles": rows}, meta={"company_id": cid})


@bp.route("/fleet/alerts")
def legacy_fleet_alerts():
    cid = get_company_id()
    rows = query_all(
        """SELECT ma.id, m.vehicule_id, m.date, t.parametre, t.lampe, t.niveau_alerte,
                  ma.valeur_mesuree, ma.depassement
           FROM maintenance_alerts ma
           JOIN maintenance m ON ma.maintenance_id = m.id
           JOIN thresholds t ON ma.threshold_id = t.id
           WHERE m.company_id = ?
           ORDER BY m.date DESC LIMIT 50""",
        (cid,),
    )
    return ok({"alerts": rows}, meta={"company_id": cid})


@bp.route("/drivers")
def list_drivers():
    cid = get_company_id()
    search = request.args.get("q", "").strip()
    sql = """SELECT d.*, (SELECT COUNT(*) FROM trips t WHERE t.chauffeur_id = d.chauffeur_id) AS nb_trajets,
                    (SELECT COUNT(*) FROM missions m WHERE m.chauffeur_id = d.chauffeur_id AND m.statut='en_cours') AS missions_actives
             FROM drivers d WHERE d.company_id = ?"""
    params = [cid]
    if search:
        sql += " AND (d.nom LIKE ? OR d.chauffeur_id LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    sql += " ORDER BY d.chauffeur_id"
    return ok(query_all(sql, params), meta={"company_id": cid})


@bp.route("/employees")
def list_employees():
    cid = get_company_id()
    search = request.args.get("q", "").strip()
    sql = "SELECT * FROM employees WHERE company_id = ?"
    params = [cid]
    if search:
        sql += " AND (nom LIKE ? OR poste LIKE ? OR departement LIKE ?)"
        like = f"%{search}%"
        params.extend([like, like, like])
    sql += " ORDER BY employe_id"
    return ok(query_all(sql, params), meta={"company_id": cid})
