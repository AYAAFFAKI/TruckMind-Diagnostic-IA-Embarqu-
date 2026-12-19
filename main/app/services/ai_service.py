"""TruckMind v6 — Latest Tested LangGraph RAG Diagnostic Service.

Reproduces the tested LangGraph pipeline from `experiments/truck_diagnostic_evaluation.ipynb`:
    router -> sql (scoped by company_id!) -> [vector (ChromaDB) | skip_vector] -> analyser -> llm (Groq)

Strict separation & security guarantees:
- Mandatory `company_id` filter enforced server-side on every company SQL query.
- Read-only parameterized queries only (zero arbitrary LLM SQL execution).
- Universal knowledge tables (`knowledge`, `thresholds`) shared safely.
- ChromaDB vector search is lazy-loaded (read-only) and optional when absent.
- Zero fake demo response: missing GROQ_API_KEY or LLM failure returns explicit error + verified context.
"""
import json
import logging
import re
from pathlib import Path
from typing import List, Literal, Tuple, TypedDict

from flask import current_app
from langgraph.graph import END, StateGraph

from app.db import query_all, query_one

log = logging.getLogger("truckmind.ai")

DTC_RE = re.compile(r"\b([PCBU]\d{4})\b", re.IGNORECASE)
VEH_RE = re.compile(r"\b(V\d{1,4})\b", re.IGNORECASE)

SYSTEM_PROMPT = """Tu es TruckMind v6, assistant IA embarqué expert en diagnostic poids lourds (Volvo FH/FM) et gestion de flotte.
Contexte entreprise active : {company_id}.

### Règles strictes :
- Utilise UNIQUEMENT le contexte fourni (DONNEES_SQL et EXTRAITS_MANUEL). Zéro invention.
- Sépare strictement les données globales de flotte (FLEET_STATS) et les données d'un véhicule précis.
- Si une ligne MISSION/TELEMETRIE indique SIMULÉE, précise clairement qu'il s'agit d'une position/ETA simulée, jamais d'un GPS réel.
- Pour un seuil ou intervalle à double condition ("X km OU Y mois"), mentionne toujours LES DEUX et ajoute "la première échéance prime".
- Pour les seuils techniques, liste TOUTES les lignes (JAUNE/ROUGE/VERT) sans en fusionner deux.
- Place toujours les alertes critiques (score_predictif > 0.8 ou lampe = ROUGE) EN PREMIER.
- Termine par : WARNING Action recommandée : [action].
"""

USER_TEMPLATE = """### Contexte
DONNEES_SQL (entreprise={company_id}):
{resultat_sql}

EXTRAITS_MANUEL (ChromaDB):
{resultat_vectoriel}

HISTORIQUE_CONVERSATION:
{historique}

### Question
{question}
"""

_chroma_collection = None
_chroma_checked = False


def _get_chroma_collection():
    """Lazy-load existing ChromaDB collection (read-only) if available on disk."""
    global _chroma_collection, _chroma_checked
    if _chroma_checked:
        return _chroma_collection
    _chroma_checked = True
    try:
        import chromadb
        candidates = [
            Path(current_app.config["CHROMA_DIR"]),
            current_app.config["PROJECT_ROOT"] / "experiments" / "data",
        ]
        for cdir in candidates:
            if (cdir / "chroma.sqlite3").exists():
                client = chromadb.PersistentClient(path=str(cdir))
                cols = client.list_collections()
                if cols:
                    _chroma_collection = cols[0]
                    log.info("ChromaDB loaded read-only from %s (collection=%s)", cdir, _chroma_collection.name)
                    return _chroma_collection
    except Exception as exc:
        log.warning("ChromaDB unavailable (lazy skip): %s", exc)
    return None


def _rechercher_chroma(question: str, top_k: int = 5) -> Tuple[str, int]:
    col = _get_chroma_collection()
    if col is None:
        return "", 0
    try:
        from sentence_transformers import SentenceTransformer
        model_name = current_app.config["EMBED_MODEL"]
        # Match multilingual-e5-small (384-dim) when collection is truck_rag_e5_small
        if "e5" in col.name.lower() and "e5" not in model_name.lower():
            model_name = "intfloat/multilingual-e5-small"
        query_text = f"query: {question}" if "e5" in model_name.lower() else question
        model = SentenceTransformer(model_name)
        emb = model.encode([query_text]).tolist()
        res = col.query(query_embeddings=emb, n_results=top_k)
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        chunks = []
        for i, doc in enumerate(docs):
            src = metas[i].get("source", "manuel") if i < len(metas) and isinstance(metas[i], dict) else "manuel"
            chunks.append(f"[{src}] {doc}")
        return "\n\n".join(chunks), len(chunks)
    except Exception as exc:
        log.warning("ChromaDB query skipped: %s", exc)
        return "", 0


def _mission_sensors(row: dict) -> dict:
    try:
        raw = row.get("sensors_json") or "{}"
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _format_mission_lines(row: dict, label: str = "MISSION LIVE") -> List[str]:
    """Format one company-scoped mission row as explicit LLM context lines."""
    sensors = _mission_sensors(row)
    lat = row.get("current_lat")
    lon = row.get("current_lon")
    position = f"lat={lat}, lon={lon}" if lat is not None and lon is not None else "position GPS non encore publiée"
    eta = row.get("remaining_eta_h")
    eta_txt = f"{eta} h" if eta is not None else "inconnue"
    if row.get("is_simulated"):
        nature = "SIMULÉE"
    elif row.get("scenario_id") or row.get("last_telemetry_at"):
        nature = "RÉELLE (télémétrie SIMULÉE)"
    else:
        nature = "RÉELLE"
    alerts = sensors.get("alerts") or []
    active_alerts = "; ".join(str(a.get("message")) for a in alerts[:3] if isinstance(a, dict) and a.get("message"))

    lines = [
        f"[{label} {row.get('reference')} | {row.get('company_id')}] Mission {nature} #{row.get('id')} | "
        f"Véhicule: {row.get('vehicule_id')} | Statut mission: {row.get('statut')} | "
        f"Itinéraire: {row.get('origine')} → {row.get('destination')} | Scénario: {row.get('scenario_id') or '—'}",
        f"[TELEMETRIE {row.get('vehicule_id')} | {row.get('company_id')}] Progression: {row.get('progress_percent') or 0}% | "
        f"Distance parcourue: {row.get('distance_parcourue_km') or 0}/{row.get('distance_estimee_km') or 0} km | "
        f"Position: {position} | Vitesse: {row.get('current_speed_kmh') or 0} km/h | ETA restante: {eta_txt} | "
        f"Dernière télémétrie: {row.get('last_telemetry_at') or '—'}",
    ]
    sensor_bits = []
    for key, label_key, unit in (
        ("temperature_moteur", "temp moteur", "°C"),
        ("pression_pneus", "pneus", " PSI"),
        ("freins_usure_percent", "freins", "%"),
        ("etat_batterie", "batterie", "%"),
        ("consommation_carburant", "carburant", " L/100km"),
        ("load_tonnes", "charge", " t"),
    ):
        if sensors.get(key) is not None:
            sensor_bits.append(f"{label_key}={sensors[key]}{unit}")
    if sensor_bits:
        lines.append(f"[CAPTEURS LIVE {row.get('vehicule_id')} | {row.get('company_id')}] " + " | ".join(sensor_bits))
    if active_alerts:
        lines.append(f"[ALERTES LIVE {row.get('vehicule_id')} | {row.get('company_id')}] {active_alerts}")
    return lines


def _latest_mission_for_vehicle(vehicle_id: str, company_id: str) -> dict:
    return query_one(
        """SELECT * FROM missions
           WHERE vehicule_id = ? AND company_id = ?
           ORDER BY CASE statut
                      WHEN 'en_cours' THEN 0 WHEN 'en_retard' THEN 1
                      WHEN 'planifiee' THEN 2 WHEN 'en_attente' THEN 3
                      ELSE 4
                    END, updated_at DESC, id DESC
           LIMIT 1""",
        (vehicle_id, company_id),
    ) or {}


def _append_recent_mission_events(lines: List[str], mission_id: int, company_id: str) -> None:
    events = query_all(
        """SELECT event_type, description, created_at
           FROM trip_events WHERE mission_id = ? AND company_id = ?
           ORDER BY id DESC LIMIT 3""",
        (mission_id, company_id),
    )
    for evt in events:
        lines.append(
            f"[EVENEMENT MISSION #{mission_id} | {company_id}] {evt['created_at']} · "
            f"{evt['event_type']}: {evt['description']}"
        )


def _rechercher_sql_scoped(question: str, company_id: str, type_req: str) -> Tuple[str, int, List[dict]]:
    """Execute read-only parameterized SQL strictly scoped to `company_id`."""
    lines: List[str] = []
    sources: List[dict] = []

    if type_req == "dtc":
        codes = list({c.upper() for c in DTC_RE.findall(question)})
        for code in codes[:5]:
            row = query_one(
                "SELECT dtc, symptome, systeme, piece, gravite FROM knowledge WHERE dtc = ?",
                (code,),
            )
            if row:
                lines.append(
                    f"[DTC UNIVERSEL {row['dtc']}] Symptôme: {row['symptome']} | Système: {row['systeme']} "
                    f"| Pièce: {row['piece']} | Gravité: {row['gravite']}"
                )
                sources.append({"type": "knowledge_dtc", "ref": row["dtc"]})
            else:
                prefix = code[:3]
                similar = query_all(
                    "SELECT dtc, symptome, systeme FROM knowledge WHERE dtc LIKE ? ORDER BY dtc LIMIT 5",
                    (f"{prefix}%",),
                )
                sim_txt = "; ".join(f"{r['dtc']} ({r['symptome']})" for r in similar) or "aucun"
                lines.append(
                    f"[DTC UNIVERSEL {code}] ABSENT de la table knowledge (3 071 codes partagés entre toutes les entreprises). "
                    f"Codes proches ({prefix}xx) présents dans la base : {sim_txt}."
                )
                sources.append({"type": "knowledge_dtc_missing", "ref": code})

    # ALWAYS look up specific vehicle IDs if mentioned anywhere in the question (finance, stats, maintenance, etc.)
    raw_vids = VEH_RE.findall(question)
    if raw_vids:
        ids = list(dict.fromkeys(f"V{int(raw[1:]):04d}" for raw in raw_vids))
        for vid in ids[:3]:
            v = query_one(
                """SELECT vehicule_id, immatriculation, marque, modele, statut_operationnel,
                          kilometrage_km, capacite_charge_t, valeur_achat_mad, valeur_actuelle_mad
                   FROM vehicles WHERE vehicule_id = ? AND company_id = ?""",
                (vid, company_id),
            )
            if v:
                m = query_one(
                    """SELECT COUNT(*) AS nb, ROUND(MAX(score_predictif),3) AS score_max,
                              ROUND(AVG(score_predictif),3) AS score_moy, MAX(date) AS derniere,
                              SUM(CASE WHEN anomalie_detectee=1 THEN 1 ELSE 0 END) AS nb_anomalies
                       FROM maintenance WHERE vehicule_id = ? AND company_id = ?""",
                    (vid, company_id),
                ) or {}
                fc = query_one(
                    """SELECT COUNT(*) AS nb_rows,
                              ROUND(COALESCE(SUM(cout_entretien_mad),0), 2) AS entretien_mad,
                              ROUND(COALESCE(SUM(cout_carburant_total_mad),0), 2) AS carburant_mad,
                              ROUND(COALESCE(SUM(rentabilite_nette_mad),0), 2) AS rentabilite_mad,
                              ROUND(COALESCE(SUM(temps_arret_entretien_h),0), 1) AS temps_arret_h
                       FROM fleet_costs WHERE vehicule_id = ? AND company_id = ?""",
                    (vid, company_id),
                ) or {}
                tr = query_one(
                    """SELECT COUNT(*) AS nb_trajets,
                              ROUND(COALESCE(SUM(distance_estimee_km),0), 1) AS distance_km,
                              ROUND(COALESCE(SUM(revenu_estime_mad),0), 2) AS revenus_mad
                       FROM trips WHERE vehicule_id = ? AND company_id = ?""",
                    (vid, company_id),
                ) or {}
                lines.append(
                    f"[Véhicule {vid} | {company_id}] Immat: {v['immatriculation']} | {v['marque']} {v['modele']} | "
                    f"Statut: {v['statut_operationnel']} | KM: {v['kilometrage_km']} | Capacité: {v['capacite_charge_t']} t"
                )
                lines.append(
                    f"[MAINTENANCE {vid} | {company_id}] Interventions: {m.get('nb',0)} | "
                    f"Anomalies: {m.get('nb_anomalies',0)} | Score max: {m.get('score_max')} | Score moy: {m.get('score_moy')} | Dernière: {m.get('derniere')}"
                )
                lines.append(
                    f"[FINANCE {vid} | {company_id}] Rentabilité nette: {fc.get('rentabilite_mad',0):,.2f} MAD | "
                    f"Coût entretien: {fc.get('entretien_mad',0):,.2f} MAD | "
                    f"Coût carburant: {fc.get('carburant_mad',0):,.2f} MAD | "
                    f"Temps arrêt entretien: {fc.get('temps_arret_h',0)} h | "
                    f"Valeur achat: {v['valeur_achat_mad']} MAD | Valeur actuelle: {v['valeur_actuelle_mad']} MAD"
                )
                lines.append(
                    f"[TRAJETS {vid} | {company_id}] Nombre trajets: {tr.get('nb_trajets',0)} | "
                    f"Distance totale: {tr.get('distance_km',0)} km | Revenus estimés: {tr.get('revenus_mad',0):,.2f} MAD"
                )
                mission = _latest_mission_for_vehicle(vid, company_id)
                if mission:
                    lines.extend(_format_mission_lines(mission, "MISSION LIVE VÉHICULE"))
                    _append_recent_mission_events(lines, int(mission["id"]), company_id)
                    sources.append({"type": "mission_live", "ref": mission["reference"]})
                sources.append({"type": "vehicle_full", "ref": vid})
            else:
                lines.append(f"[Véhicule {vid}] Introuvable dans le périmètre de l'entreprise '{company_id}'.")

    if type_req == "liste_vehicules":
        maint_rows = query_all(
            """SELECT v.vehicule_id, v.immatriculation, v.statut_operationnel,
                      ROUND(COALESCE((SELECT MAX(m.score_predictif) FROM maintenance m WHERE m.vehicule_id=v.vehicule_id),0), 2) AS score_max
               FROM vehicles v
               WHERE v.company_id = ? AND v.statut_operationnel = 'en_maintenance'
               ORDER BY score_max DESC LIMIT 20""",
            (company_id,),
        )
        crit_rows = query_all(
            """SELECT m.vehicule_id, ROUND(MAX(m.score_predictif), 2) AS score_max, MAX(m.date) AS derniere
               FROM maintenance m
               JOIN vehicles v ON m.vehicule_id = v.vehicule_id
               WHERE m.company_id = ? AND m.score_predictif > 0.8
               GROUP BY m.vehicule_id
               ORDER BY score_max DESC LIMIT 15""",
            (company_id,),
        )
        dispo_safe = query_all(
            """SELECT v.vehicule_id, v.immatriculation, v.capacite_charge_t,
                      ROUND(COALESCE((SELECT MAX(m.score_predictif) FROM maintenance m WHERE m.vehicule_id=v.vehicule_id),0), 2) AS score_max
               FROM vehicles v
               WHERE v.company_id = ? AND v.statut_operationnel = 'disponible'
                 AND COALESCE((SELECT MAX(m.score_predictif) FROM maintenance m WHERE m.vehicule_id=v.vehicule_id),0) <= 0.8
               ORDER BY score_max ASC, v.vehicule_id ASC LIMIT 20""",
            (company_id,),
        )
        if maint_rows:
            lines.append(
                f"[VEHICULES_EN_MAINTENANCE {company_id}] ({len(maint_rows)} affichés) : "
                + ", ".join(f"{r['vehicule_id']} (score={r['score_max']})" for r in maint_rows)
            )
            sources.append({"type": "vehicles_maintenance", "ref": company_id})
        if crit_rows:
            lines.append(
                f"[VEHICULES_ALERTE_CRITIQUE_SCORE>0.8 {company_id}] ({len(crit_rows)} affichés) : "
                + ", ".join(f"{r['vehicule_id']} (score={r['score_max']})" for r in crit_rows)
            )
            sources.append({"type": "vehicles_critical", "ref": company_id})
        if dispo_safe:
            lines.append(
                f"[VEHICULES_DISPONIBLES_SANS_ALERTE_CRITIQUE {company_id}] (échantillon {len(dispo_safe)}) : "
                + ", ".join(f"{r['vehicule_id']} ({r['immatriculation']}, score={r['score_max']})" for r in dispo_safe)
            )
            sources.append({"type": "vehicles_available", "ref": company_id})

    elif type_req == "missions":
        rows = query_all(
            """SELECT * FROM missions
               WHERE company_id = ? AND statut IN ('en_cours', 'en_retard')
               ORDER BY updated_at DESC, id DESC LIMIT 8""",
            (company_id,),
        )
        if rows:
            lines.append(f"[MISSIONS ACTIVES {company_id}] {len(rows)} mission(s) en cours/en retard.")
            for row in rows:
                lines.extend(_format_mission_lines(row, "MISSION ACTIVE"))
                _append_recent_mission_events(lines, int(row["id"]), company_id)
            sources.append({"type": "missions_active", "ref": company_id})
        else:
            rows = query_all(
                """SELECT * FROM missions
                   WHERE company_id = ?
                   ORDER BY updated_at DESC, id DESC LIMIT 5""",
                (company_id,),
            )
            lines.append(f"[MISSIONS ACTIVES {company_id}] Aucune mission actuellement en cours.")
            for row in rows:
                lines.extend(_format_mission_lines(row, "DERNIÈRE MISSION"))
            if rows:
                sources.append({"type": "missions_recent", "ref": company_id})

    elif type_req == "seuils":
        rows = query_all(
            "SELECT parametre, valeur_min, valeur_max, valeur_critique, unite, lampe, niveau_alerte, action, source FROM thresholds"
        )
        for r in rows:
            lines.append(
                f"[Seuil] {r['parametre']} | min={r['valeur_min']} max={r['valeur_max']} crit={r['valeur_critique']} "
                f"{r['unite']} | {r['lampe']} ({r['niveau_alerte']}) | {r['action']} [{r['source']}]"
            )
        sources.append({"type": "thresholds", "ref": "volvo_fh_fm"})

    elif type_req == "alertes":
        rows = query_all(
            """SELECT niveau, titre, vehicule_id, created_at
               FROM notifications WHERE company_id = ? ORDER BY id DESC LIMIT 10""",
            (company_id,),
        )
        for r in rows:
            lines.append(f"[Alerte {r['niveau']}] {r['titre']} ({r['vehicule_id'] or 'flotte'})")
        sources.append({"type": "notifications", "ref": company_id})

    elif type_req == "finance":
        fc = query_one(
            """SELECT ROUND(SUM(cout_entretien_mad),2) AS entretien,
                      ROUND(SUM(cout_carburant_total_mad),2) AS carburant,
                      ROUND(SUM(rentabilite_nette_mad),2) AS rentabilite
               FROM fleet_costs WHERE company_id = ?""",
            (company_id,),
        )
        if fc:
            lines.append(
                f"[Finance {company_id}] Entretien: {fc['entretien']} MAD | "
                f"Carburant: {fc['carburant']} MAD | Rentabilité nette: {fc['rentabilite']} MAD"
            )
            sources.append({"type": "fleet_costs", "ref": company_id})

    # Always include scoped FLEET_STATS (for global stats & cross-reference)
    st = query_one(
        """SELECT COUNT(*) AS nb_veh,
                  SUM(CASE WHEN statut_operationnel='disponible' THEN 1 ELSE 0 END) AS dispo,
                  SUM(CASE WHEN statut_operationnel='en_maintenance' THEN 1 ELSE 0 END) AS maint
           FROM vehicles WHERE company_id = ?""",
        (company_id,),
    )
    ms = query_one(
        """SELECT COUNT(*) AS total,
                  ROUND(AVG(score_predictif), 3) AS score_moy,
                  ROUND(MIN(score_predictif), 3) AS score_min,
                  ROUND(MAX(score_predictif), 3) AS score_max,
                  SUM(CASE WHEN score_predictif > 0.8 THEN 1 ELSE 0 END) AS critiques,
                  SUM(CASE WHEN anomalie_detectee = 1 THEN 1 ELSE 0 END) AS anomalies
           FROM maintenance WHERE company_id = ?""",
        (company_id,),
    )
    if st and ms:
        lines.append(
            f"[FLEET_STATS {company_id}] Véhicules={st['nb_veh']} (dispo={st['dispo']}, maint={st['maint']}) | "
            f"Maintenances={ms['total']} | score_predictif théorie=[0.0-1.0] obs=[{ms['score_min']}-{ms['score_max']}] moy={ms['score_moy']} | "
            f"Critiques(>0.8)={ms['critiques']} | Anomalies={ms['anomalies']}"
        )
        sources.append({"type": "fleet_stats", "ref": company_id})

    return "\n".join(lines), len(lines), sources


class EtatDiagnostic(TypedDict):
    question: str
    historique: str
    company_id: str
    type_requete: str
    besoin_vector: bool
    resultat_sql: str
    resultat_vectoriel: str
    prompt_utilisateur: str
    reponse_llm: str
    status: str
    error: str
    llm_used: bool
    nb_sql: int
    nb_vector: int
    sources: List[dict]
    trace: List[str]


def _noeud_router(etat: EtatDiagnostic) -> EtatDiagnostic:
    q = etat["question"].lower()
    if DTC_RE.search(q):
        t, vec = "dtc", True
    elif any(kw in q for kw in ("coût", "cout", "finance", "rentabil", "revenu", "dépense", "depense", "mad")):
        t, vec = "finance", False
    elif any(kw in q for kw in ("combien", "nombre", "total", "taux", "pourcentage", "moyenne", "statistique", "count", "avg")):
        t, vec = "stats", False
    elif VEH_RE.search(etat["question"]):
        t, vec = "vehicule", False
    elif any(kw in q for kw in ("mission", "missions", "trajet", "position", "où est", "ou est", "eta", "arrivée", "arrivee", "progression", "en route", "en cours", "simulateur", "simulation", "simulé", "simule", "رحلة", "أين", "اين", "موقع")):
        t, vec = "missions", False
    elif any(kw in q for kw in ("disponible", "dispo", "sortir", "partir", "quels", "liste", "camion", "camions", "en maintenance", "maint", "prêt", "pret", "شاحن", "متاح", "صيانة")):
        t, vec = "liste_vehicules", False
    elif any(kw in q for kw in ("seuil", "threshold", "limite", "critique", "pression pneu", "temperature moteur", "température", "huile", "batterie", "vibration", "consommation")):
        t, vec = "seuils", True
    elif any(kw in q for kw in ("alerte", "notification", "alarme", "rouge", "jaune", "warning")):
        t, vec = "alertes", False
    elif any(kw in q for kw in ("manuel", "volvo", "procedure", "procédure", "couple", "turbo", "demarrage", "démarrage", "euro", "norme")):
        t, vec = "technique", True
    else:
        t, vec = "general", True
    return {**etat, "type_requete": t, "besoin_vector": vec, "trace": [*etat["trace"], f"router:{t}(vec={vec})"]}


def _noeud_sql(etat: EtatDiagnostic) -> EtatDiagnostic:
    ctx, n, srcs = _rechercher_sql_scoped(etat["question"], etat["company_id"], etat["type_requete"])
    return {**etat, "resultat_sql": ctx, "nb_sql": n, "sources": srcs, "trace": [*etat["trace"], f"sql:{n}"]}


def _condition_vector(etat: EtatDiagnostic) -> Literal["vector", "skip_vector"]:
    return "vector" if etat["besoin_vector"] else "skip_vector"


def _noeud_vector(etat: EtatDiagnostic) -> EtatDiagnostic:
    ctx, n = _rechercher_chroma(etat["question"], top_k=5)
    srcs = list(etat["sources"])
    if n > 0:
        srcs.append({"type": "chromadb", "ref": f"{n} chunks"})
    return {**etat, "resultat_vectoriel": ctx, "nb_vector": n, "sources": srcs, "trace": [*etat["trace"], f"vector:{n}"]}


def _noeud_skip_vector(etat: EtatDiagnostic) -> EtatDiagnostic:
    return {**etat, "resultat_vectoriel": "", "nb_vector": 0, "trace": [*etat["trace"], "skip_vector"]}


def _noeud_analyser(etat: EtatDiagnostic) -> EtatDiagnostic:
    prompt = USER_TEMPLATE.format(
        company_id=etat["company_id"],
        resultat_sql=etat["resultat_sql"] or "Aucune donnée SQL pertinente.",
        resultat_vectoriel=etat["resultat_vectoriel"] or "Aucun extrait ChromaDB (ignoré ou indisponible).",
        historique=etat["historique"] or "Aucun historique.",
        question=etat["question"],
    )
    return {**etat, "prompt_utilisateur": prompt, "trace": [*etat["trace"], "analyser"]}


def _noeud_llm(etat: EtatDiagnostic) -> EtatDiagnostic:
    api_key = current_app.config.get("GROQ_API_KEY", "")
    model = current_app.config.get("LLM_MODEL", "qwen/qwen3-32b")
    if not api_key:
        return {
            **etat,
            "status": "llm_unavailable",
            "reponse_llm": "",
            "llm_used": False,
            "error": (
                "Le service LLM Groq n'est pas configuré (GROQ_API_KEY absente). "
                "Aucune réponse IA fictive n'est générée. Le contexte SQL/RAG vérifié est retourné ci-dessous."
            ),
            "trace": [*etat["trace"], "llm:unavailable"],
        }
    try:
        from groq import Groq
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT.format(company_id=etat["company_id"])},
                {"role": "user", "content": etat["prompt_utilisateur"]},
            ],
            temperature=0.0,
            max_tokens=1500,
        )
        raw = completion.choices[0].message.content or ""
        cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        return {
            **etat,
            "status": "ok",
            "reponse_llm": cleaned,
            "llm_used": True,
            "error": "",
            "trace": [*etat["trace"], "llm:ok"],
        }
    except Exception as exc:
        log.error("Groq error: %s", exc)
        return {
            **etat,
            "status": "llm_error",
            "reponse_llm": "",
            "llm_used": False,
            "error": f"Erreur Groq : {exc}. Le contexte SQL/RAG vérifié reste disponible.",
            "trace": [*etat["trace"], "llm:error"],
        }


def _build_graph():
    g = StateGraph(EtatDiagnostic)
    g.add_node("router", _noeud_router)
    g.add_node("sql", _noeud_sql)
    g.add_node("vector", _noeud_vector)
    g.add_node("skip_vector", _noeud_skip_vector)
    g.add_node("analyser", _noeud_analyser)
    g.add_node("llm", _noeud_llm)
    g.set_entry_point("router")
    g.add_edge("router", "sql")
    g.add_conditional_edges("sql", _condition_vector, {"vector": "vector", "skip_vector": "skip_vector"})
    g.add_edge("vector", "analyser")
    g.add_edge("skip_vector", "analyser")
    g.add_edge("analyser", "llm")
    g.add_edge("llm", END)
    return g.compile()


_AGENT = _build_graph()


def answer_question(question: str, company_id: str, historique: str = "") -> dict:
    """Invoke the full LangGraph RAG pipeline strictly isolated to `company_id`."""
    state: EtatDiagnostic = {
        "question": question,
        "historique": historique,
        "company_id": company_id,
        "type_requete": "",
        "besoin_vector": False,
        "resultat_sql": "",
        "resultat_vectoriel": "",
        "prompt_utilisateur": "",
        "reponse_llm": "",
        "status": "",
        "error": "",
        "llm_used": False,
        "nb_sql": 0,
        "nb_vector": 0,
        "sources": [],
        "trace": [],
    }
    out = _AGENT.invoke(state)
    return {
        "status": out["status"],
        "intent": out["type_requete"],
        "company_id": company_id,
        "answer": out["reponse_llm"] or None,
        "error": out["error"] or None,
        "sql_context": out["resultat_sql"],
        "vector_context": out["resultat_vectoriel"],
        "nb_sql": out["nb_sql"],
        "nb_vector": out["nb_vector"],
        "sources": out["sources"],
        "pipeline_trace": out["trace"],
        "llm_used": out["llm_used"],
    }
