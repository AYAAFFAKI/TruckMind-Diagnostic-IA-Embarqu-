"""
catalogue.py — Génération PARAMÉTRIQUE de scénarios (50+) et vérité terrain INDÉPENDANTE de rules.yaml.

Principe
  • Le moteur de règles ne connaît aucun scénario : il lit uniquement des capteurs.
  • La vérité terrain ("attendu") n'est PAS une liste d'identifiants de règles. Elle décrit ce qu'un
    responsable métier attend : quelle famille d'alerte, quel niveau maximal, quel type d'appel.
    Elle est calculée à partir du CAHIER DES CHARGES ci-dessous (ce que la physique / le métier exige),
    pas à partir de rules.yaml → si une règle est mal calibrée, le banc d'essai le détecte.
  • Ajouter un capteur ou un palier = ajouter une ligne dans CAHIER_DES_CHARGES (aucun code).

Chaque scénario porte :
  phases        comme avant (rampe / facteurs / arret / fuite_l / set)
  attendu       [{"famille", "niveau_max": AUCUN|WARNING|CRITIQUE, "appel": aucun|differe|immediat}]
  consequences  familles d'alerte tolérées comme effet secondaire (ex. retard de livraison)
  fenetre       (progress_min, progress_max) : où sur le trajet le scénario peut démarrer
  besoins       conditions : "roulant" (le camion doit rouler)
"""
import math

NIVEAUX = {"AUCUN": 0, "WARNING": 1, "CRITIQUE": 2}
APPELS = {"aucun": 0, "differe": 1, "immediat": 2}

# ═══════════════════════════ CAHIER DES CHARGES (indépendant de rules.yaml) ═══════════════════════════
# capteur : famille d'alerte, sens, valeur de départ typique, pente max (unités / step de 30 s) pour
# ne pas déclencher les règles de "vitesse de variation", paliers (seuil, niveau, appel), contexte requis.
CAHIER_DES_CHARGES = {
    "temperature_moteur": {
        "famille": "temperature_moteur", "sens": "hausse", "depart": 80.0, "pente": 1.0, "fenetre": (0.0, 0.60),
        "paliers": [(100, "WARNING", "aucun"), (110, "CRITIQUE", "differe"), (120, "CRITIQUE", "immediat")]},
    "temperature_freins": {
        "famille": "freins", "sens": "hausse", "depart": 120.0, "pente": 8.0, "fenetre": (0.57, 0.78),
        "paliers": [(300, "WARNING", "aucun"), (400, "CRITIQUE", "immediat")]},
    "pression_pneus": {
        "famille": "pneus", "sens": "baisse", "depart": 112.0, "pente": 1.5, "fenetre": (0.03, 0.90),
        "paliers": [(90, "WARNING", "aucun"), (75, "CRITIQUE", "differe"), (50, "CRITIQUE", "immediat")]},
    "etat_batterie": {
        "famille": "batterie", "sens": "baisse", "depart": 96.0, "pente": 2.0, "fenetre": (0.03, 0.90),
        "mission": {"type_cargaison": "generale"}, "besoins": [],
        "paliers": [(30, "WARNING", "aucun"), (15, "CRITIQUE", "aucun")]},     # appel seulement si réfrigérée
    "niveaux_vibration": {
        "famille": "vibrations", "sens": "hausse", "depart": 2.0, "pente": 0.5, "fenetre": (0.03, 0.90),
        "besoins": ["roulant"],
        "paliers": [(8, "WARNING", "aucun"), (12, "CRITIQUE", "differe")]},
    "freins_usure_percent": {
        "famille": "usure_freins", "sens": "hausse", "depart": 38.0, "pente": 1.5, "fenetre": (0.03, 0.90),
        "paliers": [(75, "WARNING", "aucun"), (90, "CRITIQUE", "differe")]},
}

LIBELLES = {
    "temperature_moteur": "température moteur", "temperature_freins": "température des freins",
    "pression_pneus": "pression des pneus", "etat_batterie": "état de la batterie",
    "niveaux_vibration": "niveau de vibration", "freins_usure_percent": "usure des freins",
}


# Délai métier (min) avant un appel différé, par famille d'alerte (défaut : 5 min). Sert à prévoir l'appel
# attendu selon la rapidité de réponse du destinataire.
DELAI_APPEL_DIFFERE_MIN = {"usure_freins": 10, "recidive": 10}


def P(nom, steps, rampe=None, fac=None, arret=False, fuite=None, set=None, normal=False, instable=None):
    """Construit une phase."""
    ph = {"nom": nom, "steps": steps}
    if rampe:
        ph["rampe"] = rampe
    if fac:
        ph["facteurs"] = fac
    if arret:
        ph["arret"] = True
    if fuite:
        ph["fuite_l"] = fuite
    if set:
        ph["set"] = set
    if normal:
        ph["normal"] = True
    if instable:
        ph["instable"] = instable          # {"capteur", "valeur", "periode", "rafale"} : lectures aberrantes (capteur peu fiable)
    return ph


def attendu_depuis_pic(capteur, pic):
    """Niveau et type d'appel attendus quand `capteur` atteint `pic` (d'après le cahier des charges)."""
    spec = CAHIER_DES_CHARGES[capteur]
    niveau, appel = "AUCUN", "aucun"
    for seuil, n, a in spec["paliers"]:
        franchi = pic >= seuil if spec["sens"] == "hausse" else pic <= seuil
        if franchi:
            niveau, appel = n, a
    return [{"famille": spec["famille"], "niveau_max": niveau, "appel": appel}]


# ═══════════════════════════ 1. Scénarios de BALAYAGE (juste sous / juste au-dessus de chaque seuil) ═══════════════════════════
def _balayage():
    out = {}
    for capteur, spec in CAHIER_DES_CHARGES.items():
        for seuil, niveau, appel in spec["paliers"]:
            marge = max(1.0, 0.025 * abs(seuil))
            for cote in ("sous", "sur"):
                signe = 1 if spec["sens"] == "hausse" else -1
                # "sous" = on reste du côté sûr du seuil ; "sur" = on le franchit
                pic = seuil - signe * marge if cote == "sous" else seuil + signe * marge
                attendu = attendu_depuis_pic(capteur, pic)
                n_montee = max(4, math.ceil(abs(pic - spec["depart"]) / spec["pente"]))
                tenue = 26 if attendu[0]["appel"] == "differe" else 10      # assez long pour laisser l'appel différé s'écouler
                nom = f"{capteur}__{cote}_{seuil:g}"
                out[nom] = {
                    "label": f"{LIBELLES[capteur].capitalize()} : {pic:g} ({cote} le seuil {seuil:g})",
                    "description": f"Balayage : {LIBELLES[capteur]} évolue jusqu'à {pic:g}, {'sous' if cote == 'sous' else 'au-dessus de'} "
                                   f"la limite du cahier des charges ({seuil:g}). Résultat attendu : {attendu[0]['niveau_max']}.",
                    "domaines": ["maintenance"],
                    "setup": {"mission": dict(spec.get("mission", {}))},
                    "phases": [P("normal", 3, normal=True), P("évolution", n_montee, rampe={capteur: pic}),
                               P("maintien", tenue, rampe={capteur: pic}), P("retour", 6, rampe={capteur: "base"})],
                    "attendu": attendu, "consequences": ["livraison"],
                    "fenetre": spec["fenetre"], "besoins": list(spec.get("besoins", [])), "type": "balayage",
                }
    return out


# ═══════════════════════════ 2. Scénarios NARRATIFS (contexte métier, dynamique, mémoire) ═══════════════════════════
def _narratifs():
    S = {}

    def add(nom, label, description, phases, attendu, domaines=("maintenance",), mission=None, load=None,
            consequences=("livraison",), fenetre=(0.03, 0.90), besoins=(), exclusions=(), appels_attendus=None):
        setup = {}
        if mission:
            setup["mission"] = mission
        if load is not None:
            setup["load_tonnes"] = load
        S[nom] = {"label": label, "description": description, "domaines": list(domaines), "setup": setup,
                  "phases": phases, "attendu": attendu, "consequences": list(consequences),
                  "fenetre": fenetre, "besoins": list(besoins), "exclusions": list(exclusions),
                  "appels_attendus": appels_attendus, "type": "narratif"}

    # ── Moteur : dynamique rapide, oscillation (mémoire), alerte prolongée sans prise en charge
    add("moteur__extreme_rapide", "Emballement moteur très rapide",
        "La température dépasse 120 °C en 3 minutes : appel immédiat attendu.",
        [P("normal", 2, normal=True), P("emballement", 6, rampe={"temperature_moteur": 126.0}),
         P("maintien", 10, rampe={"temperature_moteur": 126.0}), P("arrêt", 8, rampe={"temperature_moteur": "base"})],
        [{"famille": "temperature_moteur", "niveau_max": "CRITIQUE", "appel": "immediat"}], fenetre=(0.0, 0.6))
    cycle = lambda: [P("pic", 3, rampe={"temperature_moteur": 105.0}), P("creux", 6, rampe={"temperature_moteur": "base"})]
    add("moteur__oscillant", "Surchauffe intermittente (alerte qui se rouvre)",
        "La température monte au-dessus de 100 °C puis redescend, quatre fois de suite : la cause n'est jamais traitée.",
        [P("normal", 3, normal=True)] + cycle() * 4 + [P("fin", 4)],
        [{"famille": "temperature_moteur", "niveau_max": "WARNING", "appel": "aucun"},
         {"famille": "recidive", "niveau_max": "CRITIQUE", "appel": "differe"}],
        consequences=("livraison",), fenetre=(0.0, 0.5))
    add("moteur__critique_prolonge", "Surchauffe critique prolongée sans prise en charge",
        "110-115 °C pendant 25 minutes : un premier appel puis une relance vers le contact suivant sont attendus si personne ne répond.",
        [P("normal", 3, normal=True), P("montée", 12, rampe={"temperature_moteur": 114.0}),
         P("maintien", 56, rampe={"temperature_moteur": 114.0}), P("arrêt", 8, rampe={"temperature_moteur": "base"})],
        [{"famille": "temperature_moteur", "niveau_max": "CRITIQUE", "appel": "differe"}],
        fenetre=(0.0, 0.5), appels_attendus=2)

    # ── Pneus : éclatement (arrêt)
    add("pneus__eclatement", "Éclatement de pneu et arrêt",
        "Perte de pression puis éclatement : arrêt du camion, appel immédiat.",
        [P("normal", 3, normal=True), P("perte", 8, rampe={"pression_pneus": 85.0}),
         P("éclatement", 1, rampe={"pression_pneus": 18.0}), P("arrêt", 14, rampe={"pression_pneus": 18.0}, arret=True),
         P("intervention", 4, rampe={"pression_pneus": "base"})],
        [{"famille": "pneus", "niveau_max": "CRITIQUE", "appel": "immediat"}],
        consequences=("livraison", "securite"), fenetre=(0.05, 0.50))

    # ── Surcharge
    for suffixe, charge, niveau, label in (("benine", 29.0, "AUCUN", "Charge dans la limite autorisée"),
                                           ("moderee", 33.0, "WARNING", "Charge au-dessus de la charge autorisée, sous la limite légale"),
                                           ("legale", 38.5, "CRITIQUE", "Charge au-dessus de la limite légale")):
        add(f"surcharge__{suffixe}", label, f"Camion chargé à {charge:g} t.",
            [P("départ chargé", 12), P("délestage", 3, set={"load_tonnes": 28.0}), P("reprise", 6)],
            [{"famille": "surcharge", "niveau_max": niveau, "appel": "aucun"}],
            domaines=("logistique", "finance"), load=charge, fenetre=(0.04, 0.45),
            consequences=("livraison", "temperature_moteur"))

    # ── Retard de livraison (le résultat dépend du client : stratégique ou non)
    def retard(suffixe, facteur, duree, niveau, appel, strategique):
        add(f"retard__{suffixe}", f"Retard de livraison ({suffixe.replace('_', ' ')})",
            "Ralentissements cumulés qui consomment la marge de livraison.",
            [P("normal", 4, normal=True), P("ralentissement", duree, fac={"vitesse": facteur}), P("reprise", 8)],
            [{"famille": "livraison", "niveau_max": niveau, "appel": appel}],
            domaines=("logistique", "finance"), mission={"client_strategique": strategique},
            fenetre=(0.30, 0.48), consequences=("livraison",))
    retard("benin", 0.92, 8, "AUCUN", "aucun", False)
    retard("moderee_standard", 0.5, 10, "WARNING", "aucun", False)
    retard("critique_standard", 0.35, 30, "CRITIQUE", "aucun", False)
    retard("critique_strategique", 0.35, 30, "CRITIQUE", "differe", True)

    # ── Carburant
    for suffixe, fuite, duree, niveau, appel in (("benigne", 0.4, 10, "AUCUN", "aucun"), ("moderee", 1.5, 12, "WARNING", "aucun"),
                                                 ("forte", 3.0, 18, "CRITIQUE", "differe")):
        add(f"carburant__{suffixe}", f"Perte de carburant {suffixe}", f"Fuite de {fuite:g} L par step.",
            [P("normal", 4, normal=True), P("perte", duree, fuite=fuite), P("stoppée", 10)],
            [{"famille": "carburant", "niveau_max": niveau, "appel": appel}],
            domaines=("finance", "maintenance"), fenetre=(0.03, 0.80))

    # ── Sécurité
    for suffixe, valeur, ecart, niveau, appel, arret in (("benin", 60000, 1.2, "AUCUN", "aucun", False),
                                                         ("valeur_basse", 60000, 4.0, "CRITIQUE", "differe", True),
                                                         ("valeur_haute", 450000, 4.0, "CRITIQUE", "immediat", True)):
        ph = [P("normal", 4, normal=True), P("écart de trajet", 6, rampe={"ecart_trajet_km": ecart}, fac={"vitesse": 0.9})]
        if arret:
            ph.append(P("arrêt hors zone", 24, rampe={"ecart_trajet_km": ecart + 0.2}, arret=True))
        else:
            ph.append(P("tenue", 6, rampe={"ecart_trajet_km": ecart}))
        ph.append(P("retour itinéraire", 6, rampe={"ecart_trajet_km": 0.0}))
        add(f"securite__detournement_{suffixe}", f"Écart d'itinéraire ({suffixe.replace('_', ' ')})",
            f"Écart de {ecart:g} km, marchandise de {valeur:,} MAD.".replace(",", " "), ph,
            [{"famille": "securite", "niveau_max": niveau, "appel": appel}], domaines=("logistique", "finance"),
            mission={"valeur_marchandise_mad": valeur}, fenetre=(0.05, 0.50), consequences=("livraison",))
    add("securite__arret_non_prevu", "Arrêt prolongé non prévu sur la route",
        "Le camion reste immobile plus de 5 minutes hors zone de repos.",
        [P("normal", 4, normal=True), P("arrêt", 24, arret=True), P("reprise", 6)],
        [{"famille": "securite", "niveau_max": "CRITIQUE", "appel": "differe"}], domaines=("logistique",),
        fenetre=(0.05, 0.50), consequences=("livraison",))

    # ── Capteurs peu fiables : le moteur ouvre une alerte sur un pic isolé, la couche de décision doit attendre une confirmation
    add("moteur__capteur_instable", "Capteur de température moteur instable (pics isolés)",
        "La sonde renvoie des rafales de 2 lectures à 95 °C toutes les 4 minutes alors que le moteur est normal : fiabilité de la source faible.",
        [P("normal", 3, normal=True), P("sonde instable", 24, instable={"capteur": "temperature_moteur", "valeur": 95.0, "periode": 8, "rafale": 2}),
         P("retour", 6)],
        [{"famille": "temperature_moteur", "niveau_max": "WARNING", "appel": "aucun"},
         {"famille": "recidive", "niveau_max": "CRITIQUE", "appel": "differe"}], fenetre=(0.0, 0.5))
    add("pneus__capteur_instable", "Capteur de pression instable (pics isolés)",
        "La pression affiche des rafales de 2 lectures à 100 PSI toutes les 4 minutes alors que les pneus sont sains.",
        [P("normal", 3, normal=True), P("sonde instable", 24, instable={"capteur": "pression_pneus", "valeur": 100.0, "periode": 8, "rafale": 2}),
         P("retour", 6)],
        [{"famille": "pneus", "niveau_max": "WARNING", "appel": "aucun"},
         {"famille": "recidive", "niveau_max": "CRITIQUE", "appel": "differe"}], fenetre=(0.05, 0.8))

    # ── Chaîne du froid
    add("froid__derive_legere", "Dérive légère de la température de la cargaison",
        "La cargaison réfrigérée dépasse légèrement sa plage (sans perte totale).",
        [P("normal", 3, normal=True), P("dérive", 8, rampe={"temperature_cargaison": 5.5}),
         P("maintien", 6, rampe={"temperature_cargaison": 5.5}), P("retour", 6, rampe={"temperature_cargaison": "base"})],
        [{"famille": "chaine_froid", "niveau_max": "WARNING", "appel": "aucun"}], domaines=("logistique", "finance"),
        mission={"type_cargaison": "refrigeree", "valeur_marchandise_mad": 160000, "temp_cargaison_max_c": 4.0},
        fenetre=(0.03, 0.85))
    add("froid__panne_groupe_froid", "Panne batterie et rupture de la chaîne du froid",
        "La batterie s'effondre, le groupe frigorifique s'arrête, la cargaison dérive : e-mail puis appel différé.",
        [P("normal", 3, normal=True), P("décharge", 8, rampe={"etat_batterie": 18.0}),
         P("critique", 6, rampe={"etat_batterie": 8.0, "temperature_cargaison": 6.0}),
         P("groupe froid arrêté", 24, rampe={"etat_batterie": 8.0, "temperature_cargaison": 11.0}),
         P("dépannage", 6, rampe={"etat_batterie": "base", "temperature_cargaison": "base"})],
        [{"famille": "batterie", "niveau_max": "CRITIQUE", "appel": "differe"},
         {"famille": "chaine_froid", "niveau_max": "CRITIQUE", "appel": "differe"}],
        domaines=("maintenance", "logistique", "finance"),
        mission={"type_cargaison": "refrigeree", "valeur_marchandise_mad": 160000, "temp_cargaison_max_c": 4.0},
        fenetre=(0.03, 0.80))
    add("froid__batterie_critique_refrigeree", "Batterie critique sur camion frigorifique",
        "Batterie sous 15 % avec cargaison réfrigérée : l'appel est justifié même sans dérive de température.",
        [P("normal", 3, normal=True), P("décharge", 10, rampe={"etat_batterie": 10.0}),
         P("maintien", 26, rampe={"etat_batterie": 10.0}), P("dépannage", 6, rampe={"etat_batterie": "base"})],
        [{"famille": "batterie", "niveau_max": "CRITIQUE", "appel": "differe"}], domaines=("maintenance", "logistique"),
        mission={"type_cargaison": "refrigeree", "valeur_marchandise_mad": 160000}, fenetre=(0.03, 0.85))
    return S


# ═══════════════════════════ Vérité terrain des 8 scénarios historiques (scenarios.py) ═══════════════════════════
ATTENDU_HISTORIQUE = {
    "perte_refroidissement": [{"famille": "temperature_moteur", "niveau_max": "CRITIQUE", "appel": "immediat"}],
    "descente_freins_chauffe": [{"famille": "freins", "niveau_max": "CRITIQUE", "appel": "immediat"}],
    "crevaison_lente": [{"famille": "pneus", "niveau_max": "CRITIQUE", "appel": "immediat"}],
    "surcharge_reglementaire": [{"famille": "surcharge", "niveau_max": "CRITIQUE", "appel": "aucun"}],
    "retard_livraison": [{"famille": "livraison", "niveau_max": "CRITIQUE", "appel": "differe"}],
    "fuite_carburant": [{"famille": "carburant", "niveau_max": "CRITIQUE", "appel": "differe"}],
    "detournement_vehicule": [{"famille": "securite", "niveau_max": "CRITIQUE", "appel": "immediat"}],
    "panne_batterie_chaine_froid": [{"famille": "batterie", "niveau_max": "CRITIQUE", "appel": "differe"},
                                    {"famille": "chaine_froid", "niveau_max": "CRITIQUE", "appel": "differe"}],
}
CONSEQUENCES_HISTORIQUES = {"crevaison_lente": ["livraison", "securite"], "surcharge_reglementaire": ["livraison", "temperature_moteur"]}


def generer_catalogue():
    """→ dict {nom: définition} : balayage + narratifs (≈ 50 scénarios)."""
    cat = {}
    cat.update(_balayage())
    cat.update(_narratifs())
    return cat


def completer_historiques(scenarios):
    """Ajoute attendu / conséquences / fenêtre aux 8 scénarios historiques (sans toucher à leurs phases)."""
    for nom, att in ATTENDU_HISTORIQUE.items():
        d = scenarios.get(nom)
        if not d:
            continue
        d.setdefault("attendu", att)
        d.setdefault("consequences", CONSEQUENCES_HISTORIQUES.get(nom, ["livraison"]))
        p = d.get("setup", {}).get("progress", 0.1)
        d.setdefault("fenetre", (max(0.0, p - 0.05), min(0.95, p + 0.25)))
        d.setdefault("type", "historique")
        d.setdefault("besoins", [])
    return scenarios


if __name__ == "__main__":
    c = generer_catalogue()
    print(len(c), "scénarios générés")
    for n, d in c.items():
        print(f"{n:<46} {d['attendu'][0]['famille']:<20} {d['attendu'][0]['niveau_max']:<9} {d['attendu'][0]['appel']}")
