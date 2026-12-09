"""
scenarios.py — Catalogue de scénarios d'incidents (chaque incident = une HISTOIRE).

Chaque scénario définit :
  setup   : état initial (position en % du trajet, charge, contexte de mission)
  phases  : liste ordonnée ; chaque phase dure `steps` pas de 30 s et peut contenir
              rampe    {capteur: valeur_cible | "base"}  → évolution linéaire progressive
              facteurs {"vitesse": x, "consommation": x}  → couplages entre capteurs
              arret    True                               → camion à l'arrêt
              fuite_l  litres perdus par step             → fuite / siphonnage
              set      {"load_tonnes": x}                 → changement d'état (ex. délestage)
  attendu_regles : règles que le moteur DOIT déclencher (vérité terrain pour l'évaluation)

Le moteur de règles ne lit JAMAIS ce catalogue : il détecte à partir des données seules.
"""

SCENARIOS = {

    "perte_refroidissement": {
        "label": "Perte de refroidissement moteur",
        "description": "Température moteur en hausse progressive, sans intervention, jusqu'à l'emballement.",
        "domaines": ["maintenance", "logistique"],
        "setup": {"progress": 0.20},
        "phases": [
            {"nom": "normal", "steps": 3},
            {"nom": "montée en température", "steps": 8, "rampe": {"temperature_moteur": 101.0},
             "facteurs": {"consommation": 1.10}},
            {"nom": "surchauffe", "steps": 6, "rampe": {"temperature_moteur": 112.0},
             "facteurs": {"vitesse": 0.90, "consommation": 1.15}},
            {"nom": "maintien sans intervention", "steps": 12, "rampe": {"temperature_moteur": 113.0},
             "facteurs": {"vitesse": 0.90, "consommation": 1.15}},
            {"nom": "emballement", "steps": 4, "rampe": {"temperature_moteur": 123.0},
             "facteurs": {"vitesse": 0.80, "consommation": 1.20}},
            {"nom": "arrêt et refroidissement", "steps": 8, "rampe": {"temperature_moteur": "base"},
             "facteurs": {"vitesse": 0.40}},
        ],
        "attendu_regles": ["R-TEMP-01", "R-TEMP-02", "R-TEMP-03", "R-TEMP-04"],
        "consequences_possibles": ["R-LIV-01", "R-LIV-02"],
    },

    "descente_freins_chauffe": {
        "label": "Surchauffe des freins en descente longue",
        "description": "Camion chargé en zone de descente : la température des freins grimpe jusqu'au risque de fading.",
        "domaines": ["maintenance", "logistique"],
        "setup": {"progress": 0.56, "load_tonnes": 29.5},
        "phases": [
            {"nom": "début de descente", "steps": 3},
            {"nom": "échauffement", "steps": 6, "rampe": {"temperature_freins": 330.0}},
            {"nom": "fading", "steps": 8, "rampe": {"temperature_freins": 430.0}},
            {"nom": "maintien", "steps": 4, "rampe": {"temperature_freins": 440.0}},
            {"nom": "arrêt et refroidissement", "steps": 8, "rampe": {"temperature_freins": "base"},
             "facteurs": {"vitesse": 0.30}},
        ],
        "attendu_regles": ["R-FREIN-01", "R-FREIN-02"],
        "consequences_possibles": ["R-LIV-01", "R-LIV-02"],
    },

    "crevaison_lente": {
        "label": "Crevaison lente puis éclatement de pneu",
        "description": "Perte de pression progressive, vibrations croissantes, puis éclatement et arrêt.",
        "domaines": ["maintenance", "logistique", "finance"],
        "setup": {"progress": 0.20},
        "phases": [
            {"nom": "normal", "steps": 3},
            {"nom": "perte lente", "steps": 12, "rampe": {"pression_pneus": 72.0},
             "facteurs": {"vitesse": 0.92}},
            {"nom": "éclatement", "steps": 1, "rampe": {"pression_pneus": 18.0},
             "facteurs": {"vitesse": 0.30}},
            {"nom": "arrêt", "steps": 8, "rampe": {"pression_pneus": 18.0}, "arret": True},
            {"nom": "intervention", "steps": 4, "rampe": {"pression_pneus": "base"}},
        ],
        "attendu_regles": ["R-PNEU-01", "R-PNEU-02", "R-PNEU-03", "R-PNEU-04"],
        "consequences_possibles": ["R-LIV-01", "R-LIV-02"],
    },

    "surcharge_reglementaire": {
        "label": "Surcharge au-delà de la limite légale",
        "description": "Le camion part avec une charge supérieure au plafond réglementaire : risque d'amende et d'immobilisation.",
        "domaines": ["logistique", "finance"],
        "setup": {"progress": 0.0, "load_tonnes": 38.5,
                  "mission": {"valeur_marchandise_mad": 95000}},
        "phases": [
            {"nom": "départ en surcharge", "steps": 10},
            {"nom": "délestage partiel", "steps": 3, "set": {"load_tonnes": 34.0}},
            {"nom": "reprise", "steps": 8},
        ],
        "attendu_regles": ["R-SURC-02"],          # R-SURC-01 (même famille) est absorbée par R-SURC-02
        "consequences_possibles": ["R-LIV-01", "R-LIV-02"],
    },

    "retard_livraison": {
        "label": "Retard de livraison (embouteillage / travaux)",
        "description": "Ralentissements cumulés : l'heure d'arrivée estimée dépasse la limite fixée par le client.",
        "domaines": ["logistique", "finance"],
        "setup": {"progress": 0.10,
                  "mission": {"client_strategique": True, "penalite_retard_mad_h": 3500}},
        "phases": [
            {"nom": "normal", "steps": 4},
            {"nom": "embouteillage / travaux", "steps": 36, "facteurs": {"vitesse": 0.35}},
            {"nom": "circulation dense", "steps": 14, "facteurs": {"vitesse": 0.60}},
            {"nom": "reprise", "steps": 10},
        ],
        "attendu_regles": ["R-LIV-01", "R-LIV-02"],
    },

    "fuite_carburant": {
        "label": "Perte anormale de carburant (fuite ou siphonnage)",
        "description": "Le niveau du réservoir baisse bien plus vite que la consommation attendue.",
        "domaines": ["finance", "maintenance"],
        "setup": {"progress": 0.25},
        "phases": [
            {"nom": "normal", "steps": 4},
            {"nom": "perte anormale", "steps": 16, "fuite_l": 3.0},
            {"nom": "fuite stoppée", "steps": 8},
        ],
        "attendu_regles": ["R-CARB-01", "R-CARB-02"],
    },

    "detournement_vehicule": {
        "label": "Détournement suspecté (écart de trajet puis arrêt)",
        "description": "Le camion quitte l'itinéraire puis s'arrête hors zone autorisée avec une marchandise de forte valeur.",
        "domaines": ["logistique", "finance"],
        "setup": {"progress": 0.30,
                  "mission": {"valeur_marchandise_mad": 450000, "client_strategique": True,
                              "penalite_retard_mad_h": 3500}},
        "phases": [
            {"nom": "normal", "steps": 4},
            {"nom": "écart de trajet", "steps": 6, "rampe": {"ecart_trajet_km": 4.0},
             "facteurs": {"vitesse": 0.90}},
            {"nom": "arrêt prolongé hors zone", "steps": 14, "rampe": {"ecart_trajet_km": 4.2}, "arret": True},
            {"nom": "retour sur l'itinéraire", "steps": 6, "rampe": {"ecart_trajet_km": 0.0}},
        ],
        "attendu_regles": ["R-SEC-01", "R-SEC-02"],
        "consequences_possibles": ["R-LIV-01", "R-LIV-02"],
    },

    "panne_batterie_chaine_froid": {
        "label": "Panne batterie et rupture de la chaîne du froid",
        "description": "La batterie s'effondre, le groupe frigorifique s'arrête et la température de la cargaison dérive.",
        "domaines": ["maintenance", "logistique", "finance"],
        "setup": {"progress": 0.15,
                  "mission": {"type_cargaison": "refrigeree", "valeur_marchandise_mad": 160000,
                              "temp_cargaison_max_c": 4.0}},
        "phases": [
            {"nom": "normal", "steps": 3},
            {"nom": "décharge batterie", "steps": 8, "rampe": {"etat_batterie": 18.0}},
            {"nom": "batterie critique", "steps": 6,
             "rampe": {"etat_batterie": 8.0, "temperature_cargaison": 5.5}},
            {"nom": "groupe froid arrêté", "steps": 10,
             "rampe": {"etat_batterie": 8.0, "temperature_cargaison": 11.0}},
            {"nom": "dépannage", "steps": 6,
             "rampe": {"etat_batterie": "base", "temperature_cargaison": "base"}},
        ],
        "attendu_regles": ["R-BATT-01", "R-BATT-02", "R-FROID-01", "R-FROID-02"],
    },
}


# ───────────────────────── Catalogue étendu (généré) ─────────────────────────
# Les 8 scénarios ci-dessus restent inchangés (reproductibilité). Le catalogue paramétrique en ajoute ~50 :
# balayage de chaque seuil du cahier des charges + scénarios narratifs. Voir catalogue.py.
from catalogue import completer_historiques, generer_catalogue  # noqa: E402

completer_historiques(SCENARIOS)
SCENARIOS.update(generer_catalogue())
