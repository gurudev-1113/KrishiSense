"""QA Tests for Platform Admin Developer Mode, Role Preview, and Setup Workbench."""
import os
import shutil
import unittest
from unittest.mock import patch

import agristore_db as ag_db
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAgriStoreAdminDevMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_admindev_test.db")
        cls.client = cls.app.test_client()
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_01_admin_login_and_developer_mode_access(self):
        self.client.get("/logout")
        r_log = self.client.post("/login", data={"username": "admin123", "password": "admin123"})
        self.assertEqual(r_log.status_code, 302)
        self.assertIn("/select-application", r_log.headers.get("Location", ""))

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            r_ag = self.client.get("/agristore")
            self.assertEqual(r_ag.status_code, 200)
            html = r_ag.get_data(as_text=True)
            self.assertIn("ADMIN DEVELOPER MODE", html)
            self.assertIn("AgriStore Module Development Matrix", html)

    def test_02_non_admin_blocked_from_dev_apis(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            with self.client.session_transaction() as s:
                s["user_id"] = 901
                s["username"] = "plain_farmer"
                s["is_admin"] = False
            self.assertEqual(self.client.get("/api/agristore/admin/overview").status_code, 403)
            self.assertEqual(self.client.post("/api/agristore/admin/preview-role", json={"role": "admin"}).status_code, 403)
            self.assertEqual(self.client.post("/api/agristore/admin/warehouses", json={"code": "X", "name": "X", "location": "X", "district": "X"}).status_code, 403)

            r_pub = self.client.get("/agristore")
            self.assertEqual(r_pub.status_code, 200)
            self.assertNotIn("ADMIN DEVELOPER MODE", r_pub.get_data(as_text=True))
            self.assertIn("UNDER PROCESSING", r_pub.get_data(as_text=True))

    def test_03_admin_workbench_crud_and_role_preview(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            with self.client.session_transaction() as s:
                s["user_id"] = "admin"
                s["username"] = "admin"
                s["is_admin"] = True
                s["agristore_preview_role"] = "admin"

            # Create two warehouses
            r_w1 = self.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-DEV-1", "name": "Dev Hub 1", "location": "Bantwal", "district": "Dakshina Kannada"
            })
            self.assertEqual(r_w1.status_code, 201)
            wh1 = r_w1.get_json()["warehouse"]["id"]

            r_w2 = self.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-DEV-2", "name": "Dev Hub 2", "location": "Puttur", "district": "Dakshina Kannada"
            })
            self.assertEqual(r_w2.status_code, 201)
            wh2 = r_w2.get_json()["warehouse"]["id"]

            # Create zone + racks + capacity + operator + booking
            r_z = self.client.post("/api/agristore/admin/zones", json={
                "warehouse_id": wh1, "zone_code": "Z-1", "name": "Grain Storage", "storage_type": "dry", "max_capacity_kg": 4000
            })
            self.assertEqual(r_z.status_code, 201)
            z1 = r_z.get_json()["zone_id"]

            r_rk = self.client.post("/api/agristore/admin/racks", json={
                "warehouse_id": wh1, "zone_id": z1, "row_label": "A", "count": 4, "capacity_kg": 500
            })
            self.assertEqual(r_rk.status_code, 201)
            self.assertEqual(r_rk.get_json()["created_racks"], ["A1", "A2", "A3", "A4"])

            self.assertEqual(self.client.post("/api/agristore/admin/capacity", json={
                "warehouse_id": wh1, "zone_id": z1, "total_capacity_kg": 4500, "reserved_kg": 200
            }).status_code, 200)

            r_st = self.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": wh1, "krishisense_user_id": 303, "username": "dev_op", "role": "operator"
            })
            self.assertEqual(r_st.status_code, 201)

            r_bk = self.client.post("/api/agristore/admin/bookings", json={
                "warehouse_id": wh1, "zone_id": z1, "farmer_user_id": 12, "commodity": "Rice", "requested_kg": 200, "start_date": "2026-12-31"
            })
            self.assertEqual(r_bk.status_code, 201)

            # Preview as Farmer -> blocks inventory, shows Under Processing + Exit banner
            self.assertEqual(self.client.post("/api/agristore/admin/preview-role", json={"role": "farmer"}).status_code, 200)
            self.assertEqual(self.client.get("/agristore/operator/inventory").status_code, 403)
            r_fp = self.client.get("/agristore")
            self.assertIn("Return to Admin Mode", r_fp.get_data(as_text=True))

            # Preview as Operator on WH-1 -> sees WH-1, blocked on WH-2
            self.assertEqual(self.client.post("/api/agristore/admin/preview-role", json={"role": "operator", "warehouse_id": wh1}).status_code, 200)
            r_op_whs = self.client.get("/api/agristore/inventory/warehouses").get_json()["warehouses"]
            self.assertEqual([w["id"] for w in r_op_whs], [wh1])
            self.assertEqual(self.client.get(f"/api/agristore/inventory/warehouses/{wh2}").status_code, 403)

            # Return to Admin Mode -> full access + audit logs recorded
            self.assertEqual(self.client.post("/api/agristore/admin/preview-role", json={"role": "admin"}).status_code, 200)
            ov = self.client.get("/api/agristore/admin/overview").get_json()
            actions = [a["action"] for a in ov["audit_logs"]]
            self.assertIn("preview_role:farmer", actions)
            self.assertIn("preview_role:operator", actions)
            self.assertIn("preview_role:admin", actions)


if __name__ == "__main__":
    unittest.main(verbosity=2)
