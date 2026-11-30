"""
impact.py — Calcul de l'impact logistique et financier d'une alerte.

Rien n'est inventé par le LLM : les chiffres viennent d'ici (paramètres config_metier.PARAMS_IMPACT,
à remplacer par SQLite en Phase 1). Ce sont des ESTIMATIONS.
"""


def _f(n):
    """Montant lisible : 85 000"""
    return f"{n:,.0f}".replace(",", " ")


def _res(retard_min, cout, exposition, details):
    return {"retard_estime_min": round(retard_min), "cout_estime_mad": round(cout),
            "exposition_max_mad": round(exposition or 0), "details": details}


def _retard_effectif(retard_min, marge):
    """Seul le retard qui dépasse la marge restante est pénalisé."""
    return max(0.0, retard_min - max(0.0, marge))


def _penalite(retard_min, ctx, m):
    re = _retard_effectif(retard_min, ctx["marge_livraison_min"])
    return re, re / 60.0 * m["penalite_retard_mad_h"]


def moteur(ctx, m, P, ex):
    re, pen = _penalite(P["retard_immobilisation_moteur_min"], ctx, m)
    return _res(P["retard_immobilisation_moteur_min"], P["remorquage_mad"] + pen, P["reparation_moteur_mad"], [
        f"Immobilisation estimée à {P['retard_immobilisation_moteur_min']} min (dépannage / remorquage)",
        f"Retard effectif sur la livraison : {re:.0f} min (marge actuelle : {ctx['marge_livraison_min']:.0f} min)",
        f"Une panne moteur non évitée peut coûter jusqu'à {_f(P['reparation_moteur_mad'])} MAD de réparation"])


def freins(ctx, m, P, ex):
    re, pen = _penalite(P["retard_freins_min"], ctx, m)
    return _res(P["retard_freins_min"], P["remplacement_freins_mad"] + pen, P["remplacement_freins_mad"], [
        f"Remplacement du système de freinage estimé à {_f(P['remplacement_freins_mad'])} MAD",
        f"Arrêt estimé à {P['retard_freins_min']} min, retard effectif : {re:.0f} min",
        "Risque d'accident en cas de poursuite de la descente (non chiffré)"])


def pneu(ctx, m, P, ex):
    re, pen = _penalite(P["retard_crevaison_min"], ctx, m)
    remorq = P["remorquage_mad"] if ctx["pression_pneus"] < 50 else 0
    return _res(P["retard_crevaison_min"], P["reparation_pneu_mad"] + remorq + pen, P["reparation_pneu_mad"], [
        f"Remplacement du pneu estimé à {_f(P['reparation_pneu_mad'])} MAD" + (f", remorquage {_f(remorq)} MAD" if remorq else ""),
        f"Arrêt estimé à {P['retard_crevaison_min']} min, retard effectif : {re:.0f} min"])


def batterie(ctx, m, P, ex):
    re, pen = _penalite(P["retard_batterie_min"], ctx, m)
    expo = m["valeur_marchandise_mad"] if m["type_cargaison"] == "refrigeree" else 0
    d = [f"Risque de panne de démarrage : dépannage estimé à {_f(P['remorquage_mad'])} MAD, retard effectif {re:.0f} min"]
    if expo:
        d.append(f"Cargaison réfrigérée exposée : {_f(expo)} MAD de marchandise")
    return _res(P["retard_batterie_min"], P["remorquage_mad"] + pen, expo, d)


def surcharge(ctx, m, P, ex):
    exces = max(0.0, ctx["charge_t"] - ctx["limite_legale_t"])
    amende = exces * P["amende_surcharge_par_tonne_mad"]
    immob = P["immobilisation_mad_h"] * P["retard_surcharge_min"] / 60.0
    re, pen = _penalite(P["retard_surcharge_min"], ctx, m)
    return _res(P["retard_surcharge_min"], amende + immob + P["dechargement_mad"] + pen, amende + immob, [
        f"Excédent : {exces:.1f} t au-dessus de la limite légale de {ctx['limite_legale_t']:.0f} t",
        f"Amende estimée : {_f(amende)} MAD ; immobilisation estimée {P['retard_surcharge_min']} min ({_f(immob)} MAD)",
        f"Déchargement de l'excédent : {_f(P['dechargement_mad'])} MAD ; retard effectif : {re:.0f} min"])


def retard_livraison(ctx, m, P, ex):
    retard = max(0.0, -ctx["marge_livraison_min"])
    cout = retard / 60.0 * m["penalite_retard_mad_h"]
    d = [f"Retard estimé sur l'heure limite : {retard:.0f} min",
         f"Pénalité estimée : {_f(cout)} MAD (taux : {_f(m['penalite_retard_mad_h'])} MAD par heure)"]
    if m["client_strategique"]:
        d.append(f"Client stratégique : {m['client']}")
    return _res(retard, cout, 0, d)


def froid(ctx, m, P, ex):
    duree = ex.get("duree_min", 0.0)
    part = min(1.0, duree / P["froid_perte_totale_apres_min"])
    expo = m["valeur_marchandise_mad"]
    return _res(0, expo * part, expo, [
        f"Cargaison réfrigérée au-dessus de {m['temp_cargaison_max_c']:.0f} °C depuis {duree:.0f} min",
        f"Marchandise exposée : {_f(expo)} MAD ; perte totale supposée après {P['froid_perte_totale_apres_min']} min hors plage",
        f"Perte estimée à ce stade : {_f(expo * part)} MAD"])


def carburant(ctx, m, P, ex):
    litres = ex.get("perte_carburant_total_l", 0.0)
    cout = litres * P["prix_gazole_mad_l"]
    return _res(0, cout, cout, [
        f"Perte cumulée estimée : {litres:.0f} L de gazole, soit {_f(cout)} MAD (à {P['prix_gazole_mad_l']} MAD/L)",
        f"Niveau restant du réservoir : {ctx['fuel_l']:.0f} L"])


def securite(ctx, m, P, ex):
    re, pen = _penalite(P["retard_securite_min"], ctx, m)
    return _res(P["retard_securite_min"], pen, m["valeur_marchandise_mad"], [
        f"Marchandise exposée : {_f(m['valeur_marchandise_mad'])} MAD",
        f"Immobilisation estimée {P['retard_securite_min']} min, retard effectif : {re:.0f} min"])


_FONCTIONS = {"moteur": moteur, "freins": freins, "pneu": pneu, "batterie": batterie, "surcharge": surcharge,
              "retard_livraison": retard_livraison, "froid": froid, "carburant": carburant, "securite": securite}


def calculer(nom, ctx, payload, params, extra):
    f = _FONCTIONS.get(nom)
    if f is None:
        return _res(0, 0, 0, [])
    return f(ctx, payload["mission"], params, extra)
