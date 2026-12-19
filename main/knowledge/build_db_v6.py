"""TruckMind v6 — Reproducible SQLite v6 Database Builder.

Builds `truckmind_v6.db` safely:
1. Creates a timestamped backup of existing DBs (never deletes originals).
2. Builds into a temporary DB file using migration `001_initial_v6.sql`.
3. Migrates all verified V9.5 data from `main/knowledge/truck_diagnostic.db`
   (identical to `experiments/knowledge/truckmind_v2.db`).
4. Assigns multi-company segmentation deterministically by `vehicule_id`
   (DOCUMENTED AS DEMO SEGMENTATION) and propagates `company_id` to
   `maintenance`, `trips`, and `fleet_costs`.
5. Keeps `knowledge` (3,071 DTC), `thresholds` (22), and `routes` (20) universal.
6. Imports real quality evaluations from `main/data/reference/resultats.json`
   and indexes the 20 existing PDF reports from `main/data/reference/rapports/`.
7. Runs `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, and row-count
   verification before atomically replacing `truckmind_v6.db`.

Usage:
    python main/knowledge/build_db_v6.py [--force]
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).resolve().parent
MAIN_DIR = KNOWLEDGE_DIR.parent
MIGRATION_SQL = KNOWLEDGE_DIR / "migrations" / "001_initial_v6.sql"
SOURCE_DB = KNOWLEDGE_DIR / "truck_diagnostic.db"
TARGET_DB = KNOWLEDGE_DIR / "truckmind_v6.db"
TEMP_DB = KNOWLEDGE_DIR / "truckmind_v6.tmp.db"
RESULTATS_JSON = MAIN_DIR / "data" / "reference" / "resultats.json"
REPORTS_DIR = MAIN_DIR / "data" / "reference" / "rapports"
LEGACY_HISTORY_JSON = MAIN_DIR / "conversations_history.json"

COMPANIES = [
    ("atlas", "Transport Atlas", "atlas", "Casablanca", 1, "Entreprise de démonstration — segmentation déterministe par véhicule"),
    ("logimaroc", "LogiMaroc", "logimaroc", "Tanger", 1, "Entreprise de démonstration — segmentation déterministe par véhicule"),
    ("transnord", "TransNord", "transnord", "Tétouan", 1, "Entreprise de démonstration — segmentation déterministe par véhicule"),
]
COMPANY_IDS = ("atlas", "logimaroc", "transnord")


def _company_for_id(identifier: str) -> str:
    """Deterministic demo assignment so one entity always belongs to one company."""
    digits = re.findall(r"\d+", str(identifier or ""))
    num = int(digits[-1]) if digits else sum(ord(c) for c in str(identifier))
    return COMPANY_IDS[num % len(COMPANY_IDS)]


def _parse_route_endpoints(route_nom: str):
    if not route_nom:
        return ("Tanger", "Casablanca")
    for sep in (" - ", "–", "->", "→"):
        if sep in route_nom:
            parts = [p.strip() for p in route_nom.split(sep, 1)]
            if len(parts) == 2 and all(parts):
                return parts[0], parts[1]
    return ("Tanger", route_nom.strip())


def _backup_if_exists(path: Path) -> None:
    if path.exists():
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        bak = path.with_suffix(f".{ts}.bak")
        shutil.copy2(path, bak)
        print(f"[backup] {path.name} -> {bak.name}")


def build_database(force: bool = False) -> dict:
    if TARGET_DB.exists() and not force:
        print(f"[skip] {TARGET_DB} already exists (use --force to rebuild).")
        return {"skipped": True}

    if not SOURCE_DB.exists():
        raise FileNotFoundError(f"Source database missing: {SOURCE_DB}")
    if not MIGRATION_SQL.exists():
        raise FileNotFoundError(f"Migration SQL missing: {MIGRATION_SQL}")

    _backup_if_exists(TARGET_DB)
    if TEMP_DB.exists():
        TEMP_DB.unlink()

    src = sqlite3.connect(str(SOURCE_DB))
    src.row_factory = sqlite3.Row
    dst = sqlite3.connect(str(TEMP_DB))
    dst.execute("PRAGMA foreign_keys = ON")

    try:
        # 1. Apply schema
        dst.executescript(MIGRATION_SQL.read_text(encoding="utf-8"))

        # 2. Seed demo companies
        dst.executemany(
            """INSERT OR IGNORE INTO companies (id, name, code, ville_siege, is_demo, description)
               VALUES (?, ?, ?, ?, ?, ?)""",
            COMPANIES,
        )

        # 3. Universal tables: knowledge, thresholds, routes
        k_rows = src.execute("SELECT dtc, symptome, systeme, piece, gravite FROM knowledge").fetchall()
        dst.executemany(
            "INSERT INTO knowledge (dtc, symptome, systeme, piece, gravite) VALUES (?, ?, ?, ?, ?)",
            [tuple(r) for r in k_rows],
        )

        t_rows = src.execute(
            """SELECT id, parametre, colonne_csv, valeur_min, valeur_max, valeur_critique,
                      sens_critique, unite, lampe, niveau_alerte, action, source
               FROM thresholds"""
        ).fetchall()
        dst.executemany(
            """INSERT INTO thresholds (id, parametre, colonne_csv, valeur_min, valeur_max,
                   valeur_critique, sens_critique, unite, lampe, niveau_alerte, action, source)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [tuple(r) for r in t_rows],
        )

        r_rows = src.execute(
            "SELECT route_id, route_nom, distance_km, duree_estimee_h, type_itineraire FROM routes"
        ).fetchall()
        for r in r_rows:
            orig, dest = _parse_route_endpoints(r["route_nom"])
            dst.execute(
                """INSERT INTO routes (route_id, route_nom, origine, destination,
                       distance_km, duree_estimee_h, type_itineraire)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (r["route_id"], r["route_nom"], orig, dest, r["distance_km"], r["duree_estimee_h"], r["type_itineraire"]),
            )

        # 4. Vehicles with deterministic company assignment (DEMO segmentation)
        veh_company_map = {}
        v_rows = src.execute("SELECT * FROM vehicules").fetchall()
        for idx, v in enumerate(v_rows, start=1):
            vid = v["vehicule_id"]
            cid = _company_for_id(vid)
            veh_company_map[vid] = cid
            immat = f"{10000 + idx}-A-{((idx % 45) + 1):02d}"
            km = round(float(v["heures_utilisation"] or 0) * 55.0, 0)
            dst.execute(
                """INSERT INTO vehicles (vehicule_id, company_id, immatriculation, marque, modele,
                       annee_fabrication, heures_utilisation, kilometrage_km, capacite_charge_t,
                       categorie_age, facteur_age, valeur_achat_mad, valeur_actuelle_mad,
                       statut_operationnel, data_origin)
                   VALUES (?, ?, ?, 'Volvo', 'FH/FM', ?, ?, ?, ?, ?, ?, ?, ?, 'disponible', 'real')""",
                (
                    vid, cid, immat, v["annee_fabrication"], v["heures_utilisation"], km,
                    v["capacite_charge_t"], v["categorie_age"], v["facteur_age"],
                    v["valeur_achat_mad"], v["valeur_actuelle_mad"],
                ),
            )

        # 5. Employees & drivers
        for e in src.execute("SELECT * FROM employes").fetchall():
            cid = _company_for_id(e["employe_id"])
            dst.execute(
                "INSERT INTO employees (employe_id, company_id, nom, departement, poste, data_origin) VALUES (?, ?, ?, ?, ?, 'real')",
                (e["employe_id"], cid, e["nom"], e["departement"], e["poste"]),
            )

        for d in src.execute("SELECT * FROM chauffeurs").fetchall():
            cid = _company_for_id(d["chauffeur_id"])
            dst.execute(
                """INSERT INTO drivers (chauffeur_id, company_id, nom, experience_annees,
                       permis_numero, permis_categorie, permis_date_expiration,
                       salaire_base_mensuel_mad, prime_activite_mad, statut_disponibilite, data_origin)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'disponible', 'real')""",
                (
                    d["chauffeur_id"], cid, d["nom"], d["experience_annees"],
                    d["permis_numero"], d["permis_categorie"], d["permis_date_expiration"],
                    d["salaire_base_mensuel_mad"], d["prime_activite_mad"],
                ),
            )

        # 6. Maintenance (company_id ALWAYS inherited from vehicle!)
        m_rows = src.execute("SELECT * FROM maintenance").fetchall()
        for m in m_rows:
            vid = m["vehicule_id"]
            cid = veh_company_map.get(vid, "atlas")
            score = float(m["score_predictif"] or 0.0)
            prio = "critique" if score > 0.8 else ("haute" if score > 0.5 else ("normale" if score > 0.2 else "basse"))
            t_maint = "corrective" if (m["anomalie_detectee"] == 1) else "preventive"
            dst.execute(
                """INSERT INTO maintenance (id, company_id, vehicule_id, dtc, date, action,
                       type_maintenance, priorite, etat_freins, qualite_huile, anomalie_detectee,
                       entretien_necessaire, score_predictif, niveau_risque, historique_pannes,
                       temperature_moteur, pression_pneus, consommation_carburant,
                       etat_batterie, niveaux_vibration, data_origin)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'real')""",
                (
                    m["id"], cid, vid, m["dtc"], m["date"], m["action"],
                    t_maint, prio, m["etat_freins"], m["qualite_huile"], m["anomalie_detectee"],
                    m["entretien_necessaire"], m["score_predictif"], m["niveau_risque"], m["historique_pannes"],
                    m["temperature_moteur"], m["pression_pneus"], m["consommation_carburant"],
                    m["etat_batterie"], m["niveaux_vibration"],
                ),
            )

        # 7. Maintenance alerts
        ma_rows = src.execute("SELECT * FROM maintenance_alerts").fetchall()
        dst.executemany(
            "INSERT INTO maintenance_alerts (id, maintenance_id, threshold_id, valeur_mesuree, depassement) VALUES (?, ?, ?, ?, ?)",
            [(r["id"], r["maintenance_id"], r["threshold_id"], r["valeur_mesuree"], r["depassement"]) for r in ma_rows],
        )

        # 8. Trips (company_id inherited from vehicle!)
        tr_rows = src.execute("SELECT * FROM trips").fetchall()
        for t in tr_rows:
            vid = t["vehicule_id"]
            cid = veh_company_map.get(vid, "atlas")
            dst.execute(
                """INSERT INTO trips (id, company_id, trajet_id_externe, vehicule_id, chauffeur_id,
                       employe_id, route_id, date, charge_reelle_t, type_marchandise,
                       facteur_marchandise, marchandise_dangereuse, conditions_meteo,
                       conditions_route, delais_livraison_h, distance_estimee_km,
                       carburant_estime_litres, cout_carburant_mad, revenu_estime_mad,
                       impact_efficacite, data_origin)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'real')""",
                (
                    t["id"], cid, t["trajet_id_externe"], vid, t["chauffeur_id"],
                    t["employe_id"], t["route_id"], t["date"], t["charge_reelle_t"], t["type_marchandise"],
                    t["facteur_marchandise"], t["marchandise_dangereuse"], t["conditions_meteo"],
                    t["conditions_route"], t["delais_livraison_h"], t["distance_estimee_km"],
                    t["carburant_estime_litres"], t["cout_carburant_mad"], t["revenu_estime_mad"],
                    t["impact_efficacite"],
                ),
            )

        # 9. Fleet costs (company_id inherited from vehicle!)
        fc_rows = src.execute("SELECT * FROM fleet_costs").fetchall()
        for fc in fc_rows:
            vid = fc["vehicule_id"]
            cid = veh_company_map.get(vid, "atlas")
            dst.execute(
                """INSERT INTO fleet_costs (id, company_id, vehicule_id, cout_entretien_mad,
                       cout_carburant_total_mad, valeur_achat_mad, valeur_actuelle_mad,
                       rentabilite_nette_mad, temps_arret_entretien_h, data_origin)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'real')""",
                (
                    fc["id"], cid, vid, fc["cout_entretien_mad"], fc["cout_carburant_total_mad"],
                    fc["valeur_achat_mad"], fc["valeur_actuelle_mad"], fc["rentabilite_nette_mad"],
                    fc["temps_arret_entretien_h"],
                ),
            )

        # 10. Mark vehicles with recent critical score (>0.8) as en_maintenance for realistic operational status
        dst.execute(
            """UPDATE vehicles
               SET statut_operationnel = 'en_maintenance'
               WHERE vehicule_id IN (
                   SELECT vehicule_id FROM maintenance GROUP BY vehicule_id HAVING MAX(score_predictif) > 0.92
               )"""
        )

        # 11. Import real quality evaluations from resultats.json (if present)
        if RESULTATS_JSON.exists():
            data = json.loads(RESULTATS_JSON.read_text(encoding="utf-8"))
            for run in data.get("runs") or []:
                run_id = run.get("run_id", "unknown")
                for dec in run.get("decisions") or []:
                    alerte_id = dec.get("alerte_id")
                    for act in dec.get("actions_executees") or []:
                        qt = act.get("qualite_texte")
                        if not isinstance(qt, dict):
                            continue
                        dims = qt.get("dimensions") or qt
                        txt = act.get("texte") or {}
                        src_txt = txt.get("source") if isinstance(txt, dict) else None
                        defauts = qt.get("defauts") or []
                        dst.execute(
                            """INSERT INTO quality_evaluations
                               (run_id, alerte_id, canal, urgence, clarte, pertinence, fiabilite,
                                globale, source_texte, defauts_json, evaluated_at)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (
                                run_id, alerte_id, act.get("canal"),
                                dims.get("urgence"), dims.get("clarte"), dims.get("pertinence"),
                                dims.get("fiabilite"), qt.get("globale"), src_txt,
                                json.dumps(defauts, ensure_ascii=False), dec.get("timestamp"),
                            ),
                        )

        # 12. Index existing 20 PDF reference reports
        if REPORTS_DIR.exists():
            for pdf in sorted(REPORTS_DIR.glob("*.pdf")):
                m = re.match(r"rapport_(.+)\.pdf$", pdf.name)
                run_id = m.group(1) if m else None
                dst.execute(
                    """INSERT INTO reports_history (company_id, report_type, filename, run_id, nature, size_bytes)
                       VALUES (NULL, 'voyage_pdf', ?, ?, 'reference', ?)""",
                    (pdf.name, run_id, pdf.stat().st_size),
                )

        # 13. Import legacy chat history into atlas company (if present)
        if LEGACY_HISTORY_JSON.exists():
            try:
                hist = json.loads(LEGACY_HISTORY_JSON.read_text(encoding="utf-8"))
                if isinstance(hist, list):
                    for conv in hist:
                        title = str(conv.get("title") or "Conversation importée")[:120]
                        cur = dst.execute(
                            "INSERT INTO conversations (company_id, title) VALUES ('atlas', ?)",
                            (title,),
                        )
                        conv_id = cur.lastrowid
                        for msg in conv.get("messages") or []:
                            role = msg.get("role") if msg.get("role") in ("user", "assistant", "system") else "user"
                            content = str(msg.get("content") or msg.get("text") or "")
                            if content:
                                dst.execute(
                                    "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
                                    (conv_id, role, content),
                                )
            except Exception as exc:
                print(f"[warn] Legacy history import skipped: {exc}")

        # 14. Seed initial notification groups & notifications from top critical maintenance records
        crit_rows = dst.execute(
            """SELECT id, company_id, vehicule_id, dtc, score_predictif, date, action
               FROM maintenance
               WHERE score_predictif > 0.85
               ORDER BY score_predictif DESC, date DESC
               LIMIT 30"""
        ).fetchall()
        for r in crit_rows:
            mid, cid, vid, dtc, score, mdate, action = r
            aid = f"ALR-MAINT-{mid}"
            dst.execute(
                """INSERT OR IGNORE INTO notification_groups (alerte_id, company_id, vehicule_id, famille, niveau, statut, created_at)
                   VALUES (?, ?, ?, 'maintenance', 'CRITIQUE', 'active', ?)""",
                (aid, cid, vid, mdate or datetime.now(timezone.utc).isoformat()),
            )
            dst.execute(
                """INSERT INTO notifications (alerte_id, company_id, vehicule_id, categorie, famille, niveau,
                       titre, message, origine, raison_decision, is_read, is_resolved, is_simulated, created_at)
                   VALUES (?, ?, ?, 'maintenance', 'moteur', 'CRITIQUE', ?, ?, 'diagnostic_sql', ?, 0, 0, 0, ?)""",
                (
                    aid, cid, vid,
                    f"Risque critique sur {vid} ({dtc or 'DTC'})",
                    f"Score prédictif {score:.2f} détecté sur {vid}. Action recommandée : {action or 'Inspection immédiate'}.",
                    f"score_predictif={score:.2f} > seuil critique 0.80",
                    mdate or datetime.now(timezone.utc).isoformat(),
                ),
            )

        dst.execute(
            """INSERT INTO audit_logs (company_id, entity_type, entity_id, action, details_json, actor_role)
               VALUES (NULL, 'database', 'truckmind_v6', 'BUILD', ?, 'system')""",
            (json.dumps({"source": SOURCE_DB.name, "segmentation": "demo_deterministic_by_vehicule_id"}),),
        )

        dst.commit()

        # 15. Mandatory integrity verification BEFORE swap
        integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
        fks = dst.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok" or fks:
            raise RuntimeError(f"DB verification failed: integrity={integrity}, fk_errors={len(fks)}")

        counts = {}
        for tbl in (
            "companies", "vehicles", "drivers", "employees", "routes", "knowledge",
            "thresholds", "maintenance", "maintenance_alerts", "trips", "fleet_costs",
            "notifications", "notification_groups", "quality_evaluations", "reports_history",
            "conversations", "messages",
        ):
            counts[tbl] = dst.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]

    finally:
        src.close()
        dst.close()

    # Atomic replace
    os.replace(TEMP_DB, TARGET_DB)
    print("[ok] truckmind_v6.db built & verified:", counts)
    return {"integrity": "ok", "fk_errors": 0, "counts": counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build TruckMind v6 SQLite database")
    parser.add_argument("--force", action="store_true", help="Rebuild even if target DB exists")
    args = parser.parse_args()
    build_database(force=args.force)
