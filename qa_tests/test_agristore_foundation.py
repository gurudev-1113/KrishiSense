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
        cls.client = app_mod.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_01_agristore_requires_auth(self):
        self.client.get("/logout")
        self.assertEqual(self.client.get("/agristore").status_code, 302)
        self.assertEqual(self.client.get("/api/agristore/health").status_code, 401)

    def test_02_agristore_landing_warehouse_and_lot_flow(self):
        self.app_mod.create_user("agristore_farmer", "Pass1234!")
        self.client.post("/login", data={"username": "agristore_farmer", "password": "Pass1234!"})

        r_page = self.client.get("/agristore")
        self.assertEqual(r_page.status_code, 200)
        self.assertIn(b"AgriStore", r_page.data)

        r_health = self.client.get("/api/agristore/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.get_json()["status"], "ok")

        r_wh = self.client.post(
            "/api/agristore/warehouses",
            json={"name": "Puttur Store", "district": "Dakshina Kannada", "capacity_kg": 1500},
        )
        self.assertEqual(r_wh.status_code, 201)
        wh_id = r_wh.get_json()["warehouse"]["id"]

        r_lot = self.client.post(
            "/api/agristore/lots",
            json={"warehouse_id": wh_id, "commodity": "Arecanut", "quantity_kg": 250},
        )
        self.assertEqual(r_lot.status_code, 201)
        self.assertEqual(r_lot.get_json()["lot"]["commodity"], "Arecanut")


if __name__ == "__main__":
    unittest.main()
