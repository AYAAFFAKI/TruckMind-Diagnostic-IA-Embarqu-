"""TruckMind v6 — Thread-safe fleet simulator with full experimental scenario catalog.

Reads narrative & parametric scenarios read-only from `experiments/simulateur/`
without ever modifying `experiments/`. Supports injecting ANY scenario LIVE onto
the moving truck and evaluating matching rule IDs.
Always flags telemetry with `data_origin: 'simulated'`.
"""
import random
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from app.services.business_config import MOROCCO_CITIES, estimate_distance_km, resolve_city

FALLBACK_SCENARIOS = [
    {"id": "S01", "label": "Trajet nominal (aucun incident)", "description": "Conduite normale sans dépassement de seuil.", "domaines": ["maintenance"], "attendu_regles": [], "kind": "nominal"},
    {"id": "perte_refroidissement", "label": "Perte de refroidissement moteur", "description": "Température moteur en hausse progressive jusqu'à surchauffe critique.", "domaines": ["maintenance", "logistique"], "attendu_regles": ["R-TEMP-01", "R-TEMP-02", "R-TEMP-03", "R-TEMP-04"], "kind": "moteur"},
    {"id": "descente_freins_chauffe", "label": "Surchauffe des freins en descente longue", "description": "Usure/échauffement des freins jusqu'au fading.", "domaines": ["maintenance", "logistique"], "attendu_regles": ["R-FREIN-01", "R-FREIN-02"], "kind": "freins"},
    {"id": "crevaison_lente", "label": "Crevaison lente puis éclatement de pneu", "description": "Chute de pression pneus jusqu'au seuil critique.", "domaines": ["maintenance", "logistique", "finance"], "attendu_regles": ["R-PNEU-01", "R-PNEU-02", "R-PNEU-03", "R-PNEU-04"], "kind": "pneus"},
    {"id": "surcharge_reglementaire", "label": "Surcharge au-delà de la limite légale", "description": "Charge supérieure à 36 tonnes (décret 2-10-421).", "domaines": ["logistique", "finance"], "attendu_regles": ["R-SURC-02"], "kind": "surcharge"},
    {"id": "retard_livraison", "label": "Retard de livraison (embouteillage / travaux)", "description": "Ralentissement fort dégradant l'ETA client.", "domaines": ["logistique", "finance"], "attendu_regles": ["R-LIV-01", "R-LIV-02"], "kind": "retard_livraison"},
    {"id": "fuite_carburant", "label": "Perte anormale de carburant (fuite / siphonnage)", "description": "Surconsommation / fuite anormale.", "domaines": ["finance", "maintenance"], "attendu_regles": ["R-CARB-01", "R-CARB-02"], "kind": "carburant"},
    {"id": "detournement_vehicule", "label": "Détournement suspecté (écart de trajet)", "description": "Écart d'itinéraire puis arrêt prolongé hors zone.", "domaines": ["logistique", "finance"], "attendu_regles": ["R-SEC-01", "R-SEC-02"], "kind": "securite"},
    {"id": "panne_batterie_chaine_froid", "label": "Panne batterie et rupture chaîne du froid", "description": "Batterie critique entraînant une dérive thermique cargaison.", "domaines": ["maintenance", "logistique", "finance"], "attendu_regles": ["R-BATT-01", "R-BATT-02", "R-FROID-01", "R-FROID-02"], "kind": "batterie"},
]


def _load_experimental_scenarios() -> List[dict]:
    """Load the full read-only scenario catalog from experiments/simulateur/."""
    exp_dir = Path(__file__).resolve().parents[3] / "experiments" / "simulateur"
    if not (exp_dir / "scenarios.py").exists():
        return list(FALLBACK_SCENARIOS)
    try:
        added = False
        if str(exp_dir) not in sys.path:
            sys.path.insert(0, str(exp_dir))
            added = True
        import scenarios as exp_scenarios  # type: ignore
        raw = getattr(exp_scenarios, "SCENARIOS", {}) or {}
        items = [{"id": "S01", "label": "Trajet nominal (aucun incident)", "description": "Aucun incident injecté — conduite normale.", "domaines": ["maintenance"], "attendu_regles": [], "kind": "nominal", "nb_phases": 1}]
        for sid, spec in raw.items():
            if not isinstance(spec, dict):
                continue
            label = str(spec.get("label") or sid)
            desc = str(spec.get("description") or "")
            domaines = list(spec.get("domaines") or ["maintenance"])
            regles = list(spec.get("attendu_regles") or [])
            kind = _infer_kind(sid, regles)
            items.append({
                "id": sid,
                "label": label,
                "description": desc,
                "domaines": domaines,
                "attendu_regles": regles,
                "kind": kind,
                "nb_phases": len(spec.get("phases") or []),
            })
        if added and str(exp_dir) in sys.path:
            sys.path.remove(str(exp_dir))
        return items if len(items) > 1 else list(FALLBACK_SCENARIOS)
    except Exception:
        return list(FALLBACK_SCENARIOS)


def _infer_kind(sid: str, regles: List[str]) -> str:
    txt = f"{sid} {' '.join(regles)}".upper()
    if "TEMP" in txt or "REFROID" in txt or "MOTEUR" in txt or "S02" in txt or "S03" in txt:
        return "moteur"
    if "FREIN" in txt or "S05" in txt:
        return "freins"
    if "PNEU" in txt or "CREV" in txt or "S04" in txt:
        return "pneus"
    if "BATT" in txt or "FROID" in txt or "S06" in txt or "S11" in txt:
        return "batterie"
    if "SURC" in txt or "CHARGE" in txt or "S09" in txt:
        return "surcharge"
    if "CARB" in txt or "FUITE" in txt or "S07" in txt:
        return "carburant"
    if "SEC" in txt or "DETOUR" in txt or "S15" in txt:
        return "securite"
    if "LIV" in txt or "RETARD" in txt or "S10" in txt:
        return "retard_livraison"
    return "maintenance"


SIMULATION_SCENARIOS: List[dict] = _load_experimental_scenarios()
_SCENARIO_BY_ID: Dict[str, dict] = {s["id"]: s for s in SIMULATION_SCENARIOS}


def get_scenario_meta(scenario_id: str) -> dict:
    return _SCENARIO_BY_ID.get(scenario_id) or {"id": scenario_id, "label": scenario_id, "kind": _infer_kind(scenario_id, []), "attendu_regles": [], "domaines": ["maintenance"]}


class TruckSimulator:
    """In-memory vehicle simulator exposing structured numeric lat/lon & live scenario injection."""

    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> dict:
        with self._lock:
            self.company_id = "atlas"
            self.truck_id = "V0001"
            self.mission_id: Optional[int] = None
            self.origine = "Tanger"
            self.destination = "Casablanca"
            orig = MOROCCO_CITIES[self.origine]
            self.lat = orig["lat"]
            self.lon = orig["lon"]
            self.distance_total_km = estimate_distance_km(self.origine, self.destination)
            self.distance_covered_km = 0.0
            self.progress_percent = 0.0
            self.journey_status = "idle"
            self.engine_status = "off"
            self.scenario_id = "S01"
            self.elapsed_sec = 0
            self.speed_kmh = 0.0
            self.load_tonnes = 18.0
            self.temperature_moteur = 86.0
            self.pression_pneus = 110.0
            self.freins_usure_percent = 24.0
            self.etat_batterie = 92.0
            self.niveaux_vibration = 2.4
            self.consommation_carburant = 29.5
            self.qualite_huile = 84.0
            self.ecart_trajet_km = 0.0
            self.temperature_cargaison = 3.0
            self.events: List[dict] = []
            self.updated_at = datetime.now(timezone.utc).isoformat()
            return self._snapshot_unlocked()

    def start(
        self,
        destination: str = "Casablanca",
        origine: str = "Tanger",
        truck_id: str = "V0001",
        company_id: str = "atlas",
        scenario_id: str = "S01",
        load_tonnes: float = 18.0,
        mission_id: Optional[int] = None,
    ) -> dict:
        with self._lock:
            self.origine = resolve_city(origine) if resolve_city(origine) in MOROCCO_CITIES else "Tanger"
            self.destination = resolve_city(destination) if resolve_city(destination) in MOROCCO_CITIES else "Casablanca"
            self.company_id = company_id
            self.truck_id = truck_id
            self.mission_id = mission_id
            self.scenario_id = scenario_id if scenario_id in _SCENARIO_BY_ID else "S01"
            self.load_tonnes = max(0.0, min(45.0, float(load_tonnes)))
            orig = MOROCCO_CITIES[self.origine]
            self.lat, self.lon = orig["lat"], orig["lon"]
            self.distance_total_km = max(1.0, estimate_distance_km(self.origine, self.destination))
            self.distance_covered_km = 0.0
            self.progress_percent = 0.0
            self.elapsed_sec = 0
            self.journey_status = "running"
            self.engine_status = "on"
            self.speed_kmh = 72.0
            self.temperature_moteur = 88.0
            self.pression_pneus = 109.0
            self.freins_usure_percent = 28.0
            self.etat_batterie = 90.0
            self.niveaux_vibration = 2.8
            self.consommation_carburant = 30.2
            self.ecart_trajet_km = 0.0
            self.temperature_cargaison = 3.0
            meta = get_scenario_meta(self.scenario_id)
            self.events = [{
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "type": "START",
                "level": "INFO",
                "message": f"Départ simulé {self.origine} → {self.destination} · Scénario : {meta['label']}",
                "position": {"lat": self.lat, "lon": self.lon},
            }]
            self._apply_scenario_unlocked()
            self.updated_at = datetime.now(timezone.utc).isoformat()
            return self._snapshot_unlocked()

    def inject_scenario(self, scenario_id: str, company_id: Optional[str] = None) -> dict:
        """Inject a scenario LIVE onto the moving truck (starts it if idle)."""
        with self._lock:
            if company_id:
                self.company_id = company_id
            if self.journey_status != "running":
                self.journey_status = "running"
                self.engine_status = "on"
                self.speed_kmh = 72.0
            self.scenario_id = scenario_id
            meta = get_scenario_meta(scenario_id)
            self._apply_scenario_unlocked()
            self.events.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "type": "SCENARIO_INJECTED",
                "level": "WARNING" if meta.get("kind") != "nominal" else "OK",
                "message": f"Scénario injecté en direct : {meta['label']} ({scenario_id})",
                "position": {"lat": self.lat, "lon": self.lon},
            })
            self.updated_at = datetime.now(timezone.utc).isoformat()
            return self._snapshot_unlocked()

    def stop(self) -> dict:
        with self._lock:
            self.journey_status = "stopped"
            self.engine_status = "off"
            self.speed_kmh = 0.0
            self.events.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "type": "STOP",
                "level": "INFO",
                "message": "Simulation arrêtée par l'utilisateur.",
                "position": {"lat": self.lat, "lon": self.lon},
            })
            self.updated_at = datetime.now(timezone.utc).isoformat()
            return self._snapshot_unlocked()

    def step(self, dt_sec: int = 30) -> dict:
        with self._lock:
            if self.journey_status != "running":
                return self._snapshot_unlocked()
            self.elapsed_sec += dt_sec
            step_km = (self.speed_kmh / 3600.0) * dt_sec * 18.0
            self.distance_covered_km = min(self.distance_total_km, self.distance_covered_km + step_km)
            ratio = self.distance_covered_km / self.distance_total_km if self.distance_total_km else 1.0
            self.progress_percent = round(ratio * 100.0, 1)

            orig = MOROCCO_CITIES[self.origine]
            dest = MOROCCO_CITIES[self.destination]
            self.lat = round(orig["lat"] + (dest["lat"] - orig["lat"]) * ratio, 5)
            self.lon = round(orig["lon"] + (dest["lon"] - orig["lon"]) * ratio, 5)

            self.speed_kmh = round(max(20.0, min(95.0, self.speed_kmh + random.uniform(-2.5, 2.5))), 1)
            self.temperature_moteur = round(self.temperature_moteur + random.uniform(-0.5, 0.8), 1)
            self.pression_pneus = round(max(18.0, self.pression_pneus + random.uniform(-0.4, 0.2)), 1)
            self.freins_usure_percent = round(min(100.0, self.freins_usure_percent + 0.12), 1)
            self.etat_batterie = round(max(5.0, self.etat_batterie - 0.10), 1)
            self.niveaux_vibration = round(max(1.0, self.niveaux_vibration + random.uniform(-0.2, 0.3)), 2)
            self.consommation_carburant = round(max(22.0, self.consommation_carburant + random.uniform(-0.3, 0.4)), 2)

            self._apply_scenario_unlocked()

            if self.progress_percent >= 100.0:
                self.journey_status = "finished"
                self.engine_status = "off"
                self.speed_kmh = 0.0
                self.events.append({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "type": "ARRIVAL",
                    "level": "OK",
                    "message": f"Arrivée simulée à {self.destination}.",
                    "position": {"lat": self.lat, "lon": self.lon},
                })
            self.updated_at = datetime.now(timezone.utc).isoformat()
            return self._snapshot_unlocked()

    def _apply_scenario_unlocked(self) -> None:
        meta = get_scenario_meta(self.scenario_id)
        kind = meta.get("kind", "nominal")
        if kind == "nominal":
            return
        if kind == "moteur":
            self.temperature_moteur = max(self.temperature_moteur, 108.5)
            self.niveaux_vibration = max(self.niveaux_vibration, 10.4)
        elif kind == "freins":
            self.freins_usure_percent = max(self.freins_usure_percent, 88.0)
        elif kind == "pneus":
            self.pression_pneus = min(self.pression_pneus, 71.0)
            self.niveaux_vibration = max(self.niveaux_vibration, 12.6)
        elif kind == "batterie":
            self.etat_batterie = min(self.etat_batterie, 11.5)
            self.temperature_cargaison = max(self.temperature_cargaison, 8.5)
        elif kind == "surcharge":
            self.load_tonnes = max(self.load_tonnes, 38.5)
        elif kind == "carburant":
            self.consommation_carburant = max(self.consommation_carburant, 46.8)
        elif kind == "securite":
            self.ecart_trajet_km = max(self.ecart_trajet_km, 4.2)
            self.speed_kmh = min(self.speed_kmh, 25.0)
        elif kind == "retard_livraison":
            self.speed_kmh = min(self.speed_kmh, 28.0)

    def get_active_alerts(self) -> List[dict]:
        alerts = []
        if self.temperature_moteur >= 105:
            alerts.append({"rule_id": "R-TEMP-03", "famille": "moteur", "niveau": "CRITIQUE", "message": f"Température moteur critique ({self.temperature_moteur}°C)"})
        elif self.temperature_moteur >= 100:
            alerts.append({"rule_id": "R-TEMP-01", "famille": "moteur", "niveau": "WARNING", "message": f"Température moteur élevée ({self.temperature_moteur}°C)"})
        if self.pression_pneus <= 75:
            alerts.append({"rule_id": "R-PNEU-02", "famille": "pneus", "niveau": "CRITIQUE", "message": f"Pression pneus critique ({self.pression_pneus} PSI)"})
        elif self.pression_pneus <= 90:
            alerts.append({"rule_id": "R-PNEU-01", "famille": "pneus", "niveau": "WARNING", "message": f"Pression pneus basse ({self.pression_pneus} PSI)"})
        if self.freins_usure_percent >= 85:
            alerts.append({"rule_id": "R-FREIN-02", "famille": "freins", "niveau": "CRITIQUE", "message": f"Usure freins critique ({self.freins_usure_percent}%)"})
        if self.etat_batterie <= 15:
            alerts.append({"rule_id": "R-BATT-02", "famille": "batterie", "niveau": "CRITIQUE", "message": f"Batterie critique ({self.etat_batterie}%)"})
        if self.temperature_cargaison > 4.0 and self.etat_batterie <= 15:
            alerts.append({"rule_id": "R-FROID-02", "famille": "chaine_froid", "niveau": "CRITIQUE", "message": f"Rupture chaîne du froid ({self.temperature_cargaison}°C > 4°C)"})
        if self.consommation_carburant >= 45:
            alerts.append({"rule_id": "R-CARB-02", "famille": "carburant", "niveau": "CRITIQUE", "message": f"Fuite / surconsommation critique ({self.consommation_carburant} L/100km)"})
        if self.niveaux_vibration >= 12:
            alerts.append({"rule_id": "R-VIB-02", "famille": "moteur", "niveau": "CRITIQUE", "message": f"Vibrations critiques ({self.niveaux_vibration} mm/s)"})
        if self.load_tonnes > 36:
            alerts.append({"rule_id": "R-SURC-02", "famille": "surcharge", "niveau": "CRITIQUE", "message": f"Surcharge illégale ({self.load_tonnes} t > 36 t)"})
        if self.ecart_trajet_km >= 3.0:
            alerts.append({"rule_id": "R-SEC-01", "famille": "securite", "niveau": "CRITIQUE", "message": f"Écart de trajet suspect ({self.ecart_trajet_km} km)"})
        if self.journey_status == "running" and self.speed_kmh <= 30:
            alerts.append({"rule_id": "R-LIV-01", "famille": "retard_livraison", "niveau": "WARNING", "message": f"Ralentissement fort ({self.speed_kmh} km/h) — risque retard"})
        return alerts

    def _snapshot_unlocked(self) -> dict:
        meta = get_scenario_meta(self.scenario_id)
        remaining_km = max(0.0, self.distance_total_km - self.distance_covered_km)
        eta_h = round(remaining_km / max(self.speed_kmh, 60.0), 2) if self.journey_status == "running" else 0.0
        return {
            "company_id": self.company_id,
            "truck_id": self.truck_id,
            "mission_id": self.mission_id,
            "scenario_id": self.scenario_id,
            "scenario_label": meta.get("label"),
            "origine": self.origine,
            "destination": self.destination,
            "journey_status": self.journey_status,
            "engine_status": self.engine_status,
            "position": {"lat": self.lat, "lon": self.lon},
            "distance_covered_km": round(self.distance_covered_km, 2),
            "total_distance_km": round(self.distance_total_km, 2),
            "progress_percent": self.progress_percent,
            "elapsed_time_sec": self.elapsed_sec,
            "remaining_eta_h": eta_h,
            "speed_kmh": self.speed_kmh,
            "load_tonnes": self.load_tonnes,
            "temperature_moteur": self.temperature_moteur,
            "pression_pneus": self.pression_pneus,
            "freins_usure_percent": self.freins_usure_percent,
            "etat_batterie": self.etat_batterie,
            "niveaux_vibration": self.niveaux_vibration,
            "consommation_carburant": self.consommation_carburant,
            "qualite_huile": self.qualite_huile,
            "ecart_trajet_km": self.ecart_trajet_km,
            "temperature_cargaison": self.temperature_cargaison,
            "alerts": self.get_active_alerts(),
            "events": self.events[-25:],
            "updated_at": self.updated_at,
            "data_origin": "simulated",
        }

    def get_data(self) -> dict:
        with self._lock:
            return self._snapshot_unlocked()


simulator = TruckSimulator()

# Multi-truck fleet simulator registry (each moving truck has its own color)
TRUCK_COLORS = ["#60A5FA", "#34D399", "#F59E0B", "#A78BFA", "#F472B6", "#38BDF8", "#FB923C", "#2DD4BF"]
_FLEET_LOCK = threading.Lock()
_SIM_FLEET: Dict[str, TruckSimulator] = {"V0001": simulator}


def _color_for_truck(truck_id: str) -> str:
    return TRUCK_COLORS[sum(ord(c) for c in str(truck_id)) % len(TRUCK_COLORS)]


def get_or_create_truck_sim(truck_id: str) -> TruckSimulator:
    with _FLEET_LOCK:
        if truck_id not in _SIM_FLEET:
            s = TruckSimulator()
            s.truck_id = truck_id
            _SIM_FLEET[truck_id] = s
        return _SIM_FLEET[truck_id]


def get_fleet_snapshots(company_id: Optional[str] = None, step_running: bool = False) -> List[dict]:
    with _FLEET_LOCK:
        sims = list(_SIM_FLEET.values())
    out = []
    for s in sims:
        was_running = s.journey_status == "running"
        if step_running and was_running:
            s.step(dt_sec=30)
        snap = s.get_data()
        if company_id and snap.get("company_id") != company_id:
            continue
        snap["color"] = _color_for_truck(snap["truck_id"])
        snap["_just_finished"] = was_running and snap["journey_status"] == "finished"
        out.append(snap)
    return out


def reset_fleet(company_id: Optional[str] = None) -> int:
    """Remove/reset simulated trucks for a company without touching DB reference rows."""
    with _FLEET_LOCK:
        to_remove = [
            tid for tid, sim in _SIM_FLEET.items()
            if company_id is None or sim.company_id == company_id
        ]
        for tid in to_remove:
            if tid == "V0001":
                _SIM_FLEET[tid].reset()
            else:
                _SIM_FLEET.pop(tid, None)
    return len(to_remove)
