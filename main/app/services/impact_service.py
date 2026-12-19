"""TruckMind v6 — Trip & risk estimation service (MAD, [ESTIMATION])."""
from app.services.business_config import PARAMS_IMPACT, estimate_distance_km, resolve_city


def estimate_trip(
    origine: str = "Tanger",
    destination: str = "Casablanca",
    charge_t: float = 20.0,
    type_cargaison: str = "generale",
    client_strategique: bool = False,
    vehicle_score: float = 0.2,
    nb_alertes_critiques: int = 0,
) -> dict:
    """Estimate distance, duration, fuel cost, risk cost, and probable alerts.

    Always flagged with `data_origin: 'estimated'` — never presented as real telemetry.
    """
    orig = resolve_city(origine)
    dest = resolve_city(destination)
    distance_km = estimate_distance_km(orig, dest)
    vitesse = PARAMS_IMPACT["vitesse_nominale_kmh"]
    duree_h = round(distance_km / vitesse, 2) if vitesse > 0 else 0.0
    conso_l = round(distance_km * PARAMS_IMPACT["conso_l_par_km"], 1)
    cout_carburant = round(conso_l * PARAMS_IMPACT["prix_gazole_mad_l"], 2)

    probable_alerts = []
    cout_risque = 0.0

    # Overload risk (Decree 2-10-421 placeholder limit 36t)
    if charge_t > PARAMS_IMPACT["limite_legale_t"]:
        exces = charge_t - PARAMS_IMPACT["limite_legale_t"]
        probable_alerts.append(f"Surcharge (+{exces:.1f} t au-dessus de {PARAMS_IMPACT['limite_legale_t']:.0f} t)")
        cout_risque += exces * PARAMS_IMPACT["amende_surcharge_par_tonne_mad"] + PARAMS_IMPACT["dechargement_mad"]

    if vehicle_score > 0.8 or nb_alertes_critiques > 0:
        probable_alerts.append("Risque mécanique élevé — inspection avant départ recommandée")
        cout_risque += PARAMS_IMPACT["remorquage_mad"] + PARAMS_IMPACT["remplacement_freins_mad"] * 0.5
    elif vehicle_score > 0.5:
        probable_alerts.append("Usure modérée — surveillance température & freins")
        cout_risque += PARAMS_IMPACT["reparation_pneu_mad"] * 0.5

    if str(type_cargaison).lower() == "refrigeree":
        probable_alerts.append("Surveillance chaîne du froid requise")
        if client_strategique:
            cout_risque += PARAMS_IMPACT["penalite_retard_mad_h"] * 2.0

    if vehicle_score > 0.8 or nb_alertes_critiques > 0 or charge_t > PARAMS_IMPACT["limite_legale_t"]:
        risque = "Élevé"
    elif vehicle_score > 0.5 or str(type_cargaison).lower() == "refrigeree" or client_strategique:
        risque = "Modéré"
    else:
        risque = "Faible"

    cout_total = round(cout_carburant + cout_risque, 2)
    revenu_estime = round(distance_km * (22.0 if type_cargaison == "refrigeree" else 17.0) * (1.15 if client_strategique else 1.0), 2)

    return {
        "origine": orig,
        "destination": dest,
        "distance_km": distance_km,
        "duree_estimee_h": duree_h,
        "duree_formatee": f"{int(duree_h)}h {int(round((duree_h % 1) * 60)):02d}min",
        "carburant_estime_l": conso_l,
        "cout_carburant_mad": cout_carburant,
        "cout_risques_mad": round(cout_risque, 2),
        "cout_total_estime_mad": cout_total,
        "revenu_estime_mad": revenu_estime,
        "risque_estime": risque,
        "alertes_probables": probable_alerts,
        "parametres": {
            "vitesse_nominale_kmh": vitesse,
            "conso_l_par_km": PARAMS_IMPACT["conso_l_par_km"],
            "prix_gazole_mad_l": PARAMS_IMPACT["prix_gazole_mad_l"],
            "limite_legale_t": PARAMS_IMPACT["limite_legale_t"],
        },
        "data_origin": "estimated",
        "disclaimer": "Estimation paramétrée de démonstration — ne constitue pas une mesure réelle ni un devis comptable.",
    }
