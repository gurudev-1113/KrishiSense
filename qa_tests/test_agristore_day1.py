"""Day 1 Foundation QA Tests for KrishiSense AgriStore & Application Selection."""
import os
import shutil
import sqlite3
import unittest
from unittest.mock import patch

import agristore_db as ag_db
import blueprints.warehouse_module as wm
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAgriStoreDay1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_test.db")
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_01_unauthenticated_blocked(self):
        self.client.get("/logout")
        for path in ("/select-application", "/agristore", "/agristore/operator", "/agristore/admin"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 302, f"{path} should redirect when logged out")
        self.assertEqual(self.client.get("/api/agristore/status").status_code, 401)
        self.assertEqual(self.client.get("/agristore/farmer/overview").status_code, 401)

    def test_02_register_and_login_redirect_to_select_application(self):
        self.client.get("/logout")
        r_reg = self.client.post("/register", data={
            "username": "day1_farmer",
            "password": "Password123!",
            "confirm_password": "Password123!",
            "email": "day1_farmer@example.com",
        })
        self.assertEqual(r_reg.status_code, 302)
        self.assertIn("/select-application", r_reg.headers.get("Location", ""))

        r_sel = self.client.get("/select-application")
        self.assertEqual(r_sel.status_code, 200)
        html = r_sel.get_data(as_text=True)
        self.assertIn("KrishiSense AI", html)
        self.assertIn("KrishiSense AgriStore", html)
        self.assertIn("Open KrishiSense", html)
        self.assertIn("Explore AgriStore", html)
        self.assertIn('data-i18n="app.chooseTitle"', html)
        self.assertIn("ಕನ್ನಡ", html)

        self.client.get("/logout")
        r_log = self.client.post("/login", data={"username": "day1_farmer", "password": "Password123!"})
        self.assertEqual(r_log.status_code, 302)
        self.assertIn("/select-application", r_log.headers.get("Location", ""))

    def test_03_agristore_under_processing_and_switching(self):
        with self.client.session_transaction() as s:
            s["user_id"] = 10
            s["username"] = "day1_farmer"
            s["is_admin"] = False

        r_ag = self.client.get("/agristore")
        self.assertEqual(r_ag.status_code, 200)
        html = r_ag.get_data(as_text=True)
        self.assertIn("UNDER PROCESSING", html)
        self.assertIn("Back to Applications", html)

        r_st = self.client.get("/api/agristore/status")
        self.assertEqual(r_st.status_code, 200)
        self.assertEqual(r_st.get_json()["stage"], "UNDER_PROCESSING")

        # KrishiSense AI hub remains accessible
        self.assertEqual(self.client.get("/solutions").status_code, 200)

    def test_04_db_isolation_and_idempotent_16_tables(self):
        # 1) Missing AGRISTORE_DATABASE_URL stops gracefully and never falls back to KrishiSense DB
        with patch.dict(os.environ, {"AGRISTORE_DATABASE_URL": "", "AGRISTORE_TEST_SQLITE_PATH": ""}):
            st = ag_db.init_agristore_db()
            self.assertFalse(st["configured"])
            self.assertEqual(st["status"], "missing_configuration")
            with self.assertRaises(ag_db.AgriStoreConfigError):
                ag_db.get_agristore_connection()

        # 2) Same URL as DATABASE_URL is rejected
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql://u:p@host:5432/ks",
            "AGRISTORE_DATABASE_URL": "postgresql://u:p@host:5432/ks",
            "AGRISTORE_TEST_SQLITE_PATH": "",
        }):
            with self.assertRaises(ag_db.AgriStoreConfigError):
                ag_db.verify_agristore_connection()

        # 3) Isolated 16-table init & safe repeated init
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            r1 = ag_db.init_agristore_db()
            r2 = ag_db.init_agristore_db()
            self.assertTrue(r1["initialized"])
            self.assertTrue(r2["initialized"])
            conn = sqlite3.connect(self.ag_sqlite)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            conn.close()
            for t in ag_db.AGRISTORE_TABLES:
                self.assertIn(t, tables)

    def test_05_rbac_operator_and_admin_and_qr_isolation(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            ag_db.init_agristore_db()
            conn = sqlite3.connect(self.ag_sqlite)
            wh_id = ag_db.new_uuid()
            conn.execute(
                "INSERT OR IGNORE INTO warehouses (id, code, name, location, district) VALUES (?, ?, ?, ?, ?)",
                (wh_id, "WH-DK-01", "Puttur Central Store", "Puttur", "Dakshina Kannada"),
            )
            conn.execute(
                "INSERT OR IGNORE INTO warehouse_staff (id, warehouse_id, krishisense_user_id, username, role, status) VALUES (?, ?, ?, ?, ?, ?)",
                (ag_db.new_uuid(), wh_id, 77, "op_user", "operator", "active"),
            )
            conn.commit()
            conn.close()

            # Normal farmer blocked from operator & admin routes
            with self.client.session_transaction() as s:
                s["user_id"] = 88
                s["username"] = "plain_farmer"
                s["is_admin"] = False
            self.assertEqual(self.client.get("/agristore/operator").status_code, 403)
            self.assertEqual(self.client.get("/agristore/admin").status_code, 403)

            # Assigned operator allowed and restricted to assigned warehouse
            with self.client.session_transaction() as s:
                s["user_id"] = 77
                s["username"] = "op_user"
                s["is_admin"] = False
            r_op = self.client.get("/agristore/operator")
            self.assertEqual(r_op.status_code, 200)
            self.assertEqual(len(r_op.get_json()["assigned_warehouses"]), 1)
            self.assertEqual(r_op.get_json()["assigned_warehouses"][0]["warehouse_id"], wh_id)

            # Platform admin allowed
            with self.client.session_transaction() as s:
                s["user_id"] = "admin"
                s["username"] = "admin"
                s["is_admin"] = True
            self.assertEqual(self.client.get("/agristore/admin").status_code, 200)

        # Storage Lot QR token is opaque and independent
        tok = wm.generate_storage_lot_qr_token()
        self.assertTrue(tok.startswith("lot_"))
        self.assertGreater(len(tok), 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
