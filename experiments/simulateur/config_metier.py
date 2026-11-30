"""
config_metier.py — Paramètres métier de TruckMind (contexte de mission, contacts, coûts).

⚠️  Toutes les valeurs ci-dessous sont des HYPOTHÈSES DE DÉMONSTRATION [PLACEHOLDER].
    En Phase 1, elles seront lues depuis SQLite (tables routes, trips, fleet_costs).
    La limite légale de 36 t vient de votre dataset (décret n° 2-10-421, ensemble à
    4 essieux) : à adapter selon la configuration réelle du camion.
"""
import os
from datetime import datetime, timedelta

try:                                    # lit le .env du projet (dossier courant ou dossiers parents)
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
except ImportError:
    pass


def _env(cle, defaut):
    """Valeur du .env / de l'environnement, sinon valeur par défaut."""
    v = os.getenv(cle)
    return v.strip() if v and v.strip() else defaut


# ───────────────────────── Itinéraire ─────────────────────────
ITINERAIRE = {
    "origine": "Tanger",
    "destination": "Tétouan",
    "lat_depart": 35.7595, "lon_depart": -5.8340,
    "lat_arrivee": 35.5729, "lon_arrivee": -5.3628,
    "distance_km": 60.0,
    "vitesse_nominale_kmh": 60.0,
}

# ───────────────────────── Contacts par rôle ─────────────────────────
# .env : CONTACT_MAINTENANCE_EMAIL, CONTACT_MAINTENANCE_TEL, CONTACT_LOGISTIQUE_..., CONTACT_FINANCE_...
CONTACTS = {
    role: {"nom": nom,
           "email": _env(f"CONTACT_{role.upper()}_EMAIL", f"{role}@exemple.ma"),
           "telephone": _env(f"CONTACT_{role.upper()}_TEL", f"+21260000000{i}")}
    for i, (role, nom) in enumerate([("maintenance", "Responsable maintenance"),
                                     ("logistique", "Responsable logistique (dispatcher)"),
                                     ("finance", "Responsable flotte / finance")], start=1)
}

# ───────────────────────── Paramètres de coût [PLACEHOLDER] ─────────────────────────
PARAMS_IMPACT = {
    "remorquage_mad": 4500,
    "reparation_moteur_mad": 85000,
    "reparation_pneu_mad": 6000,
    "remplacement_freins_mad": 12000,
    "prix_gazole_mad_l": 11.0,
    "amende_surcharge_par_tonne_mad": 800,
    "immobilisation_mad_h": 1200,
    "dechargement_mad": 3000,
    "retard_immobilisation_moteur_min": 90,
    "retard_crevaison_min": 45,
    "retard_freins_min": 60,
    "retard_batterie_min": 60,
    "retard_surcharge_min": 180,
    "retard_securite_min": 120,
    "froid_perte_totale_apres_min": 30,   # marchandise réputée perdue après N min hors plage
}

# .env : IMPACT_<NOM_EN_MAJUSCULES>=valeur  (ex. IMPACT_PRIX_GAZOLE_MAD_L=10.8)
for _cle in PARAMS_IMPACT:
    _v = os.getenv("IMPACT_" + _cle.upper())
    if _v and _v.strip():
        PARAMS_IMPACT[_cle] = float(_v)


def nouvelle_mission(depart: datetime, **override) -> dict:
    """Contexte de mission par défaut (cargaison générale, client standard)."""
    m = {
        "mission_id": f"TRIP-{depart:%Y%m%d}-001",
        "chauffeur": _env("MISSION_CHAUFFEUR", "Chauffeur A (exemple)"),
        "client": _env("MISSION_CLIENT", "Client Exemple SARL"),
        "client_strategique": False,
        "type_cargaison": "generale",            # generale | refrigeree
        "valeur_marchandise_mad": 60000,
        "temp_cargaison_max_c": 4.0,             # utilisé si refrigeree
        "penalite_retard_mad_h": float(_env("MISSION_PENALITE_MAD_H", 1500)),
        "limite_legale_t": float(_env("LIMITE_LEGALE_T", 36.0)),
        "marge_nominale_min": float(_env("MISSION_MARGE_MIN", 12)),                # marge de livraison au départ
        "itineraire": dict(ITINERAIRE),
    }
    m.update(override)
    return m
