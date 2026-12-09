"""
truck_sim.py — Cœur du simulateur (SANS FastAPI) : importable depuis un notebook.

Le temps est SIMULÉ : chaque step avance l'horloge de 30 s, sans attente réelle.
Le nom du scénario actif n'est jamais exposé dans le payload (vérité terrain à part).
"""
import random
from datetime import datetime, timedelta

import config_metier as cfg
import geo
from scenarios import SCENARIOS

IT = cfg.ITINERAIRE
TOTAL_DISTANCE_KM = IT["distance_km"]
VNOM = IT["vitesse_nominale_kmh"]
STEP_SEC = 30

CHARGE_MAX_TONNES = 30.0
SEUIL_CHARGE_JAUNE = 30.0
SEUIL_CHARGE_ROUGE = 38.0

# (progression min, progression max, nom de zone) — zones génériques, à adapter au vrai itinéraire
ZONES = [(0.00, 0.03, "zone_repos"), (0.55, 0.85, "descente"), (0.97, 1.01, "zone_repos")]


def zone_pour(progress: float) -> str:
    for a, b, nom in ZONES:
        if a <= progress < b:
            return nom
    return "route"


class TruckState:
    def __init__(self, seed=None, truck_id="Volvo_FH_001", total_km=None):
        self.rng = random.Random(seed)
        self.truck_id = truck_id
        self.total_km = float(total_km or TOTAL_DISTANCE_KM)   # trajet plus long pour les plans multi-scénarios
        self.reset_journey()

    # ───────────────────────── Initialisation ─────────────────────────
    def reset_journey(self):
        self.sim_now = datetime.now().replace(microsecond=0)
        self.depart_dt = self.sim_now
        self.step_count = 0
        self.elapsed_sec = 0
        self.distance_km = 0.0
        self.speed_kmh = 0.0
        self.avg_speed_kmh = 0.0
        self.engine_on = False
        self.is_finished = False
        self.load_tonnes = 27.0
        self.fuel_level_liters = 400.0
        self.zone = "zone_repos"
        self.ecart_trajet_km = 0.0
        self.capteurs = {
            "temperature_moteur": 25.0, "pression_pneus": 112.0, "consommation_carburant": 25.0,
            "etat_batterie": 96.0, "niveaux_vibration": 0.0, "freins_usure_percent": 38.0,
            "temperature_freins": 90.0, "temperature_cargaison": None,
        }
        self.mission = cfg.nouvelle_mission(self.sim_now)
        self._recalc_limite()
        self.actifs = []              # scénarios en cours (plusieurs possibles en mode plan)
        self.plan_attente = []        # éléments du plan pas encore démarrés
        self.plan_mode = False
        self.charge_base = self.load_tonnes
        self.scenario_log = []

    @property
    def scenario(self):
        """Compatibilité : premier scénario actif (ou None)."""
        return self.actifs[0] if self.actifs else None

    @property
    def plan_termine(self):
        return not self.actifs and not self.plan_attente

    def _recalc_limite(self):
        nominal = timedelta(hours=self.total_km / VNOM, minutes=self.mission["marge_nominale_min"])
        self.mission["heure_depart"] = self.depart_dt.isoformat()
        self.mission["heure_limite_livraison"] = (self.depart_dt + nominal).isoformat()

    def _positionner(self, progress: float):
        self.distance_km = progress * self.total_km
        self.elapsed_sec = int(progress * self.total_km / VNOM * 3600)
        self.depart_dt = self.sim_now - timedelta(seconds=self.elapsed_sec)
        self.avg_speed_kmh = VNOM if self.elapsed_sec else 0.0

    # ───────────────────────── Scénarios ─────────────────────────
    def lancer_scenario(self, nom: str):
        """Mode démo : remplace l'incident en cours et téléporte le camion à la position du scénario."""
        if nom not in SCENARIOS:
            raise KeyError(nom)
        if self.is_finished:
            self.reset_journey()
        self.arreter_scenario()
        self.plan_attente = []
        st = SCENARIOS[nom].get("setup", {})
        self.load_tonnes = st.get("load_tonnes", 27.0)
        self.ecart_trajet_km = 0.0
        self.mission = cfg.nouvelle_mission(self.depart_dt, **st.get("mission", {}))
        self.capteurs["temperature_cargaison"] = 2.0 if self.mission["type_cargaison"] == "refrigeree" else None
        if "progress" in st:
            self._positionner(st["progress"])
        self._recalc_limite()
        self.engine_on = True
        self._demarrer(nom)

    def lancer_plan(self, plan: dict):
        """Mode banc d'essai : plusieurs scénarios planifiés sur UN seul trajet (voir planificateur.py).
        plan = {"mission": {...}, "elements": [{"scenario": nom, "start_step": n}, ...]}"""
        if self.is_finished:
            self.reset_journey()
        self.arreter_scenario()
        self.plan_mode = True
        self.ecart_trajet_km = 0.0
        self.mission = cfg.nouvelle_mission(self.depart_dt, **plan.get("mission", {}))
        self.capteurs["temperature_cargaison"] = 2.0 if self.mission["type_cargaison"] == "refrigeree" else None
        self._recalc_limite()
        self.engine_on = True
        self.plan_attente = sorted(({"scenario": e["scenario"], "start_step": int(e["start_step"])}
                                    for e in plan.get("elements", [])), key=lambda e: e["start_step"])

    def _demarrer(self, nom):
        defn = SCENARIOS[nom]
        if self.plan_mode:                      # l'état de départ du scénario s'applique à son activation
            st = defn.get("setup", {})
            if "load_tonnes" in st:
                self.load_tonnes = st["load_tonnes"]
        log = {"scenario": nom, "step_debut": self.step_count + 1, "step_fin": None,
               "debut": self.sim_now.isoformat()}
        self.scenario_log.append(log)
        self.actifs.append({"nom": nom, "defn": defn, "phase_idx": 0, "i": 0, "start_vals": None, "log": log})

    def arreter_scenario(self):
        for sc in list(self.actifs):
            self._terminer(sc)

    def _terminer(self, sc):
        if sc in self.actifs:
            self.actifs.remove(sc)
        if sc["log"]["step_fin"] is None:
            sc["log"]["step_fin"] = self.step_count
            sc["log"]["fin"] = self.sim_now.isoformat()
        if self.plan_mode and "load_tonnes" in sc["defn"].get("setup", {}) and not self.actifs_charge():
            self.load_tonnes = self.charge_base         # fin d'un scénario qui avait modifié la charge

    def actifs_charge(self):
        return any("load_tonnes" in a["defn"].get("setup", {}) for a in self.actifs)

    def _activer_plan(self):
        while self.plan_attente and self.plan_attente[0]["start_step"] <= self.step_count:
            self._demarrer(self.plan_attente.pop(0)["scenario"])

    def _phases_courantes(self):
        """[(scénario actif, phase courante)] — termine les scénarios dont toutes les phases sont écoulées."""
        res = []
        for sc in list(self.actifs):
            phases = sc["defn"]["phases"]
            while sc["phase_idx"] < len(phases) and sc["i"] >= phases[sc["phase_idx"]]["steps"]:
                sc["phase_idx"] += 1
                sc["i"], sc["start_vals"] = 0, None
            if sc["phase_idx"] >= len(phases):
                self._terminer(sc)
                continue
            res.append((sc, phases[sc["phase_idx"]]))
        return res

    # ───────────────────────── Modèle physique ─────────────────────────
    def _vitesse(self, facteurs, arret):
        if arret or not self.engine_on:
            return 0.0
        base = VNOM
        if self.load_tonnes >= SEUIL_CHARGE_ROUGE:
            base *= 0.80
        elif self.load_tonnes > SEUIL_CHARGE_JAUNE:
            base *= 0.90
        if self.zone == "descente":
            base *= 0.95
        base *= facteurs.get("vitesse", 1.0)
        return max(0.0, base + self.rng.uniform(-3, 3) * (base / VNOM))

    def _baseline(self, progress, facteurs):
        r = self.rng.uniform
        load = self.load_tonnes
        surcharge = max(0.0, load - 30.0)
        spd = self.speed_kmh
        vib = 2.0 + spd / 100 * 2.5 + surcharge * 0.12 + r(-0.5, 0.5)
        if self.capteurs["pression_pneus"] < 90:
            vib *= 1.25
        descente = 60.0 * load / 30.0 if self.zone == "descente" else 0.0
        conso = (22.0 * (1 + load / 50.0 * 0.25) * (1 + spd / 100 * 0.15)
                 * facteurs.get("consommation", 1.0) + r(-1, 1))
        return {
            "temperature_moteur": 80.0 + progress * 15.0 + surcharge * 1.0 + r(-2, 2),
            "pression_pneus": 112.0 - surcharge * 0.4 - progress * 4.0 + r(-1.5, 1.5),
            "etat_batterie": 96.0 - progress * 2.0 + r(-0.3, 0.3),
            "niveaux_vibration": vib,
            "freins_usure_percent": 38.0 + progress * 0.5 + r(-0.2, 0.2),
            "temperature_freins": 120.0 + max(0.0, load - 20.0) * 2.0 + descente + r(-5, 5),
            "consommation_carburant": conso,
            "temperature_cargaison": (2.0 + r(-0.2, 0.2)) if self.mission["type_cargaison"] == "refrigeree" else None,
            "ecart_trajet_km": 0.0,
        }

    def _appliquer_phase(self, sc, phase, base):
        rampe = phase.get("rampe", {})
        if sc["start_vals"] is None:
            sc["start_vals"] = {k: (self.ecart_trajet_km if k == "ecart_trajet_km" else self.capteurs.get(k))
                                for k in rampe}
        sc["i"] += 1
        frac = sc["i"] / phase["steps"]
        for k, cible in rampe.items():
            cible_val = base.get(k) if cible == "base" else cible
            if cible_val is None:          # ex. température cargaison sur cargaison non réfrigérée
                continue
            depart = sc["start_vals"].get(k)
            if depart is None:
                depart = cible_val
            v = depart + (cible_val - depart) * frac
            if cible != "base":
                v += self.rng.uniform(-1, 1) * 0.003 * abs(v)
            base[k] = v

    # ───────────────────────── Un pas de simulation ─────────────────────────
    def step(self, dt=STEP_SEC):
        if self.is_finished:
            return
        self.engine_on = True
        self.step_count += 1
        self.sim_now += timedelta(seconds=dt)
        self.elapsed_sec += dt
        progress = self.distance_km / self.total_km
        self.zone = zone_pour(progress)

        self._activer_plan()
        phases = self._phases_courantes()
        for sc, ph in phases:
            if sc["i"] == 0 and "set" in ph and "load_tonnes" in ph["set"]:
                self.load_tonnes = ph["set"]["load_tonnes"]
        facteurs = {}
        for _, ph in phases:
            for k, v in ph.get("facteurs", {}).items():
                facteurs[k] = facteurs.get(k, 1.0) * v          # effets de plusieurs scénarios : ils se multiplient
        arret = any(ph.get("arret") for _, ph in phases)
        fuite = sum(ph.get("fuite_l", 0.0) for _, ph in phases)

        self.speed_kmh = self._vitesse(facteurs, arret)
        dist_step = self.speed_kmh / 3600.0 * dt
        self.distance_km = min(self.total_km, self.distance_km + dist_step)

        base = self._baseline(progress, facteurs)
        for sc, ph in phases:
            self._appliquer_phase(sc, ph, base)
            inst = ph.get("instable")          # capteur peu fiable : `rafale` lectures aberrantes toutes les `periode` lectures
            if inst and sc["i"] % inst.get("periode", 3) >= inst.get("periode", 3) - inst.get("rafale", 1):
                base[inst["capteur"]] = inst["valeur"]
        self.ecart_trajet_km = base.pop("ecart_trajet_km")
        self.capteurs.update(base)

        attendu = self.capteurs["consommation_carburant"] / 100.0 * dist_step
        self.fuel_level_liters = max(0.0, self.fuel_level_liters - attendu - fuite)

        self.avg_speed_kmh = round(self.distance_km / (self.elapsed_sec / 3600.0), 2) if self.elapsed_sec else 0.0

        if self.distance_km >= self.total_km:
            self.is_finished = True
            self.engine_on = False
            self.speed_kmh = 0.0
            self.zone = zone_pour(1.0)
            self.arreter_scenario()
            self.plan_attente = []

    # ───────────────────────── Export ─────────────────────────
    def _eta(self):
        if self.is_finished:
            return self.sim_now
        # vitesse moyenne « lissée » : en début de trajet la moyenne est bruitée, on la mélange à la vitesse nominale
        if self.step_count >= 6 and self.avg_speed_kmh > 5:
            w = self.step_count / (self.step_count + 30.0)
            v = w * self.avg_speed_kmh + (1 - w) * VNOM
        else:
            v = VNOM
        return self.sim_now + timedelta(hours=(self.total_km - self.distance_km) / v)

    def get_position(self):
        p = min(1.0, self.distance_km / self.total_km)
        lat = IT["lat_depart"] + (IT["lat_arrivee"] - IT["lat_depart"]) * p
        lon = IT["lon_depart"] + (IT["lon_arrivee"] - IT["lon_depart"]) * p
        lat, lon = geo.decaler_position(lat, lon, IT, self.ecart_trajet_km)
        return {"lat": round(lat, 5), "lon": round(lon, 5)}

    @staticmethod
    def format_time(seconds):
        return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"

    def _drapeaux(self):
        c = self.capteurs
        return {
            "temperature_moteur_alerte": c["temperature_moteur"] >= 100.0,
            "pression_pneus_alerte": c["pression_pneus"] < 90.0 or c["pression_pneus"] > 125.0,
            "consommation_elevee": c["consommation_carburant"] > 35.0,
            "batterie_faible": c["etat_batterie"] < 30.0,
            "vibrations_anormales": c["niveaux_vibration"] > 8.0,
            "freins_defectueux": c["freins_usure_percent"] > 80.0 or c["temperature_freins"] >= 400.0,
        }

    def to_dict(self):
        c = self.capteurs
        fl = self._drapeaux()
        libelles = {"temperature_moteur_alerte": ("temp", "Température moteur élevée"),
                    "pression_pneus_alerte": ("pneu", "Pression pneus anormale"),
                    "consommation_elevee": ("conso", "Consommation élevée"),
                    "batterie_faible": ("batterie", "Batterie faible"),
                    "vibrations_anormales": ("vibrations", "Vibrations anormales"),
                    "freins_defectueux": ("freins", "Freins en alerte")}
        actif = next(((t, d) for k, (t, d) in libelles.items() if fl[k]), None)
        eta = self._eta()
        progress = min(1.0, self.distance_km / self.total_km)
        statut = ("Arrivée à destination ✓" if self.is_finished
                  else f"En cours : {progress * 100:.1f}% du trajet")
        return {
            "truck_id": self.truck_id,
            "timestamp": self.sim_now.isoformat(),
            "step": self.step_count,
            "journey_status": statut,
            "engine_status": "Moteur en marche" if self.engine_on else "Moteur arrêté",
            "position": self.get_position(),
            "zone_courante": self.zone,
            "distance_covered_km": round(self.distance_km, 2),
            "total_distance_km": self.total_km,
            "progress_percent": round(progress * 100, 1),
            "current_speed_kmh": round(self.speed_kmh, 2),
            "avg_speed_kmh": self.avg_speed_kmh,
            "elapsed_time_sec": self.elapsed_sec,
            "elapsed_time_formatted": self.format_time(self.elapsed_sec),
            "estimated_arrival_time": eta.strftime("%H:%M:%S"),
            "eta_iso": eta.isoformat(),
            "load_tonnes": self.load_tonnes,
            "charge_max_autorisee_tonnes": CHARGE_MAX_TONNES,
            "surcharge_active": self.load_tonnes > CHARGE_MAX_TONNES,
            "surcharge_niveau": ("rouge" if self.load_tonnes >= SEUIL_CHARGE_ROUGE
                                 else "jaune" if self.load_tonnes > SEUIL_CHARGE_JAUNE else "none"),
            "charge_seuil_jaune": SEUIL_CHARGE_JAUNE,
            "charge_seuil_rouge": SEUIL_CHARGE_ROUGE,
            "fuel_level_liters": round(self.fuel_level_liters, 2),
            "consommation_carburant": round(c["consommation_carburant"], 2),
            "temperature_moteur": round(c["temperature_moteur"], 1),
            "pression_pneus": round(c["pression_pneus"], 1),
            "etat_batterie": round(c["etat_batterie"], 1),
            "niveaux_vibration": round(c["niveaux_vibration"], 2),
            "freins_usure_percent": round(c["freins_usure_percent"], 1),
            "temperature_freins": round(c["temperature_freins"], 1),
            "temperature_cargaison": (None if c["temperature_cargaison"] is None
                                      else round(c["temperature_cargaison"], 1)),
            **fl,
            "anomalie_detectee": any(fl.values()),
            "anomalie_type_actif": actif[0] if actif else None,
            "anomalie_scenario_actif": None,          # masqué : voir /ground_truth
            "anomalie_steps_restants": 0,
            "description_anomalie": actif[1] if actif else "État normal",
            "is_finished": self.is_finished,
            "next_maintenance_due": (self.sim_now + timedelta(days=12)).strftime("%Y-%m-%d"),
            "mission": self.mission,
        }
