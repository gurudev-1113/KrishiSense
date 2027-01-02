"""QA Tests for Complete Platform Redesign (Farmer Hybrid, Operator 8-Section, Admin AI/Training/Features, Starting Screen Preservation)."""
import os
import shutil
import unittest
from unittest.mock import patch

import agristore_db as ag_db
from db import get_connection
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestPlatformRedesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_redesign_test.db")
        cls.client = cls.app.test_client()

        import app as krishi_app
        krishi_app.create_user("rd_farmer", "Pass123!", "rdf@example.com")
        krishi_app.create_user("rd_op", "Pass123!", "rdo@example.com")
        conn = get_connection(cls.users_db)
        cls.op_id = conn.execute("SELECT id FROM users WHERE username='rd_op'").fetchone()[0]
        conn.close()

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()
            with cls.client.session_transaction() as s:
                s["user_id"] = "admin"; s["username"] = "admin"; s["is_admin"] = True; s["active_role"] = "admin"
            cls.wh1 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "RD-1", "name": "Belthangady Hub", "location": "Belthangady", "district": "DK"
            }).get_json()["warehouse"]["id"]
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh1, "krishisense_user_id": cls.op_id, "username": "rd_op", "role": "operator"
            })
            cls.client.get("/logout")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_01_starting_three_role_screen_preserved_unchanged(self):
        html = self.client.get("/").get_data(as_text=True)
        for expected in [
            'id="roleSelection"', "Farmer", "Operator", "Admin",
            "/login/farmer", "/login/operator", "/login/admin",
            "Real-Time Monitoring", "Crop Recommender", "Leaf Disease Detection", "Mandi Price Forecast"
        ]:
            self.assertIn(expected, html)

    def test_02_farmer_ai_and_agristore_hybrid_option_c(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self.client.post("/login/farmer", data={"username": "rd_farmer", "password": "Pass123!"}, follow_redirects=True)
            sol = self.client.get("/solutions").get_data(as_text=True)
            for txt in ["Price Prediction", "Crop Recommendation", "Disease Detection", "IoT Sensor Node", "Regional Farming Advisor", "Farmer Identity QR", "AI Farming Assistant"]:
                self.assertIn(txt, sol)

            agf = self.client.get("/agristore/farmer").get_data(as_text=True)
            for txt in ["Store My Crop", "My Stored Crops", "Payments &amp; Receipts", "Help &amp; Support", "Split across multiple warehouses", "1. Choose Crop", "4. Confirm Booking"]:
                self.assertIn(txt, agf)

            # Farmer blocked from Admin AI, Training Centre, and Feature Management
            self.assertEqual(self.client.get("/admin/ai").status_code, 403)
            self.assertEqual(self.client.get("/admin/training-dev").status_code, 403)
            self.assertEqual(self.client.get("/api/admin/features").status_code, 403)

    def test_03_operator_redesigned_eight_section_workspace_and_isolation(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self.client.post("/login/operator", data={"username": "rd_op", "password": "Pass123!"}, follow_redirects=True)
            ws = self.client.get(f"/operator/warehouse/{self.wh1}")
            self.assertEqual(ws.status_code, 200)
            html = ws.get_data(as_text=True)
            for sec in ["Overview", "Bookings", "Crop Intake", "Stored Crops", "Withdrawals", "Payments", "Warehouse Management", "Reports &amp; Billing", "Operator Step-by-Step Task Guide"]:
                self.assertIn(sec, html)

            # Operator blocked from Admin Training & Feature Management
            self.assertEqual(self.client.get("/admin/ai").status_code, 403)
            self.assertEqual(self.client.get("/admin/training-dev").status_code, 403)
            self.assertEqual(self.client.post("/api/admin/features/toggle", json={"feature_id": "ag_incidents", "status": "testing"}).status_code, 403)

    def test_04_admin_ai_training_dev_and_feature_management(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self.client.post("/login/admin", data={"username": "admin123", "password": "admin123"}, follow_redirects=True)
            self.assertEqual(self.client.get("/admin/ai").status_code, 200)
            tr = self.client.get("/admin/training-dev")
            self.assertEqual(tr.status_code, 200)
            self.assertIn("User Training Centre", tr.get_data(as_text=True))
            self.assertIn("Feature Management", tr.get_data(as_text=True))

            feats = self.client.get("/api/admin/features")
            self.assertEqual(feats.status_code, 200)
            self.assertGreaterEqual(len(feats.get_json()["features"]), 10)

            tog = self.client.post("/api/admin/features/toggle", json={"feature_id": "ag_incidents", "status": "testing"})
            self.assertEqual(tog.status_code, 200)
            self.assertEqual(tog.get_json()["feature"]["status"], "testing")


if __name__ == "__main__":
    unittest.main()
