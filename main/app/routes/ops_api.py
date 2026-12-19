"""TruckMind v6 — Operations API: missions, routes, maintenance, DTC, notifications, simulator."""
from datetime import datetime, timezone
from flask import Blueprint, request
from app.db import execute_write, query_all, query_one
from app.errors import AppError, ok
from app.schemas.validators import (
    ALLOWED_MISSION_TRANSITIONS,
    MISSION_STATUSES,
    NOTIFICATION_LEVELS,
    get_company_id,
    optional_float,
    require_str,
    validate_enum,
)
from app.services.impact_service import estimate_trip
from app.services.mission_live_service import record_live_event, sync_live_snapshot
from app.services.simulator_service import (
    SIMULATION_SCENARIOS,
    get_fleet_snapshots,
    get_or_create_truck_sim,
    reset_fleet,
    simulator,
)

bp = Blueprint("ops_api", __name__, url_prefix="/api")


# ─── Missions & Routes ──────────────────────────────────────────────
@bp.route("/routes")
def list_routes():
    return ok(query_all("SELECT * FROM routes ORDER BY distance_km ASC"))


@bp.route("/missions", methods=["GET"])
def list_missions():
    cid = get_company_id()
    statut = request.args.get("statut", "").strip()
    sql = """SELECT m.*, v.immatriculation, d.nom AS chauffeur_nom
             FROM missions m
             LEFT JOIN vehicles v ON m.vehicule_id = v.vehicule_id
             LEFT JOIN drivers d ON m.chauffeur_id = d.chauffeur_id
             WHERE m.company_id = ?"""
    params = [cid]
    if statut:
        sql += " AND m.statut = ?"
        params.append(validate_enum(statut, MISSION_STATUSES, "statut"))
    sql += " ORDER BY m.id DESC"
    return ok(query_all(sql, params), meta={"company_id": cid})


@bp.route("/missions", methods=["POST"])
def create_mission():
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    vid = require_str(data, "vehicule_id", 24).upper()
    v = query_one("SELECT vehicule_id, statut_operationnel FROM vehicles WHERE vehicule_id = ? AND company_id = ?", (vid, cid))
    if not v:
        raise AppError(f"Véhicule '{vid}' introuvable dans '{cid}'.", 404, "VEHICLE_NOT_FOUND")
    if v["statut_operationnel"] in ("en_maintenance", "immobilise", "hors_service"):
        raise AppError(f"Véhicule '{vid}' indisponible (statut={v['statut_operationnel']}).", 409, "VEHICLE_UNAVAILABLE")

    chauffeur_id = data.get("chauffeur_id") or None
    if chauffeur_id:
        d = query_one("SELECT chauffeur_id FROM drivers WHERE chauffeur_id = ? AND company_id = ?", (chauffeur_id, cid))
        if not d:
            raise AppError(f"Chauffeur '{chauffeur_id}' introuvable dans '{cid}'.", 404, "DRIVER_NOT_FOUND")

    origine = require_str({"origine": data.get("origine", "Tanger")}, "origine", 60)
    destination = require_str(data, "destination", 60)
    charge_t = optional_float(data, "charge_t", 0, 50) or 18.0
    type_carg = str(data.get("type_cargaison") or "generale")
    client_strat = 1 if data.get("client_strategique") else 0
    date_depart = str(data.get("date_depart") or datetime.now(timezone.utc).isoformat()[:16])

    m_score = query_one("SELECT MAX(score_predictif) AS s FROM maintenance WHERE vehicule_id = ? AND company_id = ?", (vid, cid))
    est = estimate_trip(
        origine=origine,
        destination=destination,
        charge_t=charge_t,
        type_cargaison=type_carg,
        client_strategique=bool(client_strat),
        vehicle_score=float((m_score or {}).get("s") or 0.0),
    )

    ref = f"MSN-{cid.upper()[:3]}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')[:17]}"
    mid = execute_write(
        """INSERT INTO missions (company_id, reference, vehicule_id, chauffeur_id, origine, destination,
               distance_estimee_km, duree_estimee_h, date_depart, statut, type_cargaison, charge_t,
               client_nom, client_strategique, cout_estime_mad, revenu_estime_mad, notes, is_simulated)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planifiee', ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            cid, ref, vid, chauffeur_id, est["origine"], est["destination"],
            est["distance_km"], est["duree_estimee_h"], date_depart, type_carg, charge_t,
            data.get("client_nom"), client_strat, est["cout_total_estime_mad"], est["revenu_estime_mad"],
            data.get("notes"), 1 if data.get("is_simulated") else 0,
        ),
    )
    execute_write(
        """INSERT INTO trip_events (mission_id, company_id, event_type, description, source)
           VALUES (?, ?, 'CREATED', ?, 'real')""",
        (mid, cid, f"Mission {ref} planifiée ({est['origine']} → {est['destination']})."),
    )
    return ok({"mission": query_one("SELECT * FROM missions WHERE id = ?", (mid,)), "estimation": est}, status_code=201)


@bp.route("/missions/<int:mission_id>/status", methods=["PATCH", "POST"])
def transition_mission_status(mission_id: int):
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    mission = query_one("SELECT * FROM missions WHERE id = ? AND company_id = ?", (mission_id, cid))
    if not mission:
        raise AppError("Mission introuvable.", 404, "MISSION_NOT_FOUND")
    target = validate_enum(data.get("statut"), MISSION_STATUSES, "statut")
    cur_status = mission["statut"]
    if target != cur_status and target not in ALLOWED_MISSION_TRANSITIONS.get(cur_status, set()):
        raise AppError(
            f"Transition interdite : '{cur_status}' → '{target}'.",
            409,
            "INVALID_TRANSITION",
        )
    execute_write(
        "UPDATE missions SET statut=?, updated_at=datetime('now') WHERE id=? AND company_id=?",
        (target, mission_id, cid),
    )
    if target == "en_cours":
        execute_write("UPDATE vehicles SET statut_operationnel='en_mission' WHERE vehicule_id=? AND company_id=?", (mission["vehicule_id"], cid))
        # Sync mission truck onto the live multi-truck map
        tsim = get_or_create_truck_sim(mission["vehicule_id"])
        snap = tsim.start(
            destination=mission["destination"],
            origine=mission["origine"],
            truck_id=mission["vehicule_id"],
            company_id=cid,
            scenario_id="S01",
            load_tonnes=float(mission.get("charge_t") or 18.0),
            mission_id=mission_id,
        )
        sync_live_snapshot(snap)
    elif target in ("terminee", "annulee"):
        execute_write("UPDATE vehicles SET statut_operationnel='disponible' WHERE vehicule_id=? AND company_id=?", (mission["vehicule_id"], cid))
        tsim = get_or_create_truck_sim(mission["vehicule_id"])
        if tsim.mission_id == mission_id and tsim.journey_status == "running":
            sync_live_snapshot(tsim.stop())
    execute_write(
        """INSERT INTO trip_events (mission_id, company_id, event_type, description, source)
           VALUES (?, ?, 'STATUS_CHANGE', ?, 'real')""",
        (mission_id, cid, f"Statut : {cur_status} → {target}"),
    )
    return ok(query_one("SELECT * FROM missions WHERE id = ?", (mission_id,)))


@bp.route("/missions/<int:mission_id>/events")
def mission_events(mission_id: int):
    cid = get_company_id()
    return ok(query_all("SELECT * FROM trip_events WHERE mission_id=? AND company_id=? ORDER BY id DESC", (mission_id, cid)))


# ─── Maintenance, DTC & Thresholds ──────────────────────────────────
@bp.route("/maintenance")
def list_maintenance():
    cid = get_company_id()
    prio = request.args.get("priorite", "").strip()
    sql = """SELECT m.id, m.vehicule_id, m.dtc, m.date, m.action, m.type_maintenance,
                    m.priorite, m.etat_freins, m.qualite_huile, m.score_predictif,
                    m.niveau_risque, m.anomalie_detectee, m.temperature_moteur,
                    m.pression_pneus, m.consommation_carburant, m.etat_batterie,
                    m.niveaux_vibration
             FROM maintenance m WHERE m.company_id = ?"""
    params = [cid]
    if prio:
        sql += " AND m.priorite = ?"
        params.append(prio)
    sql += " ORDER BY m.score_predictif DESC, m.date DESC LIMIT 100"
    return ok(query_all(sql, params), meta={"company_id": cid})


@bp.route("/dtc/<code>")
def get_dtc(code: str):
    row = query_one("SELECT * FROM knowledge WHERE dtc = ?", (code.upper().strip(),))
    if not row:
        raise AppError(f"Code DTC '{code}' introuvable.", 404, "DTC_NOT_FOUND")
    return ok(row, meta={"scope": "universal"})


@bp.route("/knowledge/search")
def search_knowledge():
    q = request.args.get("q", "").strip()
    if not q:
        return ok(query_all("SELECT * FROM knowledge LIMIT 30"), meta={"scope": "universal"})
    like = f"%{q}%"
    rows = query_all(
        """SELECT * FROM knowledge
           WHERE dtc LIKE ? OR symptome LIKE ? OR systeme LIKE ? OR piece LIKE ?
           LIMIT 50""",
        (like, like, like, like),
    )
    return ok(rows, meta={"scope": "universal", "count": len(rows)})


@bp.route("/thresholds")
def list_thresholds():
    return ok(query_all("SELECT * FROM thresholds ORDER BY parametre, niveau_alerte"), meta={"scope": "universal"})


# ─── Notifications ──────────────────────────────────────────────────
def _notification_category_for_family(famille: str) -> str:
    """Map alert families to business categories for meaningful role filtering."""
    fam = str(famille or "").lower()
    if fam in {"moteur", "freins", "pneus", "batterie", "chaine_froid", "carburant", "maintenance"}:
        return "maintenance"
    if fam in {"securite"}:
        return "securite"
    if fam in {"retard_livraison", "surcharge", "rapport", "logistique"}:
        return "logistique"
    return "incident"


@bp.route("/notifications")
def list_notifications():
    from flask import session
    cid = get_company_id()
    role = session.get("role") or request.args.get("role", "").strip() or None
    niveau = request.args.get("niveau", "").strip()
    famille = request.args.get("famille", "").strip()
    unread_only = request.args.get("unread", "").lower() in ("1", "true")
    sql = "SELECT * FROM notifications WHERE company_id = ?"
    params = [cid]
    # Role-scoped filtering when authenticated (manager sees everything)
    if role == "maintenance":
        sql += " AND (categorie = 'maintenance' OR famille IN ('moteur','freins','pneus','batterie','chaine_froid','carburant'))"
    elif role == "logistique":
        sql += " AND (categorie IN ('logistique','securite') OR famille IN ('retard_livraison','surcharge','securite','rapport'))"
    elif role == "finance":
        sql += " AND (categorie = 'finance' OR famille IN ('carburant','surcharge','retard_livraison'))"
    if niveau:
        sql += " AND niveau = ?"
        params.append(validate_enum(niveau, NOTIFICATION_LEVELS, "niveau"))
    if famille:
        sql += " AND famille = ?"
        params.append(famille)
    if unread_only:
        sql += " AND is_read = 0"
    sql += " ORDER BY id DESC LIMIT 100"
    rows = query_all(sql, params)
    unread_count = sum(1 for r in rows if not r.get("is_read"))
    crit_unread = sum(1 for r in rows if not r.get("is_read") and r.get("niveau") == "CRITIQUE")
    return ok(rows, meta={"company_id": cid, "role": role or "all", "unread_count": unread_count, "critical_unread": crit_unread})


@bp.route("/notifications/<int:notif_id>/read", methods=["POST"])
def mark_notification_read(notif_id: int):
    cid = get_company_id()
    execute_write("UPDATE notifications SET is_read = 1 WHERE id = ? AND company_id = ?", (notif_id, cid))
    return ok({"id": notif_id, "is_read": True})


@bp.route("/notifications/<int:notif_id>/resolve", methods=["POST"])
def resolve_notification(notif_id: int):
    cid = get_company_id()
    row = query_one("SELECT alerte_id FROM notifications WHERE id = ? AND company_id = ?", (notif_id, cid))
    if not row:
        raise AppError("Notification introuvable.", 404, "NOTIFICATION_NOT_FOUND")
    execute_write("UPDATE notifications SET is_read = 1, is_resolved = 1 WHERE id = ? AND company_id = ?", (notif_id, cid))
    if row["alerte_id"]:
        execute_write("UPDATE notification_groups SET statut = 'traitee', updated_at = datetime('now') WHERE alerte_id = ?", (row["alerte_id"],))
    return ok({"id": notif_id, "is_resolved": True})


# ─── Simulator & Estimation ─────────────────────────────────────────
@bp.route("/simulator/scenarios")
def sim_scenarios():
    return ok(SIMULATION_SCENARIOS)


@bp.route("/simulator/estimate", methods=["POST"])
def sim_estimate():
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    vid = data.get("vehicule_id")
    score = 0.0
    nb_live_crit = 0
    if vid:
        vid = str(vid).upper()
        r = query_one("SELECT MAX(score_predictif) AS s FROM maintenance WHERE vehicule_id = ? AND company_id = ?", (vid, cid))
        score = float((r or {}).get("s") or 0.0)
        # If the truck is live in the simulator, fold its current sensor-derived
        # alerts into the estimate instead of relying only on historical maintenance.
        snap = next((x for x in get_fleet_snapshots(company_id=cid, step_running=False) if x.get("truck_id") == vid), None)
        if snap:
            live_alerts = snap.get("alerts") or []
            nb_live_crit = sum(1 for a in live_alerts if a.get("niveau") == "CRITIQUE")

            def live_num(key, default):
                val = snap.get(key)
                return float(default if val is None else val)

            moderate_sensor = (
                live_num("temperature_moteur", 0) > 95
                or live_num("freins_usure_percent", 0) > 60
                or live_num("niveaux_vibration", 0) > 4
                or live_num("consommation_carburant", 0) > 33
                or live_num("pression_pneus", 999) < 100
                or live_num("etat_batterie", 100) < 40
            )
            critical_sensor = (
                live_num("temperature_moteur", 0) > 105
                or live_num("freins_usure_percent", 0) > 80
                or live_num("niveaux_vibration", 0) > 6
                or live_num("pression_pneus", 999) < 90
                or live_num("etat_batterie", 100) < 20
            )
            if moderate_sensor:
                score = max(score, 0.65)
            if critical_sensor or nb_live_crit:
                score = max(score, 0.85)
    charge_est = optional_float(data, "charge_t", 0, 50)
    if charge_est is None:
        charge_est = 20.0
    est = estimate_trip(
        origine=data.get("origine", "Tanger"),
        destination=data.get("destination", "Casablanca"),
        charge_t=charge_est,
        type_cargaison=data.get("type_cargaison", "generale"),
        client_strategique=bool(data.get("client_strategique")),
        vehicle_score=score,
        nb_alertes_critiques=nb_live_crit,
    )
    return ok(est)


@bp.route("/simulator/status")
def sim_status():
    was_running = simulator.journey_status == "running"
    if was_running:
        simulator.step(dt_sec=30)
    snap = simulator.get_data()
    sync_live_snapshot(snap)
    # Auto-generate clean trip PDF & notification when simulated trip finishes
    if was_running and snap["journey_status"] == "finished":
        record_live_event(
            snap,
            "ARRIVAL",
            f"Arrivée simulée à {snap.get('destination')} — progression 100 %.",
        )
        try:
            from app.services.report_service import generate_trip_pdf
            info = generate_trip_pdf(snap)
            cid = snap.get("company_id", get_company_id())
            vid = snap.get("truck_id")
            vid_fk = vid if query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id=?", (vid,)) else None
            execute_write(
                """INSERT INTO reports_history (company_id, report_type, filename, vehicule_id, nature, size_bytes)
                   VALUES (?, 'trajet_pdf', ?, ?, 'generated', ?)""",
                (cid, info["filename"], vid_fk, info["size_bytes"]),
            )
            aid = f"ALR-REPORT-{info['filename']}"
            execute_write(
                """INSERT OR IGNORE INTO notification_groups (alerte_id, company_id, vehicule_id, famille, niveau, statut)
                   VALUES (?, ?, ?, 'logistique', 'OK', 'active')""",
                (aid, cid, vid_fk),
            )
            execute_write(
                """INSERT INTO notifications (alerte_id, company_id, vehicule_id, categorie, famille, niveau,
                       titre, message, origine, raison_decision, is_read, is_resolved, is_simulated)
                   VALUES (?, ?, ?, 'logistique', 'rapport', 'OK', ?, ?, 'simulateur', ?, 0, 0, 1)""",
                (
                    aid, cid, vid_fk,
                    f"Trajet terminé ({snap['origine']} → {snap['destination']}) — Rapport PDF prêt",
                    f"Le rapport opérationnel du véhicule {vid} a été généré automatiquement.",
                    f"PDF:{info['filename']}",
                ),
            )
            snap["auto_report"] = info
        except Exception:
            pass
    return ok(snap)


@bp.route("/simulator/start", methods=["POST"])
def sim_start():
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    truck_id = str(data.get("truck_id") or data.get("vehicule_id") or "V0001").strip().upper()
    origine = data.get("origine", "Tanger")
    destination = data.get("destination", "Casablanca")
    load_t = optional_float(data, "load_tonnes", 0, 45)
    if load_t is None:
        load_t = optional_float(data, "charge_t", 0, 45)
    if load_t is None:
        load_t = 18.0
    type_cargaison = str(data.get("type_cargaison") or "generale")
    if type_cargaison not in {"generale", "refrigeree"}:
        type_cargaison = "generale"
    client_strategique = 1 if data.get("client_strategique") else 0
    mission_id = data.get("mission_id")

    # Auto-create a linked Mission ('en_cours') when launched from the Map/Simulator
    if not mission_id and query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id = ? AND company_id = ?", (truck_id, cid)):
        # Restarting the same simulated truck supersedes its previous unfinished simulated mission.
        for old in query_all(
            """SELECT id FROM missions
               WHERE vehicule_id = ? AND company_id = ? AND is_simulated = 1
                 AND statut IN ('en_cours', 'en_retard')""",
            (truck_id, cid),
        ):
            execute_write(
                "UPDATE missions SET statut='annulee', updated_at=datetime('now') WHERE id=? AND company_id=?",
                (old["id"], cid),
            )
            execute_write(
                """INSERT INTO trip_events (mission_id, company_id, event_type, description, source)
                   VALUES (?, ?, 'SIM_SUPERSEDED', 'Mission simulée remplacée par un nouveau départ pour le même véhicule.', 'simulated')""",
                (old["id"], cid),
            )
        est = estimate_trip(
            origine=origine,
            destination=destination,
            charge_t=load_t,
            type_cargaison=type_cargaison,
            client_strategique=bool(client_strategique),
        )
        ref = f"MSN-{cid.upper()[:3]}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')[:17]}"
        mission_id = execute_write(
            """INSERT INTO missions (company_id, reference, vehicule_id, origine, destination,
                   distance_estimee_km, duree_estimee_h, date_depart, statut, type_cargaison, charge_t, client_strategique,
                   cout_estime_mad, revenu_estime_mad, notes, is_simulated)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'en_cours', ?, ?, ?, ?, ?, 'Lancée depuis Carte Maroc & Simulateur', 1)""",
            (
                cid, ref, truck_id, est["origine"], est["destination"],
                est["distance_km"], est["duree_estimee_h"], datetime.now(timezone.utc).isoformat()[:16],
                type_cargaison, load_t, client_strategique, est["cout_total_estime_mad"], est["revenu_estime_mad"],
            ),
        )
        execute_write("UPDATE vehicles SET statut_operationnel='en_mission' WHERE vehicule_id=? AND company_id=?", (truck_id, cid))
        execute_write(
            """INSERT INTO trip_events (mission_id, company_id, event_type, description, source)
               VALUES (?, ?, 'SIM_START', ?, 'simulated')""",
            (mission_id, cid, f"Camion {truck_id} lancé depuis Carte Maroc ({est['origine']} → {est['destination']})."),
        )

    target_sim = get_or_create_truck_sim(truck_id)
    snap = target_sim.start(
        destination=destination,
        origine=origine,
        truck_id=truck_id,
        company_id=cid,
        scenario_id=str(data.get("scenario_id") or "S01"),
        load_tonnes=load_t,
        mission_id=mission_id,
    )
    sync_live_snapshot(
        snap,
        "SIM_TELEMETRY_START",
        f"Télémétrie initiale enregistrée pour {truck_id} ({snap['origine']} → {snap['destination']}).",
    )
    # Persist simulated alert into notifications if scenario triggers critical threshold
    for al in snap.get("alerts") or []:
        if al["niveau"] == "CRITIQUE":
            aid = f"ALR-SIM-{snap['scenario_id']}-{snap['truck_id']}"
            execute_write(
                """INSERT OR IGNORE INTO notification_groups (alerte_id, company_id, vehicule_id, famille, niveau, statut)
                   VALUES (?, ?, ?, ?, 'CRITIQUE', 'active')""",
                (aid, cid, snap["truck_id"] if query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id=?", (snap["truck_id"],)) else None, al["famille"]),
            )
            execute_write(
                """INSERT INTO notifications (alerte_id, company_id, vehicule_id, categorie, famille, niveau,
                       titre, message, origine, raison_decision, is_read, is_resolved, is_simulated)
                   VALUES (?, ?, ?, ?, ?, 'CRITIQUE', ?, ?, 'simulateur', ?, 0, 0, 1)""",
                (
                    aid, cid,
                    snap["truck_id"] if query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id=?", (snap["truck_id"],)) else None,
                    _notification_category_for_family(al["famille"]),
                    al["famille"], f"[SIMULÉ] {al['message']}", al["message"], f"scenario={snap['scenario_id']}",
                ),
            )
    return ok(snap)


@bp.route("/simulator/stop", methods=["POST"])
def sim_stop():
    snap = simulator.stop()
    sync_live_snapshot(snap, "SIM_STOP", "Simulation arrêtée par l'utilisateur.")
    return ok(snap)


@bp.route("/simulator/fleet")
def sim_fleet():
    cid = get_company_id()
    snaps = get_fleet_snapshots(company_id=cid, step_running=True)
    for s in snaps:
        just_finished = s.pop("_just_finished", False)
        sync_live_snapshot(s)
        if just_finished:
            record_live_event(
                s,
                "ARRIVAL",
                f"Arrivée simulée à {s.get('destination')} — progression 100 %.",
            )
            try:
                from app.services.report_service import generate_trip_pdf
                info = generate_trip_pdf(s)
                vid = s.get("truck_id")
                vid_fk = vid if query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id=?", (vid,)) else None
                execute_write(
                    """INSERT INTO reports_history (company_id, report_type, filename, vehicule_id, nature, size_bytes)
                       VALUES (?, 'trajet_pdf', ?, ?, 'generated', ?)""",
                    (cid, info["filename"], vid_fk, info["size_bytes"]),
                )
                aid = f"ALR-REPORT-{info['filename']}"
                execute_write(
                    """INSERT OR IGNORE INTO notification_groups (alerte_id, company_id, vehicule_id, famille, niveau, statut)
                       VALUES (?, ?, ?, 'logistique', 'OK', 'active')""",
                    (aid, cid, vid_fk),
                )
                execute_write(
                    """INSERT INTO notifications (alerte_id, company_id, vehicule_id, categorie, famille, niveau,
                           titre, message, origine, raison_decision, is_read, is_resolved, is_simulated)
                       VALUES (?, ?, ?, 'logistique', 'rapport', 'OK', ?, ?, 'simulateur', ?, 0, 0, 1)""",
                    (aid, cid, vid_fk, f"Trajet terminé ({s['origine']} → {s['destination']}) — Rapport PDF prêt",
                     f"Le rapport opérationnel du véhicule {vid} est disponible.", f"PDF:{info['filename']}"),
                )
                s["auto_report"] = info
            except Exception:
                pass
    return ok(snaps, meta={"company_id": cid})


@bp.route("/simulator/truck-report/<truck_id>", methods=["POST"])
def sim_truck_report(truck_id: str):
    from app.services.report_service import generate_trip_pdf
    cid = get_company_id()
    tsim = get_or_create_truck_sim(truck_id.upper())
    snap = tsim.get_data()
    snap["company_id"] = cid
    info = generate_trip_pdf(snap)
    vid = snap.get("truck_id")
    vid_fk = vid if query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id=?", (vid,)) else None
    execute_write(
        """INSERT INTO reports_history (company_id, report_type, filename, vehicule_id, nature, size_bytes)
           VALUES (?, 'trajet_pdf', ?, ?, 'generated', ?)""",
        (cid, info["filename"], vid_fk, info["size_bytes"]),
    )
    return ok(info, status_code=201)


@bp.route("/simulator/inject", methods=["POST"])
def sim_inject():
    data = request.get_json(silent=True) or {}
    cid = get_company_id(data.get("company_id"))
    scenario_id = require_str(data, "scenario_id", 80)
    truck_id = str(data.get("truck_id") or "").strip().upper()
    target_sim = get_or_create_truck_sim(truck_id) if truck_id else simulator
    snap = target_sim.inject_scenario(scenario_id, company_id=cid)
    sync_live_snapshot(
        snap,
        "SCENARIO_INJECTED",
        f"Scénario injecté en direct : {scenario_id}.",
    )
    for al in snap.get("alerts") or []:
        if al["niveau"] == "CRITIQUE":
            aid = f"ALR-SIM-{al.get('rule_id', 'RULE')}-{snap['truck_id']}"
            veh_exists = query_one("SELECT vehicule_id FROM vehicles WHERE vehicule_id=?", (snap["truck_id"],))
            vid_fk = snap["truck_id"] if veh_exists else None
            execute_write(
                """INSERT OR IGNORE INTO notification_groups (alerte_id, company_id, vehicule_id, famille, niveau, statut)
                   VALUES (?, ?, ?, ?, 'CRITIQUE', 'active')""",
                (aid, cid, vid_fk, al["famille"]),
            )
            execute_write(
                """INSERT INTO notifications (alerte_id, company_id, vehicule_id, categorie, famille, niveau,
                       titre, message, origine, raison_decision, is_read, is_resolved, is_simulated)
                   VALUES (?, ?, ?, ?, ?, 'CRITIQUE', ?, ?, 'simulateur', ?, 0, 0, 1)""",
                (aid, cid, vid_fk, _notification_category_for_family(al["famille"]), al["famille"], f"[SIMULÉ] {al['message']}", al["message"], f"rule={al.get('rule_id')} scenario={scenario_id}"),
            )
    return ok(snap)


@bp.route("/simulator/reset", methods=["POST"])
def sim_reset():
    cid = get_company_id()
    active = query_all(
        """SELECT id, vehicule_id FROM missions
           WHERE company_id = ? AND is_simulated = 1 AND statut IN ('en_cours', 'en_retard')""",
        (cid,),
    )
    for row in active:
        execute_write(
            "UPDATE missions SET statut='annulee', updated_at=datetime('now') WHERE id=? AND company_id=?",
            (row["id"], cid),
        )
        execute_write(
            """UPDATE vehicles SET statut_operationnel='disponible'
               WHERE vehicule_id=? AND company_id=? AND statut_operationnel='en_mission'""",
            (row["vehicule_id"], cid),
        )
        execute_write(
            """INSERT INTO trip_events (mission_id, company_id, event_type, description, source)
               VALUES (?, ?, 'SIM_RESET', 'Mission simulée interrompue par réinitialisation de la flotte simulée.', 'simulated')""",
            (row["id"], cid),
        )
    removed = reset_fleet(cid)
    return ok({"reset": True, "company_id": cid, "trucks_reset": removed, "simulated_missions_closed": len(active)})
