"""rapport_voyage.py — Rapport PDF par voyage (run)."""
import os
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak

import catalogue
import config_metier

BLEU = colors.HexColor("#1f4e79")
BLEU_CLAIR = colors.HexColor("#d6e4f0")
ROUGE_CLAIR = colors.HexColor("#ffe0e0")
ORANGE_CLAIR = colors.HexColor("#fff4e0")

FAMILLE_LABEL = {
    "moteur": "Température moteur", "freins": "Freins", "pneus": "Pression pneus",
    "batterie": "Batterie", "surcharge": "Surcharge", "retard_livraison": "Retard livraison",
    "froid": "Chaîne du froid", "carburant": "Carburant", "securite": "Sécurité",
}
REGLES_FAMILLE = {
    "R-TEMP": "moteur", "R-LIV": "retard_livraison", "R-SURC": "surcharge",
    "R-PNEU": "pneus", "R-SEC": "securite", "R-FREIN": "freins",
    "R-BAT": "batterie", "R-FROID": "froid", "R-CARB": "carburant",
}

def _get(d, *keys, default="—"):
    if not isinstance(d, dict): return default
    for k in keys:
        if k in d and d[k] is not None: return d[k]
    return default

def _famille(regle):
    if not regle or not isinstance(regle, str): return None
    p = regle.split("-")
    if len(p) < 2: return None
    return REGLES_FAMILLE.get(p[0] + "-" + p[1])

def _styles():
    s = getSampleStyleSheet()
    s.add(ParagraphStyle(name="Titre", parent=s["Title"], fontSize=20, textColor=BLEU, spaceAfter=0.6*cm))
    s.add(ParagraphStyle(name="H2R", parent=s["Heading2"], fontSize=13, textColor=BLEU, spaceBefore=0.4*cm, spaceAfter=0.2*cm))
    s.add(ParagraphStyle(name="Cell", parent=s["Normal"], fontSize=8, leading=10))
    s.add(ParagraphStyle(name="Small", parent=s["Normal"], fontSize=7, leading=9, textColor=colors.grey))
    return s

def _mission_du_run(run, cat, resultat=None):
    scen_nom = None
    plan = run.get("plan")
    if isinstance(plan, dict):
        elements = plan.get("elements") or []
        if elements and isinstance(elements[0], dict):
            scen_nom = elements[0].get("scenario")
    elif isinstance(plan, list) and plan:
        item = plan[0]
        if isinstance(item, (list, tuple)) and item: scen_nom = item[0]
        elif isinstance(item, str): scen_nom = item
    if not scen_nom and resultat:
        ordre = run.get("ordre")
        if isinstance(ordre, list) and ordre and isinstance(ordre[0], str):
            for s in (resultat.get("scenarios") or []):
                if isinstance(s, dict) and s.get("id") == ordre[0]:
                    scen_nom = s.get("scenario"); break
    scen = cat.get(scen_nom, {}) if scen_nom else {}
    if not isinstance(scen, dict): scen = {}
    setup = scen.get("setup", {}) or {}
    debut = datetime.now()
    ds = run.get("debut_simule") or run.get("debut")
    if ds:
        try: debut = datetime.fromisoformat(str(ds).replace("Z", "+00:00"))
        except (ValueError, TypeError): pass
    mission = config_metier.nouvelle_mission(debut)
    if isinstance(plan, dict) and plan.get("total_km"):
        mission.setdefault("itineraire", {})
        mission["itineraire"]["distance_km"] = plan["total_km"]
    for k, v in (setup.get("mission") or {}).items(): mission[k] = v
    if "load_tonnes" in setup: mission["load_tonnes"] = setup["load_tonnes"]
    mission["_scen_label"] = scen.get("label", scen_nom or "—")
    mission["_scen_desc"] = scen.get("description", "")
    return mission

def _alertes(run):
    result = {}
    for d in run.get("decisions", []) or []:
        aid = _get(d, "alerte_id", "alerte")
        if not aid or aid == "—": continue
        if aid not in result:
            result[aid] = {"id": aid, "famille": None, "niv_max": "AUCUN", "decisions": []}
        a = result[aid]
        a["decisions"].append(d)
        fam = _famille(_get(d, "regle_detection", "det"))
        if fam and not a["famille"]: a["famille"] = fam
        niv = _get(d, "niveau", "niv")
        order = {"AUCUN": 0, "INFO": 1, "WARNING": 2, "CRITIQUE": 3}
        if order.get(niv, 0) > order.get(a["niv_max"], 0): a["niv_max"] = niv
    return result

def _financier(run, mission, alertes):
    P = config_metier.PARAMS_IMPACT
    lignes, total = [], 0.0
    for a in alertes.values():
        fam, niv = a["famille"], a["niv_max"]
        if not fam or niv == "AUCUN": continue
        if fam == "moteur": c = P["remorquage_mad"] + P["reparation_moteur_mad"] * 0.1; label = "Réparation moteur (estimation)"
        elif fam == "freins": c = P["remplacement_freins_mad"]; label = "Remplacement freins"
        elif fam == "pneus": c = P["reparation_pneu_mad"] + (P["remorquage_mad"] if niv == "CRITIQUE" else 0); label = "Réparation pneu"
        elif fam == "batterie": c = P["remorquage_mad"]; label = "Dépannage batterie"
        elif fam == "surcharge":
            exces = max(0, (mission.get("load_tonnes") or 0) - mission.get("limite_legale_t", 36))
            c = exces * P["amende_surcharge_par_tonne_mad"] + P["dechargement_mad"]
            label = f"Amende + déchargement ({exces:.1f} t excès)"
        elif fam == "retard_livraison": c = 30/60 * mission.get("penalite_retard_mad_h", 1500); label = "Pénalité retard (estimation 30 min)"
        elif fam == "froid": c = mission.get("valeur_marchandise_mad", 0) * (0.3 if niv == "WARNING" else 0.8); label = "Perte chaîne du froid"
        elif fam == "carburant": c = 50 * P["prix_gazole_mad_l"]; label = "Perte carburant (estimation 50 L)"
        elif fam == "securite": c = 0; label = "Sécurité (pas de coût direct)"
        else: continue
        lignes.append({"poste": FAMILLE_LABEL.get(fam, fam), "detail": label, "cout": c}); total += c
    dist = mission.get("itineraire", {}).get("distance_km", 60)
    c_gaz = dist * 0.30 * P["prix_gazole_mad_l"]
    lignes.append({"poste": "Carburant voyage", "detail": f"{dist:.0f} km × 30 L/100km", "cout": c_gaz}); total += c_gaz
    return lignes, total

def _metriques(run):
    decisions = run.get("decisions", []) or []
    alertes = {_get(d, "alerte_id", "alerte") for d in decisions if _get(d, "alerte_id", "alerte") != "—"}
    actions = sum(1 for d in decisions if _get(d, "action") in ("EMAIL","CALL","EMAIL_THEN_CALL","CALL_THEN_EMAIL","RETRY_CALL"))
    emails = sum(1 for d in decisions for a in (d.get("actions_executees") or []) if _get(a, "canal") == "email")
    appels = sum(1 for d in decisions for a in (d.get("actions_executees") or []) if _get(a, "canal") == "appel")
    steps = run.get("steps", 0) or 0
    return {"n_alertes": len(alertes), "n_actions": actions, "n_emails": emails,
            "n_appels": appels, "n_reponses": len(run.get("reponses") or []),
            "steps": steps, "duree_min": steps * 0.5}

def generer_pdf_voyage(resultat, run_id, chemin_pdf, evaluation=None):
    run = next((r for r in (resultat.get("runs") or []) if _get(r, "run_id", "run") == run_id), None)
    if not run: raise ValueError(f"Run introuvable : {run_id}")
    cat = catalogue.generer_catalogue()
    mission = _mission_du_run(run, cat)
    alertes = _alertes(run)
    fin_lignes, fin_total = _financier(run, mission, alertes)
    met = _metriques(run)
    S = _styles()

    doc = SimpleDocTemplate(chemin_pdf, pagesize=A4, leftMargin=2*cm, rightMargin=2*cm, topMargin=2*cm, bottomMargin=2*cm)
    story = []

    # COUVERTURE
    story.append(Paragraph("TruckMind — Rapport de Voyage", S["Titre"]))
    story.append(Spacer(1, 0.8*cm))
    ds = run.get("debut_simule"); date_str = "—"
    if ds:
        try: date_str = datetime.fromisoformat(str(ds).replace("Z", "+00:00")).strftime("%d/%m/%Y %H:%M")
        except: date_str = str(ds)[:16]
    itin = mission.get("itineraire", {})
    cover = [["Référence", run_id], ["Date simulée", date_str],
             ["Scénario", mission.get("_scen_label", "—")], ["Véhicule", "Volvo FH 001"],
             ["Conducteur", mission.get("chauffeur", "—")], ["Client", mission.get("client", "—")],
             ["Trajet", f"{itin.get('origine','?')} → {itin.get('destination','?')}"]]
    t = Table(cover, colWidths=[4*cm, 10*cm])
    t.setStyle(TableStyle([("BACKGROUND", (0,0), (0,-1), BLEU_CLAIR), ("FONTNAME", (0,0), (0,-1), "Helvetica-Bold"),
                           ("FONTSIZE", (0,0), (-1,-1), 10), ("PADDING", (0,0), (-1,-1), 6),
                           ("GRID", (0,0), (-1,-1), 0.3, colors.grey)]))
    story.append(t)
    if mission.get("_scen_desc"):
        story.append(Spacer(1, 0.5*cm)); story.append(Paragraph(f"<i>{mission['_scen_desc']}</i>", S["Small"]))

    # INFORMATIONS
    story.append(PageBreak()); story.append(Paragraph("1. Informations du voyage", S["H2R"]))
    info = [["Itinéraire", f"{itin.get('origine','—')} → {itin.get('destination','—')}"],
            ["Distance", f"{itin.get('distance_km','—')} km"],
            ["Durée simulée", f"{met['duree_min']:.1f} min ({met['steps']} steps)"],
            ["Type de cargaison", mission.get("type_cargaison", "—")],
            ["Poids chargé", f"{mission.get('load_tonnes','—')} t" if mission.get("load_tonnes") else "—"],
            ["Valeur marchandise", f"{mission.get('valeur_marchandise_mad',0):,.0f} MAD".replace(",", " ")],
            ["Client stratégique", "Oui" if mission.get("client_strategique") else "Non"]]
    t = Table(info, colWidths=[5*cm, 9*cm])
    t.setStyle(TableStyle([("BACKGROUND", (0,0), (0,-1), BLEU_CLAIR), ("FONTNAME", (0,0), (0,-1), "Helvetica-Bold"),
                           ("FONTSIZE", (0,0), (-1,-1), 9), ("PADDING", (0,0), (-1,-1), 4),
                           ("GRID", (0,0), (-1,-1), 0.3, colors.grey)]))
    story.append(t)

    # CHRONOLOGIE
    story.append(PageBreak()); story.append(Paragraph("2. Chronologie des événements", S["H2R"]))
    if run.get("decisions"):
        data = [["Heure", "Alerte", "Événement", "Niveau", "Action", "Règle"]]
        styles_rows = [("BACKGROUND", (0,0), (-1,0), BLEU), ("TEXTCOLOR", (0,0), (-1,0), colors.white),
                       ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"), ("FONTSIZE", (0,0), (-1,-1), 7),
                       ("PADDING", (0,0), (-1,-1), 3), ("GRID", (0,0), (-1,-1), 0.3, colors.grey)]
        for i, d in enumerate(run["decisions"], start=1):
            ts = _get(d, "timestamp", "t")
            h = str(ts)[-8:-3] if isinstance(ts, str) and len(str(ts)) >= 8 else "—"
            rule = d.get("regles", {}); gagnante = rule.get("gagnante", "—") if isinstance(rule, dict) else "—"
            data.append([h, _get(d, "alerte_id", "alerte"), _get(d, "evenement", "ev"),
                         _get(d, "niveau", "niv"), _get(d, "action"), gagnante])
            niv = _get(d, "niveau", "niv")
            if niv == "CRITIQUE": styles_rows.append(("BACKGROUND", (0,i), (-1,i), ROUGE_CLAIR))
            elif niv == "WARNING": styles_rows.append(("BACKGROUND", (0,i), (-1,i), ORANGE_CLAIR))
        t = Table(data, colWidths=[1.3*cm, 2.2*cm, 2.2*cm, 2*cm, 3.5*cm, 2.3*cm])
        t.setStyle(TableStyle(styles_rows)); story.append(t)
    else: story.append(Paragraph("Aucune décision enregistrée.", S["Cell"]))

    # ALERTES
    if alertes:
        story.append(PageBreak()); story.append(Paragraph("3. Alertes détectées", S["H2R"]))
        data = [["ID", "Famille", "Niveau max", "Nb décisions", "Événements"]]
        for a in alertes.values():
            evs = " → ".join(_get(d, "evenement", "ev") for d in a["decisions"])
            data.append([a["id"], FAMILLE_LABEL.get(a["famille"], a["famille"] or "—"), a["niv_max"], str(len(a["decisions"])), evs])
        t = Table(data, colWidths=[2*cm, 4*cm, 2.5*cm, 2*cm, 4*cm])
        t.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), BLEU), ("TEXTCOLOR", (0,0), (-1,0), colors.white),
                               ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"), ("FONTSIZE", (0,0), (-1,-1), 8),
                               ("PADDING", (0,0), (-1,-1), 3), ("GRID", (0,0), (-1,-1), 0.3, colors.grey)]))
        story.append(t)

    # FINANCIER
    story.append(PageBreak()); story.append(Paragraph("4. Bilan financier estimé", S["H2R"]))
    data = [["Poste", "Détail", "Coût (MAD)"]]
    for l in fin_lignes: data.append([l["poste"], l["detail"], f"{l['cout']:,.0f}".replace(",", " ")])
    data.append(["", "TOTAL ESTIMÉ", f"{fin_total:,.0f}".replace(",", " ")])
    t = Table(data, colWidths=[4*cm, 7.5*cm, 3*cm])
    t.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), BLEU), ("TEXTCOLOR", (0,0), (-1,0), colors.white),
                           ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"), ("FONTSIZE", (0,0), (-1,-1), 9),
                           ("PADDING", (0,0), (-1,-1), 4), ("GRID", (0,0), (-1,-1), 0.3, colors.grey),
                           ("BACKGROUND", (0,-1), (-1,-1), BLEU_CLAIR), ("FONTNAME", (0,-1), (-1,-1), "Helvetica-Bold"),
                           ("ALIGN", (2,0), (2,-1), "RIGHT")]))
    story.append(t); story.append(Spacer(1, 0.4*cm))
    story.append(Paragraph("Estimations basées sur config_metier.PARAMS_IMPACT (valeurs hypothétiques, à ajuster en Phase 1).", S["Small"]))

    # KPIs + Évaluation
    story.append(PageBreak()); story.append(Paragraph("5. Indicateurs logistiques", S["H2R"]))
    kpi = [["Indicateur", "Valeur"], ["Alertes détectées", str(met["n_alertes"])],
           ["Décisions d'action", str(met["n_actions"])], ["Emails envoyés", str(met["n_emails"])],
           ["Appels passés", str(met["n_appels"])], ["Réponses reçues", str(met["n_reponses"])],
           ["Durée simulée", f"{met['duree_min']:.1f} min"]]
    t = Table(kpi, colWidths=[8*cm, 6*cm])
    t.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), BLEU), ("TEXTCOLOR", (0,0), (-1,0), colors.white),
                           ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"), ("FONTSIZE", (0,0), (-1,-1), 9),
                           ("PADDING", (0,0), (-1,-1), 4), ("GRID", (0,0), (-1,-1), 0.3, colors.grey)]))
    story.append(t)
    if evaluation:
        story.append(Spacer(1, 0.5*cm)); story.append(Paragraph("6. Évaluation Claude", S["H2R"]))
        ind = evaluation.get("indicateurs", {})
        data = [["Score global", f"{evaluation.get('score_global','—')}/10"],
                ["Qualité", f"{ind.get('quality','—')}/10"], ["Timing", f"{ind.get('timing','—')}/10"],
                ["Séquençage", f"{ind.get('sequencing','—')}/10"], ["Mémoire", f"{ind.get('memory_usage','—')}/10"]]
        t = Table(data, colWidths=[6*cm, 4*cm])
        t.setStyle(TableStyle([("BACKGROUND", (0,0), (0,-1), BLEU_CLAIR), ("FONTNAME", (0,0), (0,-1), "Helvetica-Bold"),
                               ("FONTSIZE", (0,0), (-1,-1), 9), ("PADDING", (0,0), (-1,-1), 4),
                               ("GRID", (0,0), (-1,-1), 0.3, colors.grey)]))
        story.append(t)
        if evaluation.get("resume"):
            story.append(Spacer(1, 0.3*cm)); story.append(Paragraph("<b>Résumé :</b>", S["Cell"]))
            story.append(Paragraph(evaluation["resume"], S["Small"]))
    doc.build(story)
    return chemin_pdf

def generer_rapports(resultat, dossier_sortie, evaluation=None):
    """Génère un PDF par run."""
    os.makedirs(dossier_sortie, exist_ok=True)
    chemins = []
    for run in resultat.get("runs") or []:
        rid = _get(run, "run_id", "run")
        chemin = os.path.join(dossier_sortie, f"rapport_{rid}.pdf")
        try:
            generer_pdf_voyage(resultat, rid, chemin, evaluation=evaluation)
            chemins.append(chemin); print(f"OK  {rid} -> {chemin}")
        except Exception as e:
            print(f"ERR {rid} : {e}")
    return chemins