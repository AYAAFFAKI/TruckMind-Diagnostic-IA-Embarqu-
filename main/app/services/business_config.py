"""TruckMind v6 — Centralized business parameters.

Adapted from experiments/simulateur/config_metier.py (read-only reference).
Values marked [ESTIMATION] are configurable demonstration assumptions,
NOT validated accounting figures.
"""
import os

MOROCCO_CITIES = {
    "Tanger": {"lat": 35.7595, "lon": -5.8340, "distance_from_tanger_km": 0.0},
    "Tétouan": {"lat": 35.5729, "lon": -5.3628, "distance_from_tanger_km": 60.0},
    "Kénitra": {"lat": 34.2610, "lon": -6.5802, "distance_from_tanger_km": 210.0},
    "Rabat": {"lat": 34.0209, "lon": -6.8416, "distance_from_tanger_km": 250.0},
    "Casablanca": {"lat": 33.5731, "lon": -7.5898, "distance_from_tanger_km": 340.0},
    "Fès": {"lat": 34.0181, "lon": -5.0078, "distance_from_tanger_km": 300.0},
    "Meknès": {"lat": 33.8935, "lon": -5.5473, "distance_from_tanger_km": 270.0},
    "Marrakech": {"lat": 31.6295, "lon": -7.9811, "distance_from_tanger_km": 580.0},
    "Agadir": {"lat": 30.4278, "lon": -9.5981, "distance_from_tanger_km": 815.0},
    "Oujda": {"lat": 34.6814, "lon": -1.9086, "distance_from_tanger_km": 560.0},
}

# Alias without accents for tolerant lookup
CITY_ALIASES = {
    "tetouan": "Tétouan",
    "kenitra": "Kénitra",
    "fes": "Fès",
    "meknes": "Meknès",
}

DEFAULT_ROUTE = {
    "origine": "Tanger",
    "destination": "Tétouan",
    "distance_km": 60.0,
    "vitesse_nominale_kmh": 60.0,
    "conso_l_par_km": 0.30,
}


def _env_float(key: str, default: float) -> float:
    raw = os.environ.get(key)
    if raw and raw.strip():
        try:
            return float(raw.strip())
        except ValueError:
            pass
    return default


# [ESTIMATION] — Override via .env IMPACT_<NAME>
PARAMS_IMPACT = {
    "remorquage_mad": _env_float("IMPACT_REMORQUAGE_MAD", 4500.0),
    "reparation_moteur_mad": _env_float("IMPACT_REPARATION_MOTEUR_MAD", 85000.0),
    "reparation_pneu_mad": _env_float("IMPACT_REPARATION_PNEU_MAD", 6000.0),
    "remplacement_freins_mad": _env_float("IMPACT_REMPLACEMENT_FREINS_MAD", 12000.0),
    "prix_gazole_mad_l": _env_float("IMPACT_PRIX_GAZOLE_MAD_L", 11.0),
    "amende_surcharge_par_tonne_mad": _env_float("IMPACT_AMENDE_SURCHARGE_PAR_TONNE_MAD", 800.0),
    "immobilisation_mad_h": _env_float("IMPACT_IMMOBILISATION_MAD_H", 1200.0),
    "dechargement_mad": _env_float("IMPACT_DECHARGEMENT_MAD", 3000.0),
    "penalite_retard_mad_h": _env_float("MISSION_PENALITE_MAD_H", 1500.0),
    "limite_legale_t": _env_float("LIMITE_LEGALE_T", 36.0),
    "conso_l_par_km": 0.30,
    "vitesse_nominale_kmh": 60.0,
}

# Mapping from decision engine alert families to dashboard financial categories
COST_FAMILY_LABELS = {
    "moteur": "Moteur (réparation & remorquage)",
    "freins": "Freins (remplacement)",
    "pneus": "Pneus (réparation & remorquage)",
    "batterie": "Batterie (dépannage)",
    "surcharge": "Surcharge (amende & déchargement)",
    "retard_livraison": "Retard livraison (pénalités)",
    "chaine_froid": "Chaîne du froid (perte marchandise)",
    "carburant": "Carburant (fuite / surconsommation)",
    "securite": "Sécurité (détournement / exposition)",
    "recidive": "Récidive / escalade non résolue",
    "correlation": "Corrélation multi-alertes",
}


def resolve_city(name: str) -> str:
    if not name:
        return "Casablanca"
    s = name.strip()
    if s in MOROCCO_CITIES:
        return s
    low = s.lower()
    if low in CITY_ALIASES:
        return CITY_ALIASES[low]
    for city in MOROCCO_CITIES:
        if city.lower() == low:
            return city
    return s


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two coordinates."""
    import math
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_distance_km(origine: str, destination: str) -> float:
    """Estimate road distance between two Moroccan cities (factor 1.25 over straight line)."""
    o = resolve_city(origine)
    d = resolve_city(destination)
    if o == d:
        return 0.0
    co = MOROCCO_CITIES.get(o)
    cd = MOROCCO_CITIES.get(d)
    if not co or not cd:
        return 250.0
    if o == "Tanger" and cd.get("distance_from_tanger_km"):
        return float(cd["distance_from_tanger_km"])
    if d == "Tanger" and co.get("distance_from_tanger_km"):
        return float(co["distance_from_tanger_km"])
    return round(haversine_km(co["lat"], co["lon"], cd["lat"], cd["lon"]) * 1.25, 1)
