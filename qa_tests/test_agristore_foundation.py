import os
import sys
import shutil
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_helpers  # noqa: E402


class TestAgriStoreFoundation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir, cls.u_db, cls.t_db, cls.p_db = test_helpers.create_isolated_env()
        import app as app_mod
        test_helpers.patch_app_dbs(app_mod, cls.u_db, cls.t_db, cls.p_db)
        import blueprints.warehouse_module as wh_mod
        wh_mod.USER_DB_PATH = cls.u_db
        wh_mod.init_warehouse_db()
        import blueprints.qr_module as qr_mod
        qr_mod.USER_DB_PATH = cls.u_db
        qr_mod.init_qr_db()
        app_mod.app.config["TESTING"] = True
        cls.app_mod = app_mod
        cls.wh_mod = wh_mod
        cls.client = app_mod.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_01_blueprint_registered_and_16_tables_created(self):
        self.assertIn("warehouse_bp", self.app_mod.app.blueprints)
        conn = self.app_mod.get_connection(self.u_db)
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        conn.close()
        existing = {r[0] for r in rows}
        for tbl in self.wh_mod.AGRISTORE_TABLES:
            self.assertIn(tbl, existing)

    def test_02_unauthorized_access_rejected(self):
        self.client.get("/logout")
        self.assertEqual(self.client.get("/agristore").status_code, 302)
        self.assertEqual(self.client.get("/api/agristore/health").status_code, 401)
        self.assertEqual(self.client.get("/api/agristore/warehouses").status_code, 401)
        self.assertEqual(self.client.get("/api/agristore/operator/overview").status_code, 401)
        self.assertEqual(self.client.get("/api/agristore/admin/overview").status_code, 401)

    def test_03_farmer_access_validation_and_rbac_separation(self):
        self.app_mod.create_user("agristore_farmer_1", "Pass1234!")
        self.client.post("/login", data={"username": "agristore_farmer_1", "password": "Pass1234!"})

        # User dashboard links to AgriStore
        r_dash = self.client.get("/client-dashboard")
        self.assertEqual(r_dash.status_code, 200)
        self.assertIn(b'href="/agristore"', r_dash.data)
        self.assertIn(b"AgriStore", r_dash.data)

        # Farmer page & health
        r_page = self.client.get("/agristore")
        self.assertEqual(r_page.status_code, 200)
        self.assertIn(b"AgriStore", r_page.data)
        r_health = self.client.get("/api/agristore/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertTrue(r_health.get_json()["success"])
        self.assertEqual(r_health.get_json()["data"]["tables_ready"], 16)

        # Admin route blocked for regular farmer (403)
        self.assertEqual(self.client.get("/api/agristore/admin/overview").status_code, 403)
        self.assertEqual(
            self.client.post("/api/agristore/warehouses", json={"name": "FarmerTry", "capacity_kg": 100}).status_code,
            403,
        )

        # Admin creates warehouse & configures capacity
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True

        # Invalid inputs rejected (400)
        self.assertEqual(
            self.client.post("/api/agristore/warehouses", json={"name": "", "capacity_kg": 100}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/agristore/warehouses",
                json={"name": "BadType", "storage_type": "invalid_type"},
            ).status_code,
            400,
        )

        # Valid warehouse + lot creation with separate lot_qr_token
        r_wh = self.client.post(
            "/api/agristore/warehouses",
            json={"name": "Puttur Spice Store", "district": "Dakshina Kannada", "capacity_kg": 2000},
        )
        self.assertEqual(r_wh.status_code, 201)
        wh_id = r_wh.get_json()["data"]["warehouse"]["id"]

        # Drop admin flag back to farmer
        with self.client.session_transaction() as sess:
            sess["is_admin"] = False

        # Owner is registered as warehouse_staff manager, so operator overview succeeds
        self.assertEqual(self.client.get("/api/agristore/operator/overview").status_code, 200)

        r_lot = self.client.post(
            "/api/agristore/lots",
            json={"warehouse_id": wh_id, "commodity": "Arecanut", "quantity_kg": 350},
        )
        self.assertEqual(r_lot.status_code, 201)
        lot_data = r_lot.get_json()["data"]["lot"]
        self.assertTrue(lot_data["lot_qr_token"].startswith("AGLOT-"))

        # Existing farmer QR remains completely separate
        r_qr = self.client.get("/api/qr/my-code")
        self.assertEqual(r_qr.status_code, 200)
        self.assertNotEqual(r_qr.get_json()["qr"]["qr_token"], lot_data["lot_qr_token"])

    def test_04_non_operator_farmer_blocked_from_operator_overview(self):
        self.app_mod.create_user("agristore_plain_farmer", "Pass1234!")
        self.client.get("/logout")
        self.client.post("/login", data={"username": "agristore_plain_farmer", "password": "Pass1234!"})
        self.assertEqual(self.client.get("/api/agristore/operator/overview").status_code, 403)


if __name__ == "__main__":
    unittest.main()
