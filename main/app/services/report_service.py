"""TruckMind v6 — Secure PDF & HTML Reporting Service."""
import html
from datetime import datetime, timezone
from pathlib import Path
from flask import current_app
from app.db import query_all, query_one
from app.errors import AppError
from app.schemas.validators import safe_resolve_in_dir


def list_reports(company_id: str, report_type: str = "", search: str = "") -> list:
    sql = """SELECT id, company_id, report_type, filename, run_id, vehicule_id, nature, size_bytes, created_at
             FROM reports_history
             WHERE (company_id = ? OR company_id IS NULL)"""
    params = [company_id]
    if report_type:
        sql += " AND report_type = ?"
        params.append(report_type)
    if search:
        sql += " AND (filename LIKE ? OR COALESCE(run_id,'') LIKE ? OR COALESCE(vehicule_id,'') LIKE ?)"
        like = f"%{search}%"
        params.extend([like, like, like])
    sql += " ORDER BY id DESC"
    return query_all(sql, params)


def resolve_report_file(filename: str) -> Path:
    """Safely resolve a report file across allowed report directories."""
    for dir_key in ("REPORTS_DIR", "GENERATED_REPORTS_DIR"):
        base: Path = current_app.config[dir_key]
        base.mkdir(parents=True, exist_ok=True)
        try:
            candidate = safe_resolve_in_dir(base, filename)
            if candidate.exists() and candidate.is_file():
                return candidate
        except AppError as exc:
            if exc.code == "PATH_TRAVERSAL_BLOCKED":
                raise
    raise AppError("Rapport introuvable.", 404, "REPORT_NOT_FOUND")


def generate_summary_pdf(company_id: str, report_type: str = "flotte") -> dict:
    """Generate a real PDF summary report from current SQLite data using reportlab."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    out_dir: Path = current_app.config["GENERATED_REPORTS_DIR"]
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_type = "".join(c for c in report_type.lower() if c.isalnum() or c == "_") or "flotte"
    filename = f"truckmind_{company_id}_{safe_type}_{ts}.pdf"
    target = safe_resolve_in_dir(out_dir, filename)

    company = query_one("SELECT name FROM companies WHERE id = ?", (company_id,))
    cname = company["name"] if company else company_id
    stats = query_one(
        """SELECT COUNT(*) AS nb_veh,
                  SUM(CASE WHEN statut_operationnel='disponible' THEN 1 ELSE 0 END) AS nb_dispo,
                  SUM(CASE WHEN statut_operationnel='en_maintenance' THEN 1 ELSE 0 END) AS nb_maint
           FROM vehicles WHERE company_id = ?""",
        (company_id,),
    ) or {}
    m_stats = query_one(
        """SELECT COUNT(*) AS total,
                  ROUND(AVG(score_predictif), 3) AS avg_score,
                  SUM(CASE WHEN score_predictif > 0.8 THEN 1 ELSE 0 END) AS critiques
           FROM maintenance WHERE company_id = ?""",
        (company_id,),
    ) or {}
    f_stats = query_one(
        """SELECT ROUND(SUM(cout_entretien_mad), 2) AS entretien,
                  ROUND(SUM(cout_carburant_total_mad), 2) AS carburant,
                  ROUND(SUM(rentabilite_nette_mad), 2) AS rentabilite
           FROM fleet_costs WHERE company_id = ?""",
        (company_id,),
    ) or {}

    c = canvas.Canvas(str(target), pagesize=A4)
    w, h = A4
    c.setTitle(f"TruckMind v6 — Rapport {safe_type} — {cname}")
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, h - 60, f"TruckMind v6 — Rapport {safe_type.upper()}")
    c.setFont("Helvetica", 11)
    c.drawString(50, h - 85, f"Entreprise : {cname} ({company_id}) — Généré le {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    c.line(50, h - 98, w - 50, h - 98)

    y = h - 135
    lines = [
        ("Flotte", ""),
        ("  Véhicules totaux", str(stats.get("nb_veh", 0))),
        ("  Véhicules disponibles", str(stats.get("nb_dispo", 0))),
        ("  Véhicules en maintenance", str(stats.get("nb_maint", 0))),
        ("", ""),
        ("Maintenance prédictive", ""),
        ("  Enregistrements maintenance", str(m_stats.get("total", 0))),
        ("  Score prédictif moyen", str(m_stats.get("avg_score", "—"))),
        ("  Alertes score > 0.80", str(m_stats.get("critiques", 0))),
        ("", ""),
        ("Finance (MAD — données base SQLite)", ""),
        ("  Coûts entretien", f"{f_stats.get('entretien', 0):,.2f} MAD"),
        ("  Coûts carburant", f"{f_stats.get('carburant', 0):,.2f} MAD"),
        ("  Rentabilité nette", f"{f_stats.get('rentabilite', 0):,.2f} MAD"),
    ]
    for label, val in lines:
        if not label and not val:
            y -= 10
            continue
        if not val:
            c.setFont("Helvetica-Bold", 12)
            c.drawString(50, y, label)
        else:
            c.setFont("Helvetica", 11)
            c.drawString(50, y, f"{label} : {val}")
        y -= 20

    c.setFont("Helvetica-Oblique", 8)
    c.drawString(50, 40, "Note : la segmentation multi-entreprises est une répartition de démonstration déterministe par véhicule.")
    c.showPage()
    c.save()

    return {
        "filename": filename,
        "report_type": safe_type,
        "company_id": company_id,
        "nature": "generated",
        "size_bytes": target.stat().st_size,
    }


def generate_trip_pdf(sim_snapshot: dict) -> dict:
    """Generate a complete Landscape A4 operational voyage PDF (Logistics + Sensors + Finance + Alerts).
    Modeled on rapport_voyage.py layout with ZERO Claude/test ratings.
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from app.services.business_config import PARAMS_IMPACT

    out_dir: Path = current_app.config["GENERATED_REPORTS_DIR"]
    out_dir.mkdir(parents=True, exist_ok=True)
    cid = sim_snapshot.get("company_id", "atlas")
    vid = sim_snapshot.get("truck_id", "V0001")
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"rapport_trajet_{cid}_{vid}_{ts}.pdf"
    target = safe_resolve_in_dir(out_dir, filename)

    NAVY = colors.HexColor("#0B2545")
    BLUE = colors.HexColor("#134074")
    AMBER = colors.HexColor("#F59E0B")
    LIGHT = colors.HexColor("#F1F5F9")
    RED = colors.HexColor("#DC2626")
    GREEN = colors.HexColor("#059669")

    doc = SimpleDocTemplate(
        str(target),
        pagesize=landscape(A4),
        leftMargin=36, rightMargin=36, topMargin=32, bottomMargin=32,
        title=f"Rapport de Voyage — {vid}",
    )
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("TMTitle", parent=styles["Heading1"], fontSize=23, textColor=colors.white, leading=27)
    s_sub = ParagraphStyle("TMSub", parent=styles["Normal"], fontSize=10.5, textColor=colors.HexColor("#CBD5E1"))
    s_h2 = ParagraphStyle("TMH2", parent=styles["Heading2"], fontSize=13.5, textColor=NAVY, spaceBefore=10, spaceAfter=6)
    s_body = ParagraphStyle("TMBody", parent=styles["Normal"], fontSize=9.2, textColor=colors.HexColor("#1E293B"))

    now_str = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
    orig = sim_snapshot.get("origine", "Tanger")
    dest = sim_snapshot.get("destination", "Casablanca")
    dist_cov = float(sim_snapshot.get("distance_covered_km") or 0)
    dist_tot = float(sim_snapshot.get("total_distance_km") or 0)
    load_t = float(sim_snapshot.get("load_tonnes") or 0)
    speed = float(sim_snapshot.get("speed_kmh") or 0)
    conso_100 = float(sim_snapshot.get("consommation_carburant") or 30.0)
    alerts = sim_snapshot.get("alerts") or []
    events = sim_snapshot.get("events") or []

    # Financial calculations based on centralized PARAMS_IMPACT [ESTIMATION]
    prix_l = float(PARAMS_IMPACT["prix_gazole_mad_l"])
    nom_conso_l = dist_tot * float(PARAMS_IMPACT["conso_l_par_km"])
    reel_conso_l = max(dist_cov, 0.0) * (conso_100 / 100.0)
    carburant_nom_mad = round(nom_conso_l * prix_l, 2)
    carburant_reel_mad = round(reel_conso_l * prix_l, 2)
    revenu_est_mad = round(dist_tot * 17.0, 2)

    inc_rows = []
    total_inc_mad = 0.0
    for a in alerts:
        fam = str(a.get("famille", ""))
        cost = 0.0
        detail = a.get("message", "")
        if fam == "moteur" and a.get("niveau") == "CRITIQUE":
            cost = float(PARAMS_IMPACT["remorquage_mad"] + PARAMS_IMPACT["reparation_moteur_mad"] * 0.15)
        elif fam == "freins":
            cost = float(PARAMS_IMPACT["remplacement_freins_mad"])
        elif fam == "pneus":
            cost = float(PARAMS_IMPACT["reparation_pneu_mad"] + PARAMS_IMPACT["remorquage_mad"])
        elif fam == "batterie":
            cost = float(PARAMS_IMPACT["remorquage_mad"] * 0.5)
        elif fam == "surcharge":
            exces = max(0.0, load_t - float(PARAMS_IMPACT["limite_legale_t"]))
            cost = round(exces * float(PARAMS_IMPACT["amende_surcharge_par_tonne_mad"]) + float(PARAMS_IMPACT["dechargement_mad"]), 2)
        elif fam == "retard_livraison":
            cost = float(PARAMS_IMPACT["penalite_retard_mad_h"])
        elif fam == "carburant":
            cost = round(max(0.0, carburant_reel_mad - carburant_nom_mad) + 1200.0, 2)
        elif fam == "chaine_froid":
            cost = 15000.0
        if cost > 0:
            total_inc_mad += cost
            inc_rows.append([str(a.get("rule_id", "—")), fam, detail, f"{cost:,.2f} MAD"])

    total_nom_mad = round(carburant_nom_mad, 2)
    total_reel_mad = round(carburant_reel_mad + total_inc_mad, 2)
    marge_est_mad = round(revenu_est_mad - total_reel_mad, 2)

    story = []

    # ── Page 1 : Couverture + Synthèse KPI ──────────────────────────
    cover = Table(
        [
            [Paragraph("<b>TRUCKMIND V6 · RAPPORT OPÉRATIONNEL DE VOYAGE</b>", s_sub)],
            [Paragraph(f"Trajet {orig} → {dest} — Véhicule {vid}", s_title)],
            [Paragraph(f"Entreprise : {cid.upper()} &nbsp;|&nbsp; Mission : {sim_snapshot.get('mission_id') or 'Simulation directe'} &nbsp;|&nbsp; Scénario : {sim_snapshot.get('scenario_label') or sim_snapshot.get('scenario_id')} &nbsp;|&nbsp; Édité le : {now_str}", s_sub)],
        ],
        colWidths=[doc.width],
    )
    cover.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("LINEBELOW", (0, 2), (-1, 2), 4, AMBER),
        ("LEFTPADDING", (0, 0), (-1, -1), 22),
        ("RIGHTPADDING", (0, 0), (-1, -1), 22),
        ("TOPPADDING", (0, 0), (-1, 0), 22),
        ("BOTTOMPADDING", (0, 2), (-1, 2), 20),
    ]))
    story.append(cover)
    story.append(Spacer(1, 18))

    story.append(Paragraph("Synthèse globale du voyage", s_h2))
    kpi_data = [
        ["Distance", "Progression", "Revenu estimé", "Coût estimé total", "Marge estimée", "Alertes"],
        [
            f"{dist_cov:.1f} / {dist_tot:.1f} km",
            f"{sim_snapshot.get('progress_percent', 0)} %",
            f"{revenu_est_mad:,.0f} MAD",
            f"{total_reel_mad:,.0f} MAD",
            f"{marge_est_mad:,.0f} MAD",
            str(len(alerts)),
        ],
    ]
    kpi_tbl = Table(kpi_data, colWidths=[doc.width / 6] * 6)
    kpi_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("BACKGROUND", (0, 1), (-1, 1), LIGHT),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, 1), 12),
        ("TEXTCOLOR", (0, 1), (-1, 1), NAVY),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BOX", (0, 0), (-1, -1), 0.8, BLUE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(kpi_tbl)
    story.append(Spacer(1, 16))
    story.append(Paragraph(
        "<b>Note méthodologique :</b> les données de télémétrie sont <i>simulées</i>. "
        "Les montants financiers en MAD sont des <i>estimations paramétrées</i> basées sur la configuration métier active "
        f"(gazole {prix_l:.2f} MAD/L, limite légale {PARAMS_IMPACT['limite_legale_t']:.0f} t).",
        s_body,
    ))

    # ── Page 2 : Logistique & Capteurs ──────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("1. Données logistiques & mission", s_h2))
    duree_est_h = round(dist_tot / max(float(PARAMS_IMPACT["vitesse_nominale_kmh"]), 1.0), 2)
    log_rows = [
        ["Paramètre logistique", "Valeur", "Paramètre logistique", "Valeur"],
        ["Origine", orig, "Destination", dest],
        ["Distance totale estimée", f"{dist_tot:.1f} km", "Distance parcourue", f"{dist_cov:.1f} km ({sim_snapshot.get('progress_percent', 0)} %)"],
        ["Durée nominale (60 km/h)", f"{duree_est_h:.2f} h", "ETA restante", f"{sim_snapshot.get('remaining_eta_h', 0)} h"],
        ["Vitesse actuelle / finale", f"{speed:.1f} km/h", "Statut trajet", str(sim_snapshot.get("journey_status", "—")).upper()],
        ["Charge transportée", f"{load_t:.1f} t (limite {PARAMS_IMPACT['limite_legale_t']:.0f} t)", "Écart d'itinéraire", f"{sim_snapshot.get('ecart_trajet_km', 0)} km"],
        ["Position simulée (lat, lon)", f"{(sim_snapshot.get('position') or {}).get('lat', '—')}, {(sim_snapshot.get('position') or {}).get('lon', '—')}", "Nb événements", str(len(events))],
    ]
    ltbl = Table(log_rows, colWidths=[165, doc.width / 2 - 165, 165, doc.width / 2 - 165])
    ltbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BOX", (0, 0), (-1, -1), 0.6, NAVY),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(ltbl)
    story.append(Spacer(1, 14))

    story.append(Paragraph("2. Relevés capteurs (données simulées)", s_h2))
    sensor_rows = [
        ["Capteur", "Valeur", "Statut", "Capteur", "Valeur", "Statut"],
        [
            "Température moteur", f"{sim_snapshot.get('temperature_moteur')} °C", "CRITIQUE" if (sim_snapshot.get('temperature_moteur') or 0) >= 105 else "NORMAL",
            "Pression pneus", f"{sim_snapshot.get('pression_pneus')} PSI", "CRITIQUE" if (sim_snapshot.get('pression_pneus') or 110) <= 75 else "NORMAL",
        ],
        [
            "Usure freins", f"{sim_snapshot.get('freins_usure_percent')} %", "CRITIQUE" if (sim_snapshot.get('freins_usure_percent') or 0) >= 85 else "NORMAL",
            "État batterie", f"{sim_snapshot.get('etat_batterie')} %", "CRITIQUE" if (sim_snapshot.get('etat_batterie') or 100) <= 15 else "NORMAL",
        ],
        [
            "Vibrations", f"{sim_snapshot.get('niveaux_vibration')} mm/s", "CRITIQUE" if (sim_snapshot.get('niveaux_vibration') or 0) >= 12 else "NORMAL",
            "Consommation", f"{conso_100:.2f} L/100km", "CRITIQUE" if conso_100 >= 45 else "NORMAL",
        ],
        [
            "Température cargaison", f"{sim_snapshot.get('temperature_cargaison')} °C", "ALERTE" if (sim_snapshot.get('temperature_cargaison') or 0) > 4 else "NORMAL",
            "Qualité huile", f"{sim_snapshot.get('qualite_huile')} %", "NORMAL",
        ],
    ]
    stbl = Table(sensor_rows, colWidths=[150, 105, 75, 150, 105, 75])
    stbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BOX", (0, 0), (-1, -1), 0.6, BLUE),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(stbl)

    # ── Page 3 : Bilan Financier (MAD) ──────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph("3. Bilan financier estimé (MAD — nominal vs réel)", s_h2))
    fin_rows = [
        ["Poste financier", "Nominal estimé", "Réel / Simulé estimé", "Écart"],
        ["Carburant", f"{carburant_nom_mad:,.2f} MAD", f"{carburant_reel_mad:,.2f} MAD", f"{carburant_reel_mad - carburant_nom_mad:+,.2f} MAD"],
        ["Incidents & pénalités", "0.00 MAD", f"{total_inc_mad:,.2f} MAD", f"{total_inc_mad:+,.2f} MAD"],
        ["TOTAL COÛTS", f"{total_nom_mad:,.2f} MAD", f"{total_reel_mad:,.2f} MAD", f"{total_reel_mad - total_nom_mad:+,.2f} MAD"],
        ["Revenu estimé du trajet", f"{revenu_est_mad:,.2f} MAD", f"{revenu_est_mad:,.2f} MAD", "0.00 MAD"],
        ["MARGE NETTE ESTIMÉE", f"{revenu_est_mad - total_nom_mad:,.2f} MAD", f"{marge_est_mad:,.2f} MAD", f"{-total_inc_mad - (carburant_reel_mad - carburant_nom_mad):+,.2f} MAD"],
    ]
    ftbl = Table(fin_rows, colWidths=[220, 145, 165, 145])
    ftbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, LIGHT]),
        ("BACKGROUND", (0, 3), (-1, 3), colors.HexColor("#FEF3C7")),
        ("BACKGROUND", (0, 5), (-1, 5), colors.HexColor("#D1FAE5") if marge_est_mad >= 0 else colors.HexColor("#FEE2E2")),
        ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold"),
        ("FONTNAME", (0, 5), (-1, 5), "Helvetica-Bold"),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BOX", (0, 0), (-1, -1), 0.7, NAVY),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(ftbl)
    story.append(Spacer(1, 14))

    story.append(Paragraph("Détail des impacts financiers liés aux incidents", s_h2))
    if inc_rows:
        itbl = Table([["Règle", "Famille", "Description", "Coût estimé"]] + inc_rows, colWidths=[85, 110, doc.width - 315, 120])
        itbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), BLUE),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("BOX", (0, 0), (-1, -1), 0.6, BLUE),
            ("ALIGN", (3, 1), (3, -1), "RIGHT"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.8),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(itbl)
    else:
        story.append(Paragraph("Aucun coût d'incident détecté sur ce trajet.", s_body))

    # ── Page 4 : Alertes & Chronologie ──────────────────────────────
    story.append(PageBreak())
    story.append(Paragraph(f"4. Alertes détectées ({len(alerts)})", s_h2))
    if alerts:
        al_rows = [["Règle", "Famille", "Niveau", "Description"]] + [
            [str(a.get("rule_id", "—")), str(a.get("famille", "—")), str(a.get("niveau", "—")), str(a.get("message", "—"))]
            for a in alerts
        ]
        atbl = Table(al_rows, colWidths=[95, 110, 85, doc.width - 290])
        atbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), RED),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("BOX", (0, 0), (-1, -1), 0.6, RED),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(atbl)
    else:
        story.append(Paragraph("Aucune alerte déclenchée durant ce trajet.", s_body))

    story.append(Spacer(1, 14))
    story.append(Paragraph(f"5. Chronologie des événements ({len(events)})", s_h2))
    ev_rows = [["Horodatage (UTC)", "Type", "Niveau", "Détail"]] + [
        [str(e.get("timestamp", ""))[:19], str(e.get("type", "—")), str(e.get("level", "INFO")), str(e.get("message", "—"))]
        for e in events[-20:]
    ]
    etbl = Table(ev_rows, colWidths=[130, 120, 75, doc.width - 325])
    etbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), GREEN),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BOX", (0, 0), (-1, -1), 0.6, GREEN),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(etbl)
    story.append(Spacer(1, 12))
    story.append(Paragraph("<font color='#64748B' size='8'>TruckMind v6 — Rapport opérationnel automatique (Logistique, Capteurs, Finance MAD, Alertes).</font>", s_body))

    doc.build(story)
    return {
        "filename": filename,
        "report_type": "trajet_pdf",
        "company_id": cid,
        "vehicule_id": vid,
        "nature": "generated",
        "size_bytes": target.stat().st_size,
    }


def generate_html_trip_report(notifications: list, company_id: str) -> str:
    """Backwards-compatible HTML trip report for /api/report."""
    rows_html = ""
    for n in notifications:
        rows_html += (
            f"<tr><td>{html.escape(str(n.get('created_at','')))}</td>"
            f"<td>{html.escape(str(n.get('niveau','')))}</td>"
            f"<td>{html.escape(str(n.get('titre','')))}</td>"
            f"<td>{html.escape(str(n.get('message','')))}</td></tr>"
        )
    if not rows_html:
        rows_html = "<tr><td colspan='4'>Aucune notification enregistrée.</td></tr>"
    return (
        "<!DOCTYPE html><html lang='fr'><head><meta charset='UTF-8'><title>Rapport TruckMind</title>"
        "<style>body{background:#0A1722;color:#F8FAFC;font-family:sans-serif;padding:24px}"
        "table{width:100%;border-collapse:collapse;margin-top:16px}"
        "th,td{border:1px solid #24364A;padding:10px;text-align:left}th{background:#14293C}</style></head>"
        f"<body><h1>Rapport Notifications — {html.escape(company_id)}</h1>"
        f"<table><thead><tr><th>Date</th><th>Niveau</th><th>Titre</th><th>Message</th></tr></thead>"
        f"<tbody>{rows_html}</tbody></table></body></html>"
    )
