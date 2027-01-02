"""QA Tests for Global Three-Role Architecture (Farmer, Operator, Admin) & Strict RBAC Isolation."""
import os
import shutil
import unittest
from unittest.mock import patch

import agristore_db as ag_db
from db import get_connection
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestRoleBasedArchitecture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_rbac_test.db")
        cls.client = cls.app.test_client()

        import app as krishi_app
        krishi_app.create_user("r_farmer1", "Pass123!", "f1@example.com")
        krishi_app.create_user("r_farmer2", "Pass123!", "f2@example.com")
        krishi_app.create_user("r_op_multi", "Pass123!", "om@example.com")
        krishi_app.create_user("r_op_single", "Pass123!", "os@example.com")

        conn = get_connection(cls.users_db)
        cls.f1_id = conn.execute("SELECT id FROM users WHERE username='r_farmer1'").fetchone()[0]
        cls.f2_id = conn.execute("SELECT id FROM users WHERE username='r_farmer2'").fetchone()[0]
        cls.opm_id = conn.execute("SELECT id FROM users WHERE username='r_op_multi'").fetchone()[0]
        cls.ops_id = conn.execute("SELECT id FROM users WHERE username='r_op_single'").fetchone()[0]
        conn.close()

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()
            with cls.client.session_transaction() as s:
                s["user_id"] = "admin"; s["username"] = "admin"; s["is_admin"] = True; s["active_role"] = "admin"

            cls.wh1 = cls.client.post("/api/agristore/admin/warehouses", json={"code": "RB-1", "name": "Bantwal WH", "location": "Bantwal", "district": "DK"}).get_json()["warehouse"]["id"]
            cls.wh2 = cls.client.post("/api/agristore/admin/warehouses", json={"code": "RB-2", "name": "Puttur WH", "location": "Puttur", "district": "DK"}).get_json()["warehouse"]["id"]
            cls.wh3 = cls.client.post("/api/agristore/admin/warehouses", json={"code": "RB-3", "name": "Sullia WH", "location": "Sullia", "district": "DK"}).get_json()["warehouse"]["id"]

            # Assign op_multi to wh1 and wh2 (active), and wh3 (inactive); assign op_single to wh3 (active)
            cls.client.post("/api/agristore/admin/staff", json={"action": "assign", "warehouse_id": cls.wh1, "krishisense_user_id": cls.opm_id, "username": "r_op_multi", "role": "operator"})
            cls.client.post("/api/agristore/admin/staff", json={"action": "assign", "warehouse_id": cls.wh2, "krishisense_user_id": cls.opm_id, "username": "r_op_multi", "role": "operator"})
            s3 = cls.client.post("/api/agristore/admin/staff", json={"action": "assign", "warehouse_id": cls.wh3, "krishisense_user_id": cls.opm_id, "username": "r_op_multi", "role": "operator"}).get_json()["staff_id"]
            cls.client.post("/api/agristore/admin/staff", json={"action": "toggle", "staff_id": s3, "status": "inactive"})
            cls.client.post("/api/agristore/admin/staff", json={"action": "assign", "warehouse_id": cls.wh3, "krishisense_user_id": cls.ops_id, "username": "r_op_single", "role": "operator"})
            cls.client.get("/logout")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_01_root_displays_three_role_cards_and_logout_returns_to_root(self):
        html = self.client.get("/").get_data(as_text=True)
        for label in ["Farmer", "Operator", "Admin", "/login/farmer", "/login/operator", "/login/admin"]:
            self.assertIn(label, html)

        r_out = self.client.get("/logout")
        self.assertEqual(r_out.status_code, 302)
        self.assertTrue(r_out.location.endswith("/"))

    def test_02_farmer_flow_and_frontend_role_tampering_rejected(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            # Farmer trying to log in as Admin or Operator must be denied (403)
            self.assertEqual(self.client.post("/login/admin", data={"username": "r_farmer1", "password": "Pass123!"}).status_code, 403)
            self.assertEqual(self.client.post("/login/operator", data={"username": "r_farmer1", "password": "Pass123!"}).status_code, 403)
            # Tampering selected_role in POST /login is also rejected (403)
            self.assertEqual(self.client.post("/login", data={"username": "r_farmer1", "password": "Pass123!", "selected_role": "admin"}).status_code, 403)

            # Valid Farmer login -> /farmer/applications (2 cards)
            r = self.client.post("/login/farmer", data={"username": "r_farmer1", "password": "Pass123!"}, follow_redirects=True)
            self.assertEqual(r.status_code, 200)
            html = r.get_data(as_text=True)
            self.assertIn("KrishiSense AI", html)
            self.assertIn("KrishiSense AgriStore", html)

            # Farmer can open KrishiSense AI and AgriStore Farmer Portal
            self.assertEqual(self.client.get("/dashboard").status_code, 200)
            self.assertEqual(self.client.get("/agristore/farmer").status_code, 200)

            # Farmer blocked from Operator & Admin routes/APIs
            self.assertEqual(self.client.get("/operator/dashboard").status_code, 403)
            self.assertEqual(self.client.get(f"/operator/warehouse/{self.wh1}").status_code, 403)
            self.assertEqual(self.client.get("/admin/applications").status_code, 403)
            self.assertEqual(self.client.get("/admin/monitoring").status_code, 403)
            self.assertEqual(self.client.get("/api/admin/global-monitoring").status_code, 403)

    def test_03_operator_workspace_multi_warehouse_and_strict_isolation(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            r = self.client.post("/login/operator", data={"username": "r_op_multi", "password": "Pass123!"}, follow_redirects=True)
            self.assertEqual(r.status_code, 200)
            html = r.get_data(as_text=True)
            self.assertIn("Welcome to Warehouse Operations", html)
            self.assertIn("Bantwal WH", html)
            self.assertIn("Puttur WH", html)
            self.assertNotIn("Sullia WH", html)  # Inactive assignment must NOT appear
            self.assertNotIn("Open KrishiSense", html)  # No Farmer cards

            # Operator can open assigned wh1 & wh2, blocked from unassigned wh3 (403)
            self.assertEqual(self.client.get(f"/operator/warehouse/{self.wh1}").status_code, 200)
            self.assertEqual(self.client.get(f"/operator/warehouse/{self.wh2}").status_code, 200)
            self.assertEqual(self.client.get(f"/operator/warehouse/{self.wh3}").status_code, 403)

            # Operator blocked from Farmer selection & Admin APIs
            self.assertEqual(self.client.get("/farmer/applications").status_code, 403)
            self.assertEqual(self.client.get("/admin/applications").status_code, 403)
            self.assertEqual(self.client.get("/api/admin/global-monitoring").status_code, 403)
            self.assertEqual(self.client.post("/api/agristore/admin/rates", json={"crop_name": "Rice", "storage_type_code": "dry", "rate_per_bag_day": "1.0"}).status_code, 403)

    def test_04_admin_workspace_and_global_monitoring(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            r = self.client.post("/login/admin", data={"username": "admin123", "password": "admin123"}, follow_redirects=True)
            self.assertEqual(r.status_code, 200)
            html = r.get_data(as_text=True)
            self.assertIn("KrishiSense AI Admin", html)
            self.assertIn("KrishiSense AgriStore Admin", html)
            self.assertIn("Global Platform Monitoring", html)

            self.assertEqual(self.client.get("/admin/monitoring").status_code, 200)
            gm = self.client.get("/api/admin/global-monitoring")
            self.assertEqual(gm.status_code, 200)
            data = gm.get_json()
            self.assertGreaterEqual(data["ai"]["farmers_count"], 4)
            self.assertEqual(len(data["agristore"]["warehouses"]), 3)
            self.assertGreaterEqual(len(data["agristore"]["operators"]), 3)

    def test_05_unauthenticated_protection_and_kannada_keys(self):
        self.client.get("/logout")
        for protected_api in ["/api/admin/global-monitoring", "/api/agristore/farmer/payments", "/api/agristore/operator/cash-collections"]:
            self.assertEqual(self.client.get(protected_api).status_code, 401)
        lang_js = open("static/js/lang-toggle.js", "r", encoding="utf-8").read()
        for k in ["role.chooseTitle", "op.welcomeTitle", "adm.chooseTitle"]:
            self.assertIn(k, lang_js)


if __name__ == "__main__":
    unittest.main()
