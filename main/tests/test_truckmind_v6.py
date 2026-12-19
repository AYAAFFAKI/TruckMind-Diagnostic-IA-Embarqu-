"""TruckMind v6 — Automated Backend & Integration Test Suite (isolated temp DB)."""
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

MAIN_DIR = Path(__file__).resolve().parent.parent
if str(MAIN_DIR) not in sys.path:
    sys.path.insert(0, str(MAIN_DIR))

from app import create_app
from app.config import TestConfig


class TruckMindV6Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        src_db = MAIN_DIR / "knowledge" / "truckmind_v6.db"
        cls.tmp_db = Path(cls._tmp.name) / "test_v6.db"
        shutil.copy2(src_db, cls.tmp_db)

        class IsolatedTestConfig(TestConfig):
            DB_PATH = cls.tmp_db
            GENERATED_REPORTS_DIR = Path(cls._tmp.name) / "generated_reports"

        cls.app = create_app(IsolatedTestConfig)
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_01_health_and_pages(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["data"]["db_companies"], 3)
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"TruckMind v6", page.data)
        self.assertIn(b"hdr-role-select", page.data)
        self.assertIn(b"hdr-company-select", page.data)
        self.assertIn(b"tm-onboarding", page.data)
        # Legacy v5 URLs remain valid entry points into the v6 SPA.
        for legacy_path in ("/simulator", "/notifications"):
            legacy = self.client.get(legacy_path)
            self.assertEqual(legacy.status_code, 200)
            self.assertIn(b"TruckMind v6", legacy.data)
        report = self.client.get("/api/report")
        self.assertEqual(report.status_code, 200)
        self.assertIn(b"Rapport Notifications", report.data)

    def test_02_db_integrity_and_volumes(self):
        conn = sqlite3.connect(str(self.tmp_db))
        self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM knowledge").fetchone()[0], 3071)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM thresholds").fetchone()[0], 22)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0], 1000)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM maintenance").fetchone()[0], 3618)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM drivers").fetchone()[0], 150)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0], 25)
        # Ensure NO vehicle has maintenance rows in another company
        leaks = conn.execute(
            """SELECT COUNT(*) FROM maintenance m
               JOIN vehicles v ON m.vehicule_id = v.vehicule_id
               WHERE m.company_id != v.company_id"""
        ).fetchone()[0]
        self.assertEqual(leaks, 0)
        conn.close()

    def test_03_companies_isolation(self):
        r_atlas = self.client.get("/api/vehicles?company=atlas&per_page=5").get_json()
        r_logi = self.client.get("/api/vehicles?company=logimaroc&per_page=5").get_json()
        atlas_ids = {v["vehicule_id"] for v in r_atlas["data"]}
        logi_ids = {v["vehicule_id"] for v in r_logi["data"]}
        self.assertTrue(atlas_ids.isdisjoint(logi_ids))
        # Invalid company rejected
        bad = self.client.get("/api/vehicles?company=unknown_corp")
        self.assertEqual(bad.status_code, 400)

    def test_04_fleet_crud(self):
        vid = "V9999"
        create = self.client.post("/api/vehicles", json={
            "company_id": "atlas", "vehicule_id": vid, "immatriculation": "99999-A-01",
            "marque": "Volvo", "modele": "FH16", "kilometrage_km": 12000, "capacite_charge_t": 36,
        })
        self.assertEqual(create.status_code, 201)
        # Duplicate rejected
        dup = self.client.post("/api/vehicles", json={"company_id": "atlas", "vehicule_id": vid})
        self.assertEqual(dup.status_code, 409)
        # Not visible from other company
        cross = self.client.get(f"/api/vehicles/{vid}?company=logimaroc")
        self.assertEqual(cross.status_code, 404)
        # Update
        upd = self.client.patch(f"/api/vehicles/{vid}", json={"company_id": "atlas", "kilometrage_km": 15000})
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.get_json()["data"]["kilometrage_km"], 15000.0)
        # Delete
        dl = self.client.delete(f"/api/vehicles/{vid}?company=atlas")
        self.assertEqual(dl.status_code, 200)

    def test_05_e2e_mission_simulator_notification_report(self):
        # Pick an available atlas vehicle
        v = self.client.get("/api/vehicles?company=atlas&statut=disponible&per_page=1").get_json()["data"][0]
        vid = v["vehicule_id"]
        # Create mission
        m_res = self.client.post("/api/missions", json={
            "company_id": "atlas", "vehicule_id": vid, "origine": "Tanger", "destination": "Casablanca",
            "charge_t": 22, "type_cargaison": "generale",
        })
        self.assertEqual(m_res.status_code, 201)
        mid = m_res.get_json()["data"]["mission"]["id"]
        # Invalid transition rejected (planifiee -> terminee directly)
        bad_tr = self.client.patch(f"/api/missions/{mid}/status", json={"company_id": "atlas", "statut": "terminee"})
        self.assertEqual(bad_tr.status_code, 409)
        # Valid transition planifiee -> en_cours
        ok_tr = self.client.patch(f"/api/missions/{mid}/status", json={"company_id": "atlas", "statut": "en_cours"})
        self.assertEqual(ok_tr.status_code, 200)
        # Side-effect-free tour estimation used by clickable vehicle cards
        est = self.client.post("/api/simulator/estimate", json={
            "company_id": "atlas", "vehicule_id": vid, "origine": "Tanger", "destination": "Casablanca",
            "charge_t": 22, "type_cargaison": "generale",
        })
        self.assertEqual(est.status_code, 200)
        self.assertEqual(est.get_json()["data"]["data_origin"], "estimated")
        self.assertIn("duree_formatee", est.get_json()["data"])
        # Start simulator with critical scenario to generate alert notification
        sc_list = self.client.get("/api/simulator/scenarios").get_json()["data"]
        self.assertGreaterEqual(len(sc_list), 9)
        sim = self.client.post("/api/simulator/start", json={
            "company_id": "atlas", "truck_id": vid, "destination": "Casablanca", "scenario_id": "perte_refroidissement",
        })
        self.assertEqual(sim.status_code, 200)
        pos = sim.get_json()["data"]["position"]
        self.assertIsInstance(pos["lat"], float)
        self.assertIsInstance(pos["lon"], float)
        self.assertEqual(sim.get_json()["data"]["data_origin"], "simulated")
        # A second estimate now uses the live critical sensors, not only historical maintenance.
        live_est = self.client.post("/api/simulator/estimate", json={
            "company_id": "atlas", "vehicule_id": vid, "origine": "Tanger", "destination": "Casablanca", "charge_t": 22,
        })
        self.assertEqual(live_est.status_code, 200)
        self.assertEqual(live_est.get_json()["data"]["risque_estime"], "Élevé")
        self.assertGreater(live_est.get_json()["data"]["cout_risques_mad"], 0)
        # Live inject another scenario onto the moving truck
        inj = self.client.post("/api/simulator/inject", json={"company_id": "atlas", "scenario_id": "crevaison_lente"})
        self.assertEqual(inj.status_code, 200)
        self.assertLessEqual(inj.get_json()["data"]["pression_pneus"], 75)
        # Check notifications include simulated alert
        notifs = self.client.get("/api/notifications?company=atlas").get_json()
        self.assertTrue(any(n["is_simulated"] == 1 for n in notifs["data"]))
        # Complete mission & check events
        self.assertEqual(
            self.client.patch(f"/api/missions/{mid}/status", json={"company_id": "atlas", "statut": "terminee"}).status_code,
            200,
        )
        evts = self.client.get(f"/api/missions/{mid}/events?company=atlas").get_json()["data"]
        self.assertGreaterEqual(len(evts), 3)

    def test_06_dtc_thresholds_finance_quality_dashboard(self):
        self.assertEqual(self.client.get("/api/dtc/P0118").status_code, 200)
        self.assertEqual(len(self.client.get("/api/thresholds").get_json()["data"]), 22)
        fin = self.client.get("/api/finance/summary?company=atlas").get_json()["data"]
        self.assertEqual(fin["currency"], "MAD")
        qual = self.client.get("/api/quality/overview").get_json()["data"]
        self.assertTrue(qual["available"])
        self.assertGreater(qual["total_evaluations"], 0)
        dash = self.client.get("/api/dashboard/overview?company=atlas").get_json()["data"]
        self.assertIn("kpis", dash)
        self.assertIn("charts", dash)
        self.assertGreater((fin.get("reference_incidents") or {}).get("total_mad") or 0, 0)
        logi = self.client.get("/api/logistics/overview?company=atlas").get_json()["data"]
        ref_logi = logi["reference_logistique"]
        self.assertEqual(ref_logi["nb_runs_reference"], 20)
        self.assertEqual(ref_logi["alertes_total"], 60)
        self.assertIsNotNone(ref_logi["pct_livraisons_a_heure_proxy"])
        self.assertIsNotNone(ref_logi["retard_moyen_min"])
        self.assertIsNotNone(ref_logi["temps_attente_moyen_min"])

    def test_07_ai_no_fake_fallback(self):
        r = self.client.post("/api/chat", json={"company_id": "atlas", "message": "Que signifie P0118 ?"})
        self.assertEqual(r.status_code, 200)
        d = r.get_json()["data"]
        self.assertEqual(d["status"], "llm_unavailable")
        self.assertFalse(d["llm_used"])
        self.assertIsNone(d["answer"])
        self.assertIn("P0118", d["sql_context"])
        self.assertTrue(any(t.startswith("router:dtc") for t in d["pipeline_trace"]))
        self.assertTrue(any(t.startswith("sql:") for t in d["pipeline_trace"]))

    def test_08_reports_generation_and_path_traversal_block(self):
        # Blocked path traversal
        bad = self.client.get("/api/reports/download/..%2F..%2F.env")
        self.assertIn(bad.status_code, (403, 404))
        # Generate real PDF
        gen = self.client.post("/api/reports/generate", json={"company_id": "atlas", "type": "flotte"})
        self.assertEqual(gen.status_code, 201)
        fname = gen.get_json()["data"]["filename"]
        dl = self.client.get(f"/api/reports/download/{fname}")
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.mimetype, "application/pdf")

    def test_09_auth_session_strict_isolation_and_chat_vehicle_ids(self):
        # Wrong password rejected
        bad = self.client.post("/api/auth/login", json={"username": "nord_finance", "password": "wrong"})
        self.assertEqual(bad.status_code, 401)
        # Valid login as TransNord Finance
        ok_login = self.client.post("/api/auth/login", json={"username": "nord_finance", "password": "NordFin@2026!"})
        self.assertEqual(ok_login.status_code, 200)
        self.assertEqual(ok_login.get_json()["data"]["user"]["company_id"], "transnord")
        # Even if client tries ?company=atlas, backend MUST enforce transnord from session
        forced = self.client.get("/api/vehicles?company=atlas&per_page=3").get_json()
        self.assertEqual(forced["meta"]["company_id"], "transnord")
        # Chat query about available trucks MUST include real vehicle IDs
        chat = self.client.post("/api/chat", json={"message": "Quels camions sont disponibles pour partir maintenant ?"})
        self.assertEqual(chat.status_code, 200)
        sql_ctx = chat.get_json()["data"]["sql_context"]
        self.assertIn("VEHICULES_DISPONIBLES_SANS_ALERTE_CRITIQUE transnord", sql_ctx)
        self.assertIn("VEHICULES_EN_MAINTENANCE transnord", sql_ctx)
        # Settings update works
        s_upd = self.client.post("/api/settings", json={"prix_gazole_mad_l": 12.5})
        self.assertEqual(s_upd.status_code, 200)
        self.assertEqual(s_upd.get_json()["data"]["params"]["prix_gazole_mad_l"], 12.5)
        # Logout
        self.client.post("/api/auth/logout")

    def test_10_vehicle_finance_sql_multitruck_pdf_and_role_notifs(self):
        # Login as atlas_manager
        self.client.post("/api/auth/login", json={"username": "atlas_manager", "password": "Atlas@2026!"})
        # Find a real atlas vehicle
        v = self.client.get("/api/vehicles?per_page=1").get_json()["data"][0]
        vid = v["vehicule_id"]
        # Specific vehicle + finance question MUST return that vehicle's individual [FINANCE vid] block
        chat = self.client.post("/api/chat", json={"message": f"Quelle est la rentabilité nette du véhicule {vid}?"})
        self.assertEqual(chat.status_code, 200)
        sql_ctx = chat.get_json()["data"]["sql_context"]
        self.assertIn(f"[FINANCE {vid} | atlas]", sql_ctx)
        self.assertIn(f"[MAINTENANCE {vid} | atlas]", sql_ctx)
        # Multi-truck fleet endpoint returns truck with color
        fl = self.client.get("/api/simulator/fleet")
        self.assertEqual(fl.status_code, 200)
        self.assertTrue(len(fl.get_json()["data"]) >= 1)
        self.assertIn("color", fl.get_json()["data"][0])
        # Generate landscape voyage PDF for that truck
        rep = self.client.post(f"/api/simulator/truck-report/{vid}")
        self.assertEqual(rep.status_code, 201)
        fname = rep.get_json()["data"]["filename"]
        dl = self.client.get(f"/api/reports/download/{fname}")
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.mimetype, "application/pdf")
        dl.close()
        # Role-scoped notifications check
        mgr_notifs = self.client.get("/api/notifications").get_json()
        self.assertEqual(mgr_notifs["meta"]["role"], "manager")
        self.client.post("/api/auth/logout")
        self.client.post("/api/auth/login", json={"username": "atlas_finance", "password": "AtlasFin@2026!"})
        fin_notifs = self.client.get("/api/notifications").get_json()
        self.assertEqual(fin_notifs["meta"]["role"], "finance")
        self.client.post("/api/auth/logout")

        # In no-login demo mode the explicit role query reproduces the same métier filtering.
        from app.db import execute_write
        with self.app.app_context():
            execute_write(
                """INSERT INTO notification_groups (alerte_id, company_id, famille, niveau, statut)
                   VALUES ('ALR-TEST-ROLE-SEC', 'atlas', 'securite', 'CRITIQUE', 'active')"""
            )
            execute_write(
                """INSERT INTO notifications (alerte_id, company_id, categorie, famille, niveau, titre, message, origine, is_read, is_resolved, is_simulated)
                   VALUES ('ALR-TEST-ROLE-SEC', 'atlas', 'securite', 'securite', 'CRITIQUE', 'Test sécurité', 'Test filtrage rôle', 'test', 0, 0, 1)"""
            )
        maint_rows = self.client.get("/api/notifications?role=maintenance").get_json()["data"]
        self.assertFalse(any(r["alerte_id"] == "ALR-TEST-ROLE-SEC" for r in maint_rows))
        logi_rows = self.client.get("/api/notifications?role=logistique").get_json()["data"]
        self.assertTrue(any(r["alerte_id"] == "ALR-TEST-ROLE-SEC" for r in logi_rows))

    def test_11_map_creates_mission_pdf_4pages_and_dtc_fallback(self):
        self.client.post("/api/auth/login", json={"username": "atlas_manager", "password": "Atlas@2026!"})
        v = self.client.get("/api/vehicles?statut=disponible&per_page=1").get_json()["data"][0]
        vid = v["vehicule_id"]
        # Launch from Map/Simulator -> must auto-create linked mission en_cours
        st = self.client.post("/api/simulator/start", json={
            "truck_id": vid, "origine": "Tanger", "destination": "Rabat", "scenario_id": "perte_refroidissement",
        })
        self.assertEqual(st.status_code, 200)
        mid = st.get_json()["data"]["mission_id"]
        self.assertIsNotNone(mid)
        missions = self.client.get("/api/missions").get_json()["data"]
        self.assertTrue(any(m["id"] == mid and m["statut"] == "en_cours" for m in missions))
        # Generate full 4-page Landscape PDF (Logistics + Sensors + Finance MAD + Alerts)
        rep = self.client.post(f"/api/simulator/truck-report/{vid}")
        self.assertEqual(rep.status_code, 201)
        fname = rep.get_json()["data"]["filename"]
        dl = self.client.get(f"/api/reports/download/{fname}")
        self.assertEqual(dl.status_code, 200)
        pdf_bytes = dl.data
        dl.close()
        from pypdf import PdfReader
        import io
        reader = PdfReader(io.BytesIO(pdf_bytes))
        self.assertEqual(len(reader.pages), 4)
        full_text = "\n".join((p.extract_text() or "") for p in reader.pages)
        self.assertIn("logistique", full_text.lower())
        self.assertIn("bilan financier", full_text.lower())
        self.assertIn("MAD", full_text)
        # Missing DTC fallback notes universal table + similar P02xx codes
        chat = self.client.post("/api/chat", json={"message": "Explique le code défaut P0299"})
        self.assertEqual(chat.status_code, 200)
        sql_ctx = chat.get_json()["data"]["sql_context"]
        self.assertIn("DTC UNIVERSEL P0299", sql_ctx)
        self.assertIn("P0200", sql_ctx)
        # Delete conversation works
        conv_id = chat.get_json()["data"]["conversation_id"]
        dl_conv = self.client.delete(f"/api/history/{conv_id}")
        self.assertEqual(dl_conv.status_code, 200)
        self.client.post("/api/auth/logout")

    def test_12_simulator_live_mission_persisted_and_chat_context(self):
        # Launch a selected truck from the simulator/map entry point.
        v = self.client.get("/api/vehicles?company=atlas&statut=disponible&per_page=1").get_json()["data"][0]
        vid = v["vehicule_id"]
        st = self.client.post("/api/simulator/start", json={
            "company_id": "atlas", "truck_id": vid, "origine": "Tanger",
            "destination": "Rabat", "scenario_id": "S01", "load_tonnes": 18,
            "type_cargaison": "refrigeree", "client_strategique": True,
        })
        self.assertEqual(st.status_code, 200)
        payload = st.get_json()["data"]
        mid = payload["mission_id"]
        self.assertIsNotNone(mid)

        # One fleet poll advances the in-memory simulator AND mirrors telemetry into SQLite.
        fleet = self.client.get("/api/simulator/fleet?company=atlas")
        self.assertEqual(fleet.status_code, 200)

        conn = sqlite3.connect(str(self.tmp_db))
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """SELECT statut, progress_percent, current_lat, current_lon, current_speed_kmh,
                      remaining_eta_h, last_telemetry_at, sensors_json, is_simulated,
                      type_cargaison, client_strategique
               FROM missions WHERE id = ?""",
            (mid,),
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["statut"], "en_cours")
        self.assertEqual(row["is_simulated"], 1)
        self.assertEqual(row["type_cargaison"], "refrigeree")
        self.assertEqual(row["client_strategique"], 1)
        self.assertGreater(row["progress_percent"], 0)
        self.assertIsNotNone(row["current_lat"])
        self.assertIsNotNone(row["current_lon"])
        self.assertGreater(row["current_speed_kmh"], 0)
        self.assertIsNotNone(row["remaining_eta_h"])
        self.assertIsNotNone(row["last_telemetry_at"])
        self.assertIn("temperature_moteur", row["sensors_json"])
        events = conn.execute(
            "SELECT event_type FROM trip_events WHERE mission_id = ? ORDER BY id ASC",
            (mid,),
        ).fetchall()
        self.assertTrue(any(e["event_type"] == "SIM_START" for e in events))
        self.assertTrue(any(e["event_type"] == "SIM_TELEMETRY_START" for e in events))
        conn.close()

        # The chat SQL/RAG context must expose the selected truck's live simulated journey.
        chat = self.client.post("/api/chat", json={
            "company_id": "atlas",
            "message": f"Où est le véhicule {vid} pendant son trajet et quel est son ETA ?",
        })
        self.assertEqual(chat.status_code, 200)
        sql_ctx = chat.get_json()["data"]["sql_context"]
        self.assertIn(f"MISSION LIVE VÉHICULE", sql_ctx)
        self.assertIn(f"Véhicule: {vid}", sql_ctx)
        self.assertIn("SIMULÉE", sql_ctx)
        self.assertIn("TELEMETRIE", sql_ctx)
        self.assertIn("ETA restante", sql_ctx)
        self.assertIn("Position:", sql_ctx)

        # Generic mission questions are routed to the company-scoped missions context too.
        chat2 = self.client.post("/api/chat", json={
            "company_id": "atlas",
            "message": "Quelles missions sont en cours actuellement ?",
        })
        self.assertEqual(chat2.status_code, 200)
        data2 = chat2.get_json()["data"]
        self.assertEqual(data2["intent"], "missions")
        self.assertIn("MISSIONS ACTIVES atlas", data2["sql_context"])

        # Resetting the simulated fleet must close the mission AND release the truck.
        reset = self.client.post("/api/simulator/reset?company=atlas")
        self.assertEqual(reset.status_code, 200)
        conn = sqlite3.connect(str(self.tmp_db))
        conn.row_factory = sqlite3.Row
        end_state = conn.execute(
            """SELECT m.statut AS mission_statut, v.statut_operationnel
               FROM missions m JOIN vehicles v ON v.vehicule_id = m.vehicule_id
               WHERE m.id = ?""",
            (mid,),
        ).fetchone()
        conn.close()
        self.assertEqual(end_state["mission_statut"], "annulee")
        self.assertEqual(end_state["statut_operationnel"], "disponible")

    def test_13_auth_logout_ui_and_finance_notification_access_regression(self):
        # The login overlay must remain escapable in demo mode and must not keep
        # a password in the DOM after it is closed or after a successful login.
        page = self.client.get("/").data.decode("utf-8")
        self.assertIn('id="auth-label"', page)
        self.assertIn('data-icon="login"', page)
        self.assertIn("Continuer en mode démonstration", page)
        self.assertIn("TM.closeLogin()", page)
        self.assertIn('role="dialog"', page)
        self.assertIn('aria-modal="true"', page)

        js = (MAIN_DIR / "static" / "js" / "v6" / "app.js").read_text(encoding="utf-8")
        self.assertIn("finance: ['dashboard','finance','notifications'", js)
        self.assertIn("this.showLogin();", js)
        self.assertIn("password.value = ''", js)
        self.assertIn("evt.key === 'Escape'", js)

        css = (MAIN_DIR / "static" / "css" / "v6.css").read_text(encoding="utf-8")
        self.assertNotIn(".tm-session-badge, #btn-logout { display: none", css)
        self.assertIn("@media (max-width: 640px)", css)

        # Finance is a notification consumer (cost/fuel/penalty alerts): the backend
        # already filters rows by role, so the SPA must not bounce finance users away
        # from the notification centre when they click the header bell.
        self.client.post("/api/auth/login", json={"username": "atlas_finance", "password": "AtlasFin@2026!"})
        notifs = self.client.get("/api/notifications")
        self.assertEqual(notifs.status_code, 200)
        self.assertEqual(notifs.get_json()["meta"]["role"], "finance")
        self.client.post("/api/auth/logout")


if __name__ == "__main__":
    unittest.main(verbosity=2)
