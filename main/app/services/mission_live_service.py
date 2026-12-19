"""TruckMind v6 — Persistence of live simulator telemetry into operational missions.

The simulator itself is intentionally in-memory for speed.  This module mirrors every
polled snapshot into `missions` (additive telemetry columns) and writes lifecycle
entries into `trip_events`, so the SQL side of the RAG chat can answer questions such
as "où est le camion V0048 ?" using the same verified company-scoped database as the
rest of the application.
"""
import json
import logging
from typing import Optional

from app.db import execute_write, query_one

log = logging.getLogger("truckmind.mission_live")

_SENSOR_KEYS = (
    "speed_kmh",
    "load_tonnes",
    "temperature_moteur",
    "pression_pneus",
    "freins_usure_percent",
    "etat_batterie",
    "niveaux_vibration",
    "consommation_carburant",
    "qualite_huile",
    "ecart_trajet_km",
    "temperature_cargaison",
)


def _sensors_payload(snap: dict) -> str:
    payload = {key: snap.get(key) for key in _SENSOR_KEYS if snap.get(key) is not None}
    payload["alerts"] = snap.get("alerts") or []
    payload["data_origin"] = snap.get("data_origin", "simulated")
    return json.dumps(payload, ensure_ascii=False)


def persist_live_snapshot(snap: dict) -> Optional[int]:
    """Mirror one simulator snapshot into its linked mission row.

    Returns the mission id when a row was updated, otherwise None.  The function is
    additive/non-destructive: historical mission fields are preserved and only live
    telemetry/status columns are updated.
    """
    mission_id = snap.get("mission_id")
    if not mission_id:
        return None

    company_id = snap.get("company_id") or "atlas"
    mission = query_one(
        "SELECT id, statut, vehicule_id FROM missions WHERE id = ? AND company_id = ?",
        (mission_id, company_id),
    )
    if not mission:
        return None

    journey_status = str(snap.get("journey_status") or "")
    current_status = mission.get("statut")
    target_status = current_status

    # A terminal mission is never re-opened by telemetry.  Otherwise, the simulator
    # state machine mirrors the operational mission state machine.
    if current_status not in ("terminee", "annulee"):
        if journey_status == "running":
            target_status = "en_cours"
        elif journey_status == "finished":
            target_status = "terminee"
        elif journey_status == "stopped":
            target_status = "annulee"

    pos = snap.get("position") or {}
    execute_write(
        """UPDATE missions
           SET statut = ?,
               scenario_id = ?,
               progress_percent = ?,
               distance_parcourue_km = ?,
               current_lat = ?,
               current_lon = ?,
               current_speed_kmh = ?,
               remaining_eta_h = ?,
               sensors_json = ?,
               last_telemetry_at = ?,
               updated_at = datetime('now')
           WHERE id = ? AND company_id = ?""",
        (
            target_status,
            snap.get("scenario_id"),
            float(snap.get("progress_percent") or 0.0),
            float(snap.get("distance_covered_km") or 0.0),
            pos.get("lat"),
            pos.get("lon"),
            float(snap.get("speed_kmh") or 0.0),
            snap.get("remaining_eta_h"),
            _sensors_payload(snap),
            snap.get("updated_at"),
            mission_id,
            company_id,
        ),
    )

    vehicle_id = snap.get("truck_id") or mission.get("vehicule_id")
    if vehicle_id:
        if journey_status == "running":
            execute_write(
                "UPDATE vehicles SET statut_operationnel = 'en_mission' WHERE vehicule_id = ? AND company_id = ?",
                (vehicle_id, company_id),
            )
        elif journey_status in ("finished", "stopped"):
            execute_write(
                "UPDATE vehicles SET statut_operationnel = 'disponible' WHERE vehicule_id = ? AND company_id = ?",
                (vehicle_id, company_id),
            )
    return int(mission_id)


def record_live_event(snap: dict, event_type: str, description: str) -> Optional[int]:
    """Append a lifecycle event linked to the mission of this snapshot."""
    mission_id = snap.get("mission_id")
    if not mission_id:
        return None
    company_id = snap.get("company_id") or "atlas"
    pos = snap.get("position") or {}
    return execute_write(
        """INSERT INTO trip_events (mission_id, company_id, event_type, description, lat, lon, source)
           VALUES (?, ?, ?, ?, ?, ?, 'simulated')""",
        (mission_id, company_id, event_type, description, pos.get("lat"), pos.get("lon")),
    )


def sync_live_snapshot(snap: dict, event_type: Optional[str] = None, event_description: Optional[str] = None) -> Optional[int]:
    """Persist snapshot and optionally one lifecycle event, without breaking polling on failure."""
    try:
        mission_id = persist_live_snapshot(snap)
        if mission_id and event_type and event_description:
            record_live_event(snap, event_type, event_description)
        return mission_id
    except Exception as exc:  # noqa: BLE001 — telemetry sync must not break the live map
        log.warning("Live mission telemetry sync skipped: %s", exc, exc_info=True)
        return None
