"""
rapport_voyage.py — Rapport PDF par voyage (un PDF par run), A4 PAYSAGE.  (v5.1.1)

    generer_pdf_voyage(resultat, run_id, chemin_pdf, evaluation=None)   → chemin_pdf
    generer_rapports(resultat, dossier_sortie, evaluation=None)         → liste des chemins

Règle de ce module : AUCUNE donnée inventée. Ce qui n'existe pas dans resultats.json / config_metier / catalogue
s'affiche « — ». D'où viennent les données :
  • resultats.json : run (début, steps, plan, décisions, mémoire par alerte, réponses, stats), textes envoyés,
    et `evenements_textes` (capteur, valeur, seuil, contexte, impact chiffré) POUR LES ALERTES QUI ONT EU UN TEXTE seulement ;
  • config_metier : contacts (CONTACTS, lus du .env), limite légale, vitesse nominale, noms de ville, PARAMS_IMPACT ;
  • catalogue : libellé / description du scénario, température max de la cargaison (scénarios réfrigérés).
Pages : 1 couverture · 2 synthèse · 3 informations · 4 chronologie · 5 alertes détaillées (1 à 3 pages) ·
        6 bilan financier · 7 indicateurs + graphiques · 8 évaluation Claude (page présente même si non fournie).
"""
import os
from collections import Counter
from datetime import datetime, timedelta
from xml.sax.saxutils import escape

import reportlab
from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as _canvas
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

import catalogue
import config_metier

try:                                   # libellés lisibles des capteurs et seuil chiffré (v5.1) ; repli si absent
    import notif_llm
except ImportError:                    # pragma: no cover
    notif_llm = None

# ───────────────────────── Couleurs ─────────────────────────
BLEU = colors.HexColor("#1f4e79")
BLEU_CLAIR = colors.HexColor("#d6e4f0")
GRIS_CLAIR = colors.HexColor("#f0f0f0")
GRIS = colors.HexColor("#666666")
FOND_NIVEAU = {"CRITIQUE": colors.HexColor("#ffe0e0"), "WARNING": colors.HexColor("#fff4e0"),
               "INFO": colors.HexColor("#e0f0e0")}
MARQUEUR_NIVEAU = {"CRITIQUE": colors.HexColor("#c0392b"), "WARNING": colors.HexColor("#e67e22"),
                   "INFO": colors.HexColor("#2e86c1")}
VERT, JAUNE, ROUGE, NEUTRE = (colors.HexColor("#2e8b57"), colors.HexColor("#d9a400"),
                              colors.HexColor("#c0392b"), colors.HexColor("#7f8c8d"))
ORDRE_NIVEAU = {"AUCUN": 0, "INFO": 1, "WARNING": 2, "CRITIQUE": 3}

# ───────────────────────── Polices (Vera, livrée avec reportlab : pas de fichier à ajouter) ─────────────────────────
F, FB, FI = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"
_GLYPHES = None                         # None = Helvetica (WinAnsi) → on filtre plus strictement


def _init_polices():
    global F, FB, FI, _GLYPHES
    d = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
    try:
        for nom, fic in (("TM-Sans", "Vera.ttf"), ("TM-Sans-Bold", "VeraBd.ttf"),
                         ("TM-Sans-Italic", "VeraIt.ttf"), ("TM-Sans-BoldItalic", "VeraBI.ttf")):
            if nom not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(nom, os.path.join(d, fic)))
        pdfmetrics.registerFontFamily("TM-Sans", normal="TM-Sans", bold="TM-Sans-Bold",
                                      italic="TM-Sans-Italic", boldItalic="TM-Sans-BoldItalic")
        F, FB, FI = "TM-Sans", "TM-Sans-Bold", "TM-Sans-Italic"
        _GLYPHES = set(pdfmetrics.getFont("TM-Sans").face.charToGlyph)
    except Exception:                   # noqa: BLE001 — Vera absente : on reste sur Helvetica
        F, FB, FI, _GLYPHES = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", None


_init_polices()
_REMPLACE = {"→": " › ", "←": " ‹ ", "≈": "~", "\u202f": " ", "\u2009": " ", "\u200b": "", "✓": "OK", "✗": "X",
             "⚠": "!", "✉": "E", "☎": "C", "⏸": "W", "✕": "N", "●": "•", "■": "•", "▲": "^", "–": "-", "…": "..."}


def _s(x):
    """Texte sûr pour la police : remplace/retire les caractères que la police ne sait pas dessiner."""
    t = "" if x is None else str(x)
    out = []
    for ch in t:
        if ch in ("\n", "\r", "\t"):
            out.append(" ")
            continue
        if _GLYPHES is not None:
            ok = ord(ch) in _GLYPHES
        else:
            ok = ord(ch) < 256 or ch in "—’“”•"
        if ok:
            out.append(ch)
        elif ch in _REMPLACE:
            out.append(_REMPLACE[ch])
    return "".join(out)


def _e(x):
    return escape(_s(x))


# ───────────────────────── Libellés ─────────────────────────
FAMILLE_LABEL = {
    "temperature_moteur": "Température moteur", "freins": "Freins", "pneus": "Pression des pneus",
    "batterie": "Batterie", "chaine_froid": "Chaîne du froid", "livraison": "Délai de livraison",
    "surcharge": "Surcharge", "carburant": "Carburant", "securite": "Sécurité", "vibrations": "Vibrations",
    "usure_freins": "Usure des freins", "correlation": "Corrélation d'alertes", "recidive": "Récidive",
}
CATEGORIE_COUT = {                       # famille de l'alerte → poste du tableau « Nominal vs Réel »
    "temperature_moteur": "Maintenance", "freins": "Maintenance", "pneus": "Maintenance", "batterie": "Maintenance",
    "usure_freins": "Maintenance", "vibrations": "Maintenance", "livraison": "Pénalités retard",
    "surcharge": "Amendes (surcharge)", "chaine_froid": "Perte de marchandise (froid)", "carburant": "Carburant",
}
CODE_ACTION = {"EMAIL": "E", "CALL": "C", "EMAIL_THEN_CALL": "E+C", "CALL_THEN_EMAIL": "C+E", "RETRY_CALL": "R",
               "WAIT": "W", "NO_ACTION": "N"}
STATUT_LABEL = {
    "success": "success — prise en charge confirmée",
    "no_response": "no_response — notifiée, sans prise en charge",
    "resolue_sans_reponse": "resolue_sans_reponse — résolue sans accusé de réception",
    "aucune_action": "aucune_action — aucune notification envoyée",
    "non_notifiee": "non_notifiee — attente abandonnée, jamais notifiée",
    "waiting": "waiting — en attente",
}
CONSO_L_PAR_KM = 0.30                   # hypothèse du rapport : 30 L / 100 km (non mesurée par le simulateur)


def _libelle_capteur(cle):
    if notif_llm is not None and hasattr(notif_llm, "libelle_capteur"):
        return notif_llm.libelle_capteur(cle)
    t = str(cle or "").replace("_", " ").strip()
    return (t[:1].upper() + t[1:]) if t else "—"


def _seuil(evt):
    if notif_llm is not None and hasattr(notif_llm, "seuil_lisible"):
        return notif_llm.seuil_lisible(evt) or "—"
    return evt.get("seuil_depasse") or "—"


# ───────────────────────── Utilitaires ─────────────────────────
def _get(d, *keys, default="—"):
    if not isinstance(d, dict):
        return default
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def _ts(x):
    if not x:
        return None
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00")).replace(tzinfo=None)
    except (ValueError, TypeError):
        return None


def _hm(dt, sec=False):
    return dt.strftime("%H:%M:%S" if sec else "%H:%M") if dt else "—"


def _dmy(dt):
    return dt.strftime("%d/%m/%Y") if dt else "—"


def _dmyhm(dt):
    return dt.strftime("%d/%m/%Y %H:%M") if dt else "—"


def _mad(x):
    return "—" if x is None else f"{x:,.0f}".replace(",", "\u00a0")


def _nb(v, unite=""):
    if v is None or v == "—":
        return "—"
    try:
        t = f"{float(v):.2f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        t = str(v)
    return f"{t} {unite}".strip()


def _coupe(t, n):
    t = " ".join(_s(t).split())
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def _note(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ───────────────────────── Styles ─────────────────────────
def _styles():
    return {
        "titre": ParagraphStyle("titre", fontName=FB, fontSize=34, leading=40, textColor=BLEU, alignment=TA_CENTER),
        "sous": ParagraphStyle("sous", fontName=F, fontSize=16, leading=20, textColor=GRIS, alignment=TA_CENTER),
        "h1": ParagraphStyle("h1", fontName=FB, fontSize=20, leading=24, textColor=BLEU, spaceAfter=6),
        "h2": ParagraphStyle("h2", fontName=FB, fontSize=14, leading=18, textColor=BLEU, spaceBefore=4, spaceAfter=4),
        "corps": ParagraphStyle("corps", fontName=F, fontSize=9, leading=12),
        "cell": ParagraphStyle("cell", fontName=F, fontSize=8, leading=10),
        "cellb": ParagraphStyle("cellb", fontName=FB, fontSize=8, leading=10),
        "cellr": ParagraphStyle("cellr", fontName=F, fontSize=8, leading=10, alignment=TA_RIGHT),
        "cellbr": ParagraphStyle("cellbr", fontName=FB, fontSize=8, leading=10, alignment=TA_RIGHT),
        "cellh": ParagraphStyle("cellh", fontName=FB, fontSize=8, leading=10, textColor=colors.white),
        "note": ParagraphStyle("note", fontName=FI, fontSize=7, leading=9, textColor=GRIS),
        "extrait": ParagraphStyle("extrait", fontName=FI, fontSize=8, leading=10, textColor=colors.HexColor("#333333")),
        "chiffre": ParagraphStyle("chiffre", fontName=FB, fontSize=26, leading=30, textColor=colors.white, alignment=TA_CENTER),
        "chiffre_l": ParagraphStyle("chiffre_l", fontName=F, fontSize=9, leading=11, textColor=colors.white, alignment=TA_CENTER),
        "score": ParagraphStyle("score", fontName=FB, fontSize=40, leading=46, textColor=BLEU, alignment=TA_CENTER),
        "puce": ParagraphStyle("puce", fontName=F, fontSize=9, leading=12, leftIndent=10, bulletIndent=0),
    }


def _p(txt, st):
    return Paragraph(_e(txt), st)


def _table(data, colw, entete=True, fs=8, extra=None, repeat=1, zebra=False):
    t = Table(data, colWidths=colw, repeatRows=repeat if entete else 0)
    sty = [("FONTNAME", (0, 0), (-1, -1), F), ("FONTSIZE", (0, 0), (-1, -1), fs),
           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
           ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#aaaaaa"))]
    if entete:
        sty += [("BACKGROUND", (0, 0), (-1, 0), BLEU), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
    t.setStyle(TableStyle(sty + (extra or [])))
    return t


def _kv(lignes, S, wl, wv, entete_col=True):
    data = [[_p(k, S["cellb"]), _p(v, S["cell"])] for k, v in lignes]
    extra = [("BACKGROUND", (0, 0), (0, -1), BLEU_CLAIR)] if entete_col else []
    return _table(data, [wl, wv], entete=False, extra=extra)


# ───────────────────────── Canvas : en-tête, pied de page, « Page X / Y » ─────────────────────────
class _CanvasNumerote(_canvas.Canvas):
    """Mémorise chaque page puis écrit « Page X / Y » une fois le total connu (aucune dépendance)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for etat in self._pages:
            self.__dict__.update(etat)
            self.setFont(F, 7)
            self.setFillColor(GRIS)
            self.drawRightString(landscape(A4)[0] - 1.5 * cm, 0.9 * cm, f"Page {self._pageNumber} / {total}")
            super().showPage()
        super().save()


def _decor_couverture(c, doc):
    w, h = landscape(A4)
    c.saveState()
    c.setStrokeColor(BLEU)
    c.setLineWidth(2)
    c.line(1.5 * cm, 1.4 * cm, w - 1.5 * cm, 1.4 * cm)
    c.setFont(F, 7)
    c.setFillColor(GRIS)
    c.drawString(1.5 * cm, 0.9 * cm, "TruckMind — Surveillance de flotte")
    c.restoreState()


def _decor_page(c, doc):
    w, h = landscape(A4)
    c.saveState()
    c.setFont(F, 8)
    c.setFillColor(GRIS)
    c.drawString(1.5 * cm, h - 1.1 * cm, _s("TruckMind — Rapport de Voyage"))
    c.drawRightString(w - 1.5 * cm, h - 1.1 * cm, _s(doc._tm_entete))
    c.setStrokeColor(BLEU)
    c.setLineWidth(1)
    c.line(1.5 * cm, h - 1.35 * cm, w - 1.5 * cm, h - 1.35 * cm)
    c.setLineWidth(0.4)
    c.setStrokeColor(colors.HexColor("#bbbbbb"))
    c.line(1.5 * cm, 1.4 * cm, w - 1.5 * cm, 1.4 * cm)
    c.setFont(F, 7)
    c.drawString(1.5 * cm, 0.9 * cm, _s(f"Généré le {datetime.now():%d/%m/%Y à %H:%M}"))
    c.drawCentredString(w / 2, 0.9 * cm, "Confidentiel — Usage interne")
    c.restoreState()


# ───────────────────────── Extraction des données ─────────────────────────
_CAT = None


def _catalogue():
    global _CAT
    if _CAT is None:
        try:
            _CAT = catalogue.generer_catalogue()
        except Exception:                # noqa: BLE001
            _CAT = {}
    return _CAT


def _trouver_run(resultat, run_id):
    return next((r for r in (resultat.get("runs") or []) if _get(r, "run_id", "run") == run_id), None)


def _evts_textes(resultat, run_id):
    """[(decision_id, canal, evt)] des alertes qui ont produit un texte, triés par heure."""
    out = []
    for cle, v in (resultat.get("evenements_textes") or {}).items():
        p = str(cle).split("|")
        if len(p) == 3 and p[0] == run_id and isinstance(v, dict) and isinstance(v.get("evt"), dict):
            out.append((p[1], p[2], v["evt"]))
    out.sort(key=lambda x: (str(x[2].get("timestamp")), x[2].get("step") or 0))
    return out


def _noms_scenarios(run):
    plan = run.get("plan")
    if isinstance(plan, dict):
        return [e.get("scenario") for e in (plan.get("elements") or []) if isinstance(e, dict) and e.get("scenario")]
    return []


def _scenario(run, cat):
    noms = _noms_scenarios(run)
    labels, vus = [], set()
    for n in noms:
        if n not in vus:
            vus.add(n)
            labels.append(_get(cat.get(n, {}), "label", default=n))
    if not labels:
        return "—", "—"
    label = labels[0] if len(labels) == 1 else f"{len(labels)} scénarios : " + " + ".join(labels[:3]) + (" …" if len(labels) > 3 else "")
    desc = _get(cat.get(noms[0], {}), "description", default="")
    if len(labels) > 1:
        desc = f"Enchaînement ({_get(run.get('plan'), 'mode')}). Premier scénario : {desc}" if desc else f"Enchaînement ({_get(run.get('plan'), 'mode')})."
    return label, _coupe(desc, 190) if desc else "—"


def _mission(run, evts, cat):
    debut = _ts(run.get("debut_simule"))
    m = config_metier.nouvelle_mission(debut or datetime.now())
    for n in _noms_scenarios(run):
        for k, v in ((cat.get(n, {}).get("setup") or {}).get("mission") or {}).items():
            m[k] = v
    ctx, mid = {}, None
    premier = next((e for _, _, e in evts if e.get("evenement") != "RESOLU"), None) or (evts[0][2] if evts else None)
    if premier:
        ctx = premier.get("contexte") or {}
        mid = premier.get("mission_id")
        for k in ("chauffeur", "client", "client_strategique", "type_cargaison", "valeur_marchandise_mad"):
            if ctx.get(k) is not None:
                m[k] = ctx[k]
    m["_mission_id"] = mid or (m.get("mission_id") if debut else None)
    m["_charge_t"] = ctx.get("charge_t") if ctx else None
    m["_heure_limite"] = _ts(ctx.get("heure_limite_livraison")) if ctx else None
    return m, debut


def _alertes(run, evts):
    A = {}
    for d in run.get("decisions") or []:
        aid = d.get("alerte_id")
        if not aid:
            continue
        a = A.setdefault(aid, {"id": aid, "famille": d.get("famille"), "niv_max": "AUCUN", "decisions": [], "evts": []})
        a["decisions"].append(d)
        if ORDRE_NIVEAU.get(d.get("niveau"), 0) > ORDRE_NIVEAU[a["niv_max"]]:
            a["niv_max"] = d.get("niveau")
    mem = run.get("memoire_finale") or {}
    for _, _, e in evts:
        if e.get("alerte_id") in A:
            A[e["alerte_id"]]["evts"].append(e)
    for aid, a in A.items():
        a["mem"] = mem.get(aid) or {}
        non_resolu = [e for e in a["evts"] if e.get("evenement") != "RESOLU"]
        a["evt_ref"] = non_resolu[0] if non_resolu else None          # 1re notification d'incident (jamais la clôture)
        a["evt_impact"] = next((e for e in reversed(a["evts"]) if isinstance(e.get("impact"), dict)), None)
    return A


def _dernier_texte(a):
    for d in reversed(a["decisions"]):
        for act in reversed(d.get("actions_executees") or []):
            t = act.get("texte") or {}
            if "corps" in t:
                return f"{_get(t, 'objet', default='')} — {t['corps']}", act.get("canal"), d
            if "script" in t:
                return t["script"], act.get("canal"), d
    return None, None, None


def _chaine(a):
    etapes, dernier = [], None
    for d in a["decisions"]:
        cle = (d.get("evenement"), d.get("regle_detection"))
        if cle == dernier:                                  # ré-évaluation de la même situation : un seul maillon
            continue
        dernier = cle
        etapes.append(f"{d.get('evenement')} ({_hm(_ts(d.get('timestamp')))})")
    return " › ".join(etapes) if etapes else "—"


def _cout_alertes(alertes):
    """[{famille, alerte, detail, cout|None, source}] — coût = impact chiffré du moteur (impact.py), jamais inventé."""
    lignes = []
    for a in alertes.values():
        e = a["evt_impact"]
        if e:
            i = e["impact"]
            det = " ; ".join(i.get("details") or []) or "—"
            lignes.append({"famille": a["famille"], "alerte": a["id"], "detail": det, "cout": i.get("cout_estime_mad"),
                           "source": "impact.py", "expo": i.get("exposition_max_mad")})
        else:
            lignes.append({"famille": a["famille"], "alerte": a["id"], "detail": "Impact non chiffré (alerte sans notification)",
                           "cout": None, "source": "—", "expo": None})
    return lignes


def _ecart(x):
    return "0" if abs(x) < 0.5 else f"{x:+,.0f}".replace(",", "\u00a0")


def _carburant_nominal(distance_km):
    P = config_metier.PARAMS_IMPACT
    return distance_km * CONSO_L_PAR_KM * P["prix_gazole_mad_l"]


def _bilan(lignes, distance_km):
    nominal = {"Carburant": _carburant_nominal(distance_km)}
    reel = Counter()
    reel["Carburant"] = nominal["Carburant"]
    autres = 0.0
    for l in lignes:
        if l["cout"] is None:
            continue
        cat = CATEGORIE_COUT.get(l["famille"])
        if cat:
            reel[cat] += l["cout"]
        else:
            autres += l["cout"]
    if autres:
        reel["Autres"] = autres
    return nominal, reel


def _metriques(run, alertes):
    decisions = run.get("decisions") or []
    envois = [a for d in decisions for a in (d.get("actions_executees") or [])]
    delais = (run.get("stats") or {}).get("delai_premiere_action_min") or []
    qual = []
    for a in envois:
        q = a.get("qualite_texte")
        q = q.get("globale") if isinstance(q, dict) else q
        if isinstance(q, (int, float)) and not isinstance(q, bool):
            qual.append(q)
    return {
        "n_alertes": len(alertes), "n_envois": len(envois),
        "n_emails": sum(1 for a in envois if a.get("canal") == "email"),
        "n_appels": sum(1 for a in envois if a.get("canal") == "appel"),
        "n_reponses": len(run.get("reponses") or []),
        "delai_moy": (sum(delais) / len(delais)) if delais else None,
        "qualite_moy": (sum(qual) / len(qual)) if qual else None,
        "n_gabarit": sum(1 for a in envois if (a.get("texte") or {}).get("source") != "llm"),
        "n_wait": sum(1 for d in decisions if d.get("action") == "WAIT"),
        "n_noact": sum(1 for d in decisions if d.get("action") == "NO_ACTION"),
        "steps": run.get("steps") or 0, "duree_min": (run.get("steps") or 0) * 0.5,
        "n_anomalies": len(run.get("anomalies") or []) + len(run.get("erreurs_moteur") or []),
    }


# ───────────────────────── Graphiques ─────────────────────────
def _barre(valeur, maximum, w=170, h=11, couleur=BLEU, texte=None):
    d = Drawing(w + 48, h + 2)
    d.add(Rect(0, 1, w, h, fillColor=colors.HexColor("#e6e6e6"), strokeColor=colors.HexColor("#bbbbbb"), strokeWidth=0.3))
    if valeur is not None and maximum:
        d.add(Rect(0, 1, w * max(0.0, min(1.0, valeur / maximum)), h, fillColor=couleur, strokeColor=None))
    d.add(String(w + 5, 3, _s(texte if texte is not None else "—"), fontName=FB, fontSize=8, fillColor=colors.black))
    return d


def _timeline(decisions, debut, fin, largeur):
    n = len(decisions)
    avec_sec = any((_ts(d.get("timestamp")) or datetime(2000, 1, 1)).second for d in decisions)
    haut = 150
    d = Drawing(largeur, haut)
    y = 72
    x0, x1 = 40, largeur - 40
    d.add(Line(x0, y, x1, y, strokeColor=BLEU, strokeWidth=2))
    d.add(Polygon([x1, y + 6, x1 + 12, y, x1, y - 6], fillColor=BLEU, strokeColor=BLEU))
    d.add(Circle(x0, y, 4, fillColor=BLEU, strokeColor=BLEU))
    d.add(String(x0, y + 34, "Début", fontName=FB, fontSize=8, textAnchor="middle", fillColor=BLEU))
    d.add(String(x0, y + 24, _s(_hm(debut)), fontName=F, fontSize=8, textAnchor="middle", fillColor=BLEU))
    d.add(String(x1, y + 34, "Fin", fontName=FB, fontSize=8, textAnchor="middle", fillColor=BLEU))
    d.add(String(x1, y + 24, _s(_hm(fin)), fontName=F, fontSize=8, textAnchor="middle", fillColor=BLEU))
    if n:
        pas = (x1 - x0) / (n + 1)
        niveaux_texte = 3 if n > 18 else (2 if n > 9 else 1)
        for i, dec in enumerate(decisions):
            x = x0 + pas * (i + 1)
            c = MARQUEUR_NIVEAU.get(dec.get("niveau"), NEUTRE)
            d.add(Line(x, y, x, y + 10, strokeColor=c, strokeWidth=0.6))
            d.add(Circle(x, y, 5, fillColor=c, strokeColor=colors.white, strokeWidth=0.8))
            code = CODE_ACTION.get(dec.get("action"), "?")
            d.add(String(x, y + 13 + (i % 2) * 11 if n > 24 else y + 13, code, fontName=FB, fontSize=8,
                         textAnchor="middle", fillColor=c))
            d.add(String(x, y - 16 - (i % niveaux_texte) * 11, _s(_hm(_ts(dec.get("timestamp")), avec_sec)), fontName=F,
                         fontSize=7, textAnchor="middle", fillColor=colors.HexColor("#333333")))
    # légende
    lx = 40
    for nom, col in (("CRITIQUE", MARQUEUR_NIVEAU["CRITIQUE"]), ("WARNING", MARQUEUR_NIVEAU["WARNING"]),
                     ("INFO", MARQUEUR_NIVEAU["INFO"])):
        d.add(Circle(lx, 12, 4, fillColor=col, strokeColor=col))
        d.add(String(lx + 8, 9, nom, fontName=F, fontSize=7))
        lx += 70
    d.add(String(lx + 10, 9, "E = e-mail   C = appel   W = attente   N = aucune action   R = relance d'appel   + = enchaînement",
                 fontName=F, fontSize=7, fillColor=GRIS))
    d.add(String(x0, 0, "Marqueurs espacés régulièrement dans l'ordre chronologique ; les heures affichées sont les heures simulées réelles.",
                 fontName=FI, fontSize=6, fillColor=GRIS))
    return d


def _diagramme_actions(valeurs, noms, couleurs, w, h):
    d = Drawing(w, h)
    bc = HorizontalBarChart()
    bc.x, bc.y, bc.width, bc.height = 110, 12, w - 150, h - 24
    bc.data = [list(valeurs)]
    bc.categoryAxis.categoryNames = noms
    bc.categoryAxis.reverseDirection = 1
    bc.categoryAxis.labels.fontName = F
    bc.categoryAxis.labels.fontSize = 8
    bc.categoryAxis.labels.boxAnchor = "e"
    bc.valueAxis.valueMin = 0
    mx = max(valeurs) if valeurs else 0
    bc.valueAxis.valueMax = max(1, mx) + (1 if mx < 10 else 0)
    bc.valueAxis.valueStep = 1 if mx <= 10 else None
    bc.valueAxis.labels.fontName = F
    bc.valueAxis.labels.fontSize = 7
    bc.barWidth = 12
    bc.groupSpacing = 6
    bc.barLabelFormat = "%d"
    bc.barLabels.fontName = FB
    bc.barLabels.fontSize = 8
    bc.barLabels.boxAnchor = "w"
    bc.barLabels.nudge = 6
    for i, c in enumerate(couleurs):
        bc.bars[(0, i)].fillColor = c
        bc.bars[(0, i)].strokeColor = None
    d.add(bc)
    return d


# ───────────────────────── Sections ─────────────────────────
def _couverture(S, W, run_id, run, mission, debut, cat, camion):
    label, desc = _scenario(run, cat)
    plan = run.get("plan") if isinstance(run.get("plan"), dict) else {}
    itin = config_metier.ITINERAIRE
    km = plan.get("total_km") or itin.get("distance_km")
    mid = mission.get("_mission_id") or "—"
    lignes = [("Référence run", run_id), ("Date simulée", _dmyhm(debut)),
              ("Scénario", f"{label} — {desc}" if desc != "—" else label), ("Véhicule", camion),
              ("Chauffeur", f"{mission.get('chauffeur', '—')}  (contact : —)"), ("Client expéditeur", "—"),
              ("Client destinataire", mission.get("client", "—")),
              ("Trajet", f"{itin.get('origine', '?')} › {itin.get('destination', '?')}"),
              ("Distance totale", f"{_nb(km)} km")]
    gros = {"cell": ParagraphStyle("cg", parent=S["cell"], fontSize=11, leading=14),
            "cellb": ParagraphStyle("cgb", parent=S["cellb"], fontSize=11, leading=14)}
    t = _kv(lignes, gros, 6 * cm, 19 * cm)
    t.hAlign = "CENTER"
    return [Spacer(1, 1.2 * cm), _p("RAPPORT DE VOYAGE", S["titre"]), Spacer(1, 0.3 * cm), _p(mid, S["sous"]),
            Spacer(1, 0.7 * cm), t, NextPageTemplate("normal"), PageBreak()]


def _synthese(S, W, met, fin_total, fin_incidents, evaluation):
    score = _note((evaluation or {}).get("score_global"))
    if met["n_anomalies"] > 0:
        coul, titre, txt = ROUGE, "ROUGE", f"{met['n_anomalies']} anomalie(s) détectée(s) dans ce run"
    elif score is None:
        coul, titre, txt = NEUTRE, "NON ÉVALUÉ", "0 anomalie ; évaluation Claude non fournie : la couleur ne peut pas être attribuée"
    elif score < 6:
        coul, titre, txt = ROUGE, "ROUGE", f"0 anomalie mais score Claude {score:g}/10 (< 6)"
    elif score < 8:
        coul, titre, txt = JAUNE, "JAUNE", f"0 anomalie, score Claude {score:g}/10 (entre 6 et 8)"
    else:
        coul, titre, txt = VERT, "VERT", f"0 anomalie, score Claude {score:g}/10 (≥ 8)"
    sv = ParagraphStyle("v", fontName=FB, fontSize=22, leading=26, textColor=colors.white, alignment=TA_CENTER)
    sl = ParagraphStyle("l", fontName=F, fontSize=9, leading=12, textColor=colors.white, alignment=TA_CENTER)
    verdict = Table([[_p("Résultat global", sl)], [_p(titre, sv)], [_p(txt, sl)]], colWidths=[W * 0.62])
    verdict.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), coul), ("TOPPADDING", (0, 0), (-1, -1), 6),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    sc = _p(f"{score:g}/10" if score is not None else "—", S["score"])
    boite_score = Table([[_p("Score Claude", S["note"])], [sc]], colWidths=[W * 0.35])
    boite_score.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, BLEU), ("BACKGROUND", (0, 0), (-1, -1), BLEU_CLAIR),
                                     ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    haut = Table([[verdict, boite_score]], colWidths=[W * 0.63, W * 0.37])
    haut.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))

    delai = "—" if met["delai_moy"] is None else f"{met['delai_moy']:.1f} min"
    cases = [("Alertes détectées", str(met["n_alertes"]), BLEU),
             ("Actions déclenchées", str(met["n_envois"]), colors.HexColor("#2e86c1")),
             ("Délai moyen 1ère action", delai, colors.HexColor("#5d6d7e")),
             ("Coût estimé", f"{_mad(fin_total)} MAD", colors.HexColor("#8e44ad"))]
    cw = W / 4
    ligne = Table([[Table([[_p(v, S["chiffre"])], [_p(l, S["chiffre_l"])]], colWidths=[cw - 12]) for l, v, _ in cases]],
                  colWidths=[cw] * 4)
    st = [("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6)]
    for i, (_, _, c) in enumerate(cases):
        st.append(("BACKGROUND", (i, 0), (i, 0), c))
        st.append(("TOPPADDING", (i, 0), (i, 0), 8))
        st.append(("BOTTOMPADDING", (i, 0), (i, 0), 8))
        st.append(("LINEAFTER", (i, 0), (i, 0), 6, colors.white))
    ligne.setStyle(TableStyle(st))
    detail = _p(f"Actions déclenchées : {met['n_emails']} e-mail(s) et {met['n_appels']} appel(s) exécutés. "
                f"Coût estimé = total « Réel » du bilan financier (dont incidents chiffrés : {_mad(fin_incidents)} MAD).", S["note"])

    def liste(titre_l, cle):
        items = [str(x) for x in ((evaluation or {}).get(cle) or [])][:3]
        rows = [[_p(titre_l, S["h2"])]] + [[Paragraph("• " + _e(_coupe(x, 230)), S["corps"])] for x in items]
        if not items:
            rows.append([_p("— (évaluation Claude non fournie)", S["corps"])])
        t = Table(rows, colWidths=[W / 2 - 10])
        t.setStyle(TableStyle([("TOPPADDING", (0, 1), (-1, -1), 3), ("BOTTOMPADDING", (0, 1), (-1, -1), 3)]))
        return t
    deux = Table([[liste("Ce qui a bien fonctionné", "points_forts"), liste("Points à améliorer", "faiblesses")]],
                 colWidths=[W / 2, W / 2])
    deux.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [_p("Synthèse exécutive", S["h1"]), haut, Spacer(1, 0.5 * cm), ligne, Spacer(1, 3), detail,
            Spacer(1, 0.5 * cm), deux, PageBreak()]


def _infos(S, W, run, mission, debut, met, evts, camion, cat):
    plan = run.get("plan") if isinstance(run.get("plan"), dict) else {}
    itin = config_metier.ITINERAIRE
    km = plan.get("total_km") or itin.get("distance_km")
    vnom = itin.get("vitesse_nominale_kmh") or 60.0
    nominal_min = (km / vnom) * 60.0 if km and vnom else None
    sim_min = met["duree_min"]
    arrivee = debut + timedelta(minutes=sim_min) if debut else None
    if nominal_min is None:
        ecart = "—"
    else:
        e = sim_min - nominal_min
        ecart = f"{e:+.1f} min ({'retard' if e > 0 else 'avance'} par rapport à la durée nominale)"
    gauche = [("Mission ID", mission.get("_mission_id") or "—"), ("Run", run.get("run_id", "—")), ("Véhicule", camion),
              ("Date de départ", _dmyhm(debut)), ("Date d'arrivée (début + steps × 0,5 min)", _dmyhm(arrivee)),
              ("Durée simulée (steps × 0,5 min)", f"{sim_min:.1f} min ({met['steps']} steps)"),
              ("Durée nominale (distance / vitesse nominale)", "—" if nominal_min is None else f"{nominal_min:.0f} min ({_nb(km)} km à {_nb(vnom)} km/h)"),
              ("Écart temporel", ecart)]
    ref = (mission.get("type_cargaison") == "refrigeree")
    temp = f"{_nb(mission.get('temp_cargaison_max_c'))} °C" if ref and mission.get("temp_cargaison_max_c") is not None else "—"
    ch = mission.get("_charge_t")
    droite = [("Type de cargaison", "réfrigérée" if ref else ("générale" if mission.get("type_cargaison") else "—")),
              ("Poids chargé (à la 1re alerte notifiée)", f"{_nb(ch)} t" if ch is not None else "—"),
              ("Limite légale de charge", f"{_nb(mission.get('limite_legale_t'))} t"),
              ("Valeur de la marchandise", f"{_mad(mission.get('valeur_marchandise_mad'))} MAD" if mission.get("valeur_marchandise_mad") is not None else "—"),
              ("Température cible (max)", temp), ("Client stratégique", "Oui" if mission.get("client_strategique") else "Non")]
    for role, c in config_metier.CONTACTS.items():
        droite.append((f"Contact {role}", f"{c.get('nom', '—')} — {c.get('email', '—')} — {c.get('telephone', '—')}"))
    cw = W / 2 - 8
    tg = _kv(gauche, S, cw * 0.46, cw * 0.54)
    td = _kv(droite, S, cw * 0.36, cw * 0.64)
    deux = Table([[tg, td]], colWidths=[W / 2, W / 2])
    deux.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (0, 0), 10)]))
    zones = Counter((e.get("contexte") or {}).get("zone") for _, _, e in evts if (e.get("contexte") or {}).get("zone"))
    zone = f"{zones.most_common(1)[0][0]} ({zones.most_common(1)[0][1]} notification(s))" if zones else "—"
    cond = _kv([("Zone la plus fréquente des alertes notifiées", zone), ("Profil du destinataire simulé", run.get("profil", "—")),
                ("Graine (seed)", run.get("seed", "—")), ("Mode du plan", _get(plan, "mode"))], S, 8 * cm, 8 * cm)
    note = _p("Données de configuration (contacts, limite légale, valeur par défaut de la marchandise) : config_metier / .env, pas du run. "
              "Le banc d'essai arrête la simulation peu après le dernier scénario du plan : une durée simulée inférieure à la durée nominale "
              "n'est pas une avance de livraison. Météo : non disponible dans les données.", S["note"])
    return [_p("Informations détaillées du voyage", S["h1"]), deux, Spacer(1, 0.5 * cm), _p("Conditions", S["h2"]),
            cond, Spacer(1, 0.3 * cm), note, PageBreak()]


def _chronologie(S, W, run, debut):
    decisions = run.get("decisions") or []
    fin = debut + timedelta(minutes=(run.get("steps") or 0) * 0.5) if debut else None
    out = [_p("Chronologie des événements", S["h1"])]
    if not decisions:
        return out + [_p("Aucune décision enregistrée pour ce run.", S["corps"]), PageBreak()]
    out += [_timeline(decisions, debut, fin, W), Spacer(1, 0.3 * cm)]
    fr = [0.08, 0.11, 0.15, 0.10, 0.22, 0.13, 0.08]
    cols = [W * x / sum(fr) for x in fr]
    entete = [_p(t, S["cellh"]) for t in ("Heure", "Alerte", "Événement", "Niveau", "Action", "Règle gagnante", "Priorité")]
    for deb in range(0, len(decisions), 25):
        bloc = decisions[deb:deb + 25]
        data, extra = [entete], []
        for i, d in enumerate(bloc, start=1):
            rg = d.get("regles") if isinstance(d.get("regles"), dict) else {}
            act = d.get("action", "—")
            data.append([_p(_hm(_ts(d.get("timestamp")), True), S["cell"]), _p(d.get("alerte_id", "—"), S["cell"]),
                         _p(d.get("evenement", "—"), S["cell"]), _p(d.get("niveau", "—"), S["cell"]),
                         _p(f"{CODE_ACTION.get(act, '?')}  {act}", S["cell"]), _p(rg.get("gagnante", "—"), S["cell"]),
                         _p(rg.get("priorite", "—"), S["cell"])])
            if d.get("niveau") in FOND_NIVEAU:
                extra.append(("BACKGROUND", (0, i), (-1, i), FOND_NIVEAU[d["niveau"]]))
        out += [_table(data, cols, extra=extra), Spacer(1, 0.2 * cm)]
    out.append(PageBreak())
    return out


def _bloc_alerte(S, W, a):
    niv = a["niv_max"]
    fam = FAMILLE_LABEL.get(a["famille"], a["famille"] or "—")
    ref, mem = a["evt_ref"], a["mem"]
    capteur = valeur = seuil = "—"
    if ref:
        capteur = _libelle_capteur(ref.get("capteur"))
        valeur = _nb(ref.get("valeur_mesuree"), ref.get("unite") or "")
        seuil = _seuil(ref)
    statut = STATUT_LABEL.get(mem.get("statut"), mem.get("statut") or "—")
    texte, canal, dernier = _dernier_texte(a)
    raison = ((a["decisions"][-1].get("regles") or {}).get("raison")) or "—"
    wl = W * 0.44
    gauche = _kv([("Capteur concerné", capteur), ("Valeur mesurée (1re notification)", valeur), ("Seuil franchi", seuil),
                  ("Statut final", statut), ("Nb e-mails / Nb appels", f"{mem.get('nb_emails', '—')} / {mem.get('nb_appels', '—')}")],
                 S, wl * 0.38, wl * 0.62 - 12)
    if texte:
        ext = Table([[Paragraph(_e(f"{'Appel' if canal == 'appel' else 'E-mail'} : « {_coupe(texte, 200)} »"), S["extrait"])]],
                    colWidths=[W * 0.56 - 12])
        ext.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GRIS_CLAIR), ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")),
                                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    else:
        ext = _p("Dernier e-mail / appel : —", S["cell"])
    droite = Table([[Paragraph("<b>Chaîne des décisions</b> : " + _e(_chaine(a)), S["cell"])], [ext],
                    [Paragraph("<b>Dernière décision</b> : " + _e(_coupe(raison, 150)), S["cell"])]], colWidths=[W * 0.56 - 12])
    droite.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                                ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    titre = Paragraph(f"<b>{_e(a['id'])}</b>  [{_e(fam)}] — niveau max : <b>{_e(niv)}</b>", S["cell"])
    t = Table([[titre, ""], [gauche, droite]], colWidths=[W * 0.44, W * 0.56])
    t.setStyle(TableStyle([("SPAN", (0, 0), (1, 0)), ("BACKGROUND", (0, 0), (-1, 0), FOND_NIVEAU.get(niv, colors.white)),
                           ("BOX", (0, 0), (-1, -1), 0.6, BLEU), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                           ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6)]))
    return KeepTogether([t, Spacer(1, 0.25 * cm)])


def _alertes_detail(S, W, alertes):
    out = [_p("Alertes détaillées", S["h1"])]
    if not alertes:
        return out + [_p("Aucune alerte dans ce run.", S["corps"]), PageBreak()]
    for a in alertes.values():
        out.append(_bloc_alerte(S, W, a))
    out.append(_p("Capteur, valeur et seuil proviennent du 1er texte d'incident de l'alerte (evenements_textes) ; « — » = l'alerte n'a pas eu de "
                  "notification, donc aucune valeur n'est enregistrée dans resultats.json.", S["note"]))
    out.append(PageBreak())
    return out


def _financier(S, W, lignes, nominal, reel, distance_km):
    out = [_p("Bilan financier détaillé", S["h1"]), _p("A. Coûts par alerte (regroupés par famille)", S["h2"])]
    data = [[_p(t, S["cellh"]) for t in ("Famille", "Alerte", "Détail (impact calculé par le moteur)", "Source", "Coût (MAD)")]]
    extra, total_chiffre = [], 0.0
    familles = sorted({l["famille"] or "—" for l in lignes}, key=lambda f: (FAMILLE_LABEL.get(f, f)))
    for f in familles:
        ls = [l for l in lignes if (l["famille"] or "—") == f]
        for l in ls:
            data.append([_p(FAMILLE_LABEL.get(f, f), S["cell"]), _p(l["alerte"], S["cell"]), _p(_coupe(l["detail"], 170), S["cell"]),
                         _p(l["source"], S["cell"]), _p(_mad(l["cout"]), S["cellr"])])
        sous = sum(l["cout"] for l in ls if l["cout"] is not None)
        total_chiffre += sous
        data.append([_p(f"Sous-total {FAMILLE_LABEL.get(f, f)}", S["cellb"]), "", "", "", _p(_mad(sous), S["cellbr"])])
        i = len(data) - 1
        extra += [("BACKGROUND", (0, i), (-1, i), BLEU_CLAIR), ("SPAN", (0, i), (3, i))]
    if not lignes:
        data.append([_p("Aucune alerte", S["cell"]), "", "", "", ""])
    data.append([_p("TOTAL des incidents chiffrés", S["cellb"]), "", "", "", _p(_mad(total_chiffre), S["cellbr"])])
    i = len(data) - 1
    extra += [("BACKGROUND", (0, i), (-1, i), BLEU_CLAIR), ("SPAN", (0, i), (3, i))]
    cols = [W * x for x in (0.17, 0.10, 0.45, 0.12, 0.16)]
    out.append(_table(data, cols, extra=extra))
    out.append(Spacer(1, 0.3 * cm))
    out.append(_p("B. Nominal contre réel", S["h2"]))
    postes = ["Carburant", "Maintenance", "Pénalités retard", "Amendes (surcharge)", "Perte de marchandise (froid)"]
    if reel.get("Autres"):
        postes.append("Autres")
    d2 = [[_p(t, S["cellh"]) for t in ("Poste", "Nominal (MAD)", "Réel (MAD)", "Écart (MAD)")]]
    tn = tr = 0.0
    for p in postes:
        n, r = nominal.get(p, 0.0), reel.get(p, 0.0)
        tn += n
        tr += r
        d2.append([_p(p, S["cell"]), _p(_mad(n), S["cellr"]), _p(_mad(r), S["cellr"]), _p(_ecart(r - n), S["cellr"])])
    d2.append([_p("TOTAL", S["cellb"]), _p(_mad(tn), S["cellbr"]), _p(_mad(tr), S["cellbr"]), _p(_ecart(tr - tn), S["cellbr"])])
    out.append(_table(d2, [W * x for x in (0.4, 0.2, 0.2, 0.2)], extra=[
        ("BACKGROUND", (0, len(d2) - 1), (-1, len(d2) - 1), BLEU_CLAIR)]))
    out.append(Spacer(1, 0.2 * cm))
    out.append(_p(f"Estimations basées sur config_metier.PARAMS_IMPACT (valeurs hypothétiques). Les coûts d'incident sont ceux calculés par impact.py "
                  f"pour les alertes qui ont eu une notification ; une alerte sans notification n'a pas de coût enregistré (« — », non compté). "
                  f"Postes classés par famille de l'alerte ; les pénalités de retard incluses dans le coût d'un incident moteur ou frein restent dans « Maintenance ». "
                  f"Carburant nominal = {_nb(distance_km)} km × {CONSO_L_PAR_KM * 100:.0f} L/100 km × {config_metier.PARAMS_IMPACT['prix_gazole_mad_l']:g} MAD/L "
                  f"(consommation : hypothèse du rapport, non mesurée) ; « Réel » ajoute les pertes de carburant détectées.", S["note"]))
    out.append(PageBreak())
    return out, tr, total_chiffre


def _kpi(S, W, met, run, resultat):
    delai = met["delai_moy"]
    if delai is None:
        st_delai = "—"
    else:
        st_delai = "OK" if delai < 0.5 else ("À SURVEILLER" if delai < 1 else "HORS OBJECTIF")
    llm_actif = bool(((resultat.get("configuration") or {}).get("llm") or {}).get("actif"))
    if llm_actif:
        n = met["n_gabarit"]
        repli, st_repli = str(n), ("OK" if n == 0 else ("À SURVEILLER" if n <= 2 else "HORS OBJECTIF"))
    else:
        repli, st_repli = "n/a (mode gabarit)", "—"
    lignes = [("Délai moyen 1ère action", "—" if delai is None else f"{delai:.1f} min", "< 0,5 min", st_delai),
              ("Alertes détectées", str(met["n_alertes"]), "—", "—"),
              ("E-mails / appels exécutés", f"{met['n_emails']} / {met['n_appels']}", "selon le scénario", "—"),
              ("Réponses reçues", str(met["n_reponses"]), "—", "—"),
              ("Replis sur gabarit (LLM actif)", repli, "0", st_repli),
              ("Durée simulée", f"{met['duree_min']:.1f} min", "—", "—")]
    data = [[_p(t, S["cellh"]) for t in ("Indicateur", "Valeur", "Objectif", "Statut")]]
    extra = []
    for i, (a, b, c, d) in enumerate(lignes, start=1):
        data.append([_p(a, S["cell"]), _p(b, S["cell"]), _p(c, S["cell"]), _p(d, S["cellb"])])
        fond = {"OK": colors.HexColor("#d5efdc"), "À SURVEILLER": colors.HexColor("#fff0c2"),
                "HORS OBJECTIF": colors.HexColor("#ffd0d0")}.get(d)
        if fond:
            extra.append(("BACKGROUND", (3, i), (3, i), fond))
    tk = _table(data, [W * x for x in (0.25, 0.11, 0.11, 0.11)], extra=extra)
    ch = _diagramme_actions([met["n_emails"], met["n_appels"], met["n_wait"], met["n_noact"]],
                            ["E-mails envoyés", "Appels passés", "Décisions WAIT", "Décisions NO_ACTION"],
                            [colors.HexColor("#2e86c1"), colors.HexColor("#c0392b"), colors.HexColor("#e67e22"), NEUTRE],
                            W * 0.38, 150)
    droite = Table([[_p("Répartition des actions", S["h2"])], [ch]], colWidths=[W * 0.40])
    deux = Table([[tk, droite]], colWidths=[W * 0.60, W * 0.40])
    deux.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    q = met["qualite_moy"]
    barre = _barre(q, 1.0, w=300, h=14, couleur=BLEU, texte=None if q is None else f"{q * 100:.0f} %")
    return [_p("Indicateurs logistiques et graphiques", S["h1"]), deux, Spacer(1, 0.5 * cm),
            _p("Qualité moyenne des textes envoyés", S["h2"]), barre,
            _p("Qualité calculée par le code (v5, 5 dimensions) sur les textes exécutés de ce run ; indicatif.", S["note"]),
            Spacer(1, 0.2 * cm),
            _p("Les barres comptent des envois (e-mails, appels) et des décisions (WAIT, NO_ACTION) : unités différentes. "
               "Un délai de 0,5 min correspond à un pas de simulation (30 s) : avec cet objectif, 0,5 min est classé « À SURVEILLER ».", S["note"]),
            PageBreak()]


def _evaluation(S, W, evaluation):
    out = [_p("Évaluation Claude", S["h1"])]
    if not evaluation:
        return out + [_p("Évaluation Claude non fournie pour cette expérience.", S["corps"]),
                      Spacer(1, 0.3 * cm), _p("Évaluation externe par Claude — utilisée pour valider la qualité du système.", S["note"])]
    score = _note(evaluation.get("score_global"))
    gauche = Table([[_p("Score global", S["note"])], [_p(f"{score:g}/10" if score is not None else "—", S["score"])]], colWidths=[W * 0.25])
    gauche.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, BLEU), ("BACKGROUND", (0, 0), (-1, -1), BLEU_CLAIR)]))
    ind = evaluation.get("indicateurs") or {}
    noms = (("quality", "Qualité"), ("timing", "Timing"), ("sequencing", "Séquençage"), ("memory_usage", "Mémoire"))
    rows = []
    for k, nom in noms:
        v = _note(ind.get(k))
        rows.append([_p(nom, S["cellb"]), _barre(v, 10, w=200, h=11, texte="—" if v is None else f"{v:g}/10")])
    barres = Table(rows, colWidths=[W * 0.12, W * 0.45])
    barres.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    haut = Table([[gauche, barres]], colWidths=[W * 0.27, W * 0.73])
    haut.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))

    def liste(titre_l, cle, n, largeur):
        items = [str(x) for x in (evaluation.get(cle) or [])][:n]
        rows_ = [[_p(titre_l, S["h2"])]] + [[Paragraph("• " + _e(_coupe(x, 210)), S["cell"])] for x in items]
        if not items:
            rows_.append([_p("—", S["cell"])])
        t = Table(rows_, colWidths=[largeur])
        t.setStyle(TableStyle([("TOPPADDING", (0, 1), (-1, -1), 2), ("BOTTOMPADDING", (0, 1), (-1, -1), 2)]))
        return t
    deux = Table([[liste("Points forts", "points_forts", 5, W / 2 - 12), liste("Faiblesses", "faiblesses", 5, W / 2 - 12)]],
                 colWidths=[W / 2, W / 2])
    deux.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return out + [haut, Spacer(1, 0.3 * cm), deux, liste("Recommandations", "ameliorations_prioritaires", 4, W - 12),
                  Spacer(1, 0.2 * cm),
                  _p("Évaluation externe par Claude — utilisée pour valider la qualité du système. "
                     "Elle porte sur toute l'expérience (tous les runs), pas sur ce seul voyage.", S["note"])]


# ───────────────────────── API publique ─────────────────────────
def generer_pdf_voyage(resultat, run_id, chemin_pdf, evaluation=None):
    run = _trouver_run(resultat, run_id)
    if not run:
        raise ValueError(f"Run introuvable : {run_id}")
    cat = _catalogue()
    evts = _evts_textes(resultat, run_id)
    mission, debut = _mission(run, evts, cat)
    alertes = _alertes(run, evts)
    met = _metriques(run, alertes)
    plan = run.get("plan") if isinstance(run.get("plan"), dict) else {}
    km = plan.get("total_km") or config_metier.ITINERAIRE.get("distance_km") or 60
    camion = _s(next((d.get("camion") for d in (run.get("decisions") or []) if d.get("camion")), None)
                or next((e.get("camion") for _, _, e in evts if e.get("camion")), "—")).replace("_", " ")
    lignes = _cout_alertes(alertes)
    nominal, reel = _bilan(lignes, km)
    S = _styles()
    W = landscape(A4)[0] - 3 * cm

    doc = BaseDocTemplate(chemin_pdf, pagesize=landscape(A4), leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                          topMargin=1.9 * cm, bottomMargin=1.8 * cm,
                          title=f"Rapport de voyage {run_id}", author="TruckMind")
    doc._tm_entete = f"{run_id} — {_dmy(debut)}"
    h = landscape(A4)[1]
    frame = Frame(1.5 * cm, 1.8 * cm, W, h - 1.9 * cm - 1.8 * cm, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="f")
    doc.addPageTemplates([PageTemplate(id="cover", frames=[frame], onPage=_decor_couverture),
                          PageTemplate(id="normal", frames=[frame], onPage=_decor_page)])

    story = _couverture(S, W, run_id, run, mission, debut, cat, camion)
    fin_flow, fin_total, fin_incidents = _financier(S, W, lignes, nominal, reel, km)
    story += _synthese(S, W, met, fin_total, fin_incidents, evaluation)
    story += _infos(S, W, run, mission, debut, met, evts, camion, cat)
    story += _chronologie(S, W, run, debut)
    story += _alertes_detail(S, W, alertes)
    story += fin_flow
    story += _kpi(S, W, met, run, resultat)
    story += _evaluation(S, W, evaluation)
    doc.build(story, canvasmaker=_CanvasNumerote)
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
            chemins.append(chemin)
            print(f"OK  {rid} -> {chemin}")
        except Exception as e:                                                   # noqa: BLE001
            print(f"ERR {rid} : {type(e).__name__}: {e}")
    return chemins
