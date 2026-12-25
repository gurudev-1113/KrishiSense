import os
import sys
import shutil
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_helpers  # noqa: E402


class TestAgriStorePhase1(unittest.TestCase):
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

        for uname in ("p1_farmer", "p1_operator", "p1_inactive_op"):
            app_mod.create_user(uname, "Pass1234!")

        # Create 2 warehouses as admin
        with cls.client.session_transaction() as sess:
            sess["user_id"] = "admin"
            sess["username"] = "admin"
            sess["is_admin"] = True
        r1 = cls.client.post("/api/agristore/warehouses", json={"name": "WH Alpha", "capacity_kg": 1000})
        r2 = cls.client.post("/api/agristore/warehouses", json={"name": "WH Beta", "capacity_kg": 1000})
        cls.wh1_id = r1.get_json()["data"]["warehouse"]["id"]
        cls.wh2_id = r2.get_json()["data"]["warehouse"]["id"]

        # Assign p1_operator to BOTH warehouses (active)
        assert cls.client.post(f"/api/agristore/warehouses/{cls.wh1_id}/staff", json={"username": "p1_operator", "staff_role": "operator"}).status_code == 201
        assert cls.client.post(f"/api/agristore/warehouses/{cls.wh2_id}/staff", json={"username": "p1_operator", "staff_role": "operator"}).status_code == 201

        # Assign and deactivate p1_inactive_op
        r_inact = cls.client.post(f"/api/agristore/warehouses/{cls.wh1_id}/staff", json={"username": "p1_inactive_op", "staff_role": "operator"})
        inact_staff_id = r_inact.get_json()["data"]["staff"]["id"]
        assert cls.client.delete(f"/api/agristore/staff/{inact_staff_id}").status_code == 200
        cls.client.get("/logout")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_01_login_redirection_farmer_operator_inactive_and_admin(self):
        # 1. Hardcoded admin123/admin123 must NOT work without env configuration
        self.client.get("/logout")
        old_u = os.environ.pop("KRISHISENSE_ADMIN_USERNAME", None)
        old_p = os.environ.pop("KRISHISENSE_ADMIN_PASSWORD", None)
        try:
            r_hard = self.client.post("/login", data={"username": "admin123", "password": "admin123"}, follow_redirects=False)
            self.assertEqual(r_hard.status_code, 200)  # stays on login page, not redirected

            # Env-backed admin login redirects to /admin/dashboard or /dashboard
            os.environ["KRISHISENSE_ADMIN_USERNAME"] = "env_admin_test"
            os.environ["KRISHISENSE_ADMIN_PASSWORD"] = "EnvPass!99"
            r_adm = self.client.post("/login", data={"username": "env_admin_test", "password": "EnvPass!99"}, follow_redirects=False)
            self.assertEqual(r_adm.status_code, 302)
            self.assertIn("/admin", r_adm.headers.get("Location", ""))
        finally:
            if old_u is not None:
                os.environ["KRISHISENSE_ADMIN_USERNAME"] = old_u
            else:
                os.environ.pop("KRISHISENSE_ADMIN_USERNAME", None)
            if old_p is not None:
                os.environ["KRISHISENSE_ADMIN_PASSWORD"] = old_p
            else:
                os.environ.pop("KRISHISENSE_ADMIN_PASSWORD", None)

        # 2. Normal farmer -> /farmer-dashboard
        self.client.get("/logout")
        r_f = self.client.post("/login", data={"username": "p1_farmer", "password": "Pass1234!"}, follow_redirects=False)
        self.assertEqual(r_f.status_code, 302)
        self.assertIn("/farmer-dashboard", r_f.headers.get("Location", ""))

        # 3. Inactive operator -> /farmer-dashboard and 403 on /agristore/operator
        self.client.get("/logout")
        r_inact = self.client.post("/login", data={"username": "p1_inactive_op", "password": "Pass1234!"}, follow_redirects=False)
        self.assertEqual(r_inact.status_code, 302)
        self.assertIn("/farmer-dashboard", r_inact.headers.get("Location", ""))
        self.assertEqual(self.client.get("/agristore/operator").status_code, 403)

        # 4. Active multi-warehouse operator -> /agristore/operator
        self.client.get("/logout")
        r_op = self.client.post("/login", data={"username": "p1_operator", "password": "Pass1234!"}, follow_redirects=False)
        self.assertEqual(r_op.status_code, 302)
        self.assertIn("/agristore/operator", r_op.headers.get("Location", ""))

    def test_02_legacy_intake_rbac_capacity_and_operator_rendering(self):
        # Farmer cannot call POST /api/agristore/lots directly (403)
        self.client.get("/logout")
        self.client.post("/login", data={"username": "p1_farmer", "password": "Pass1234!"})
        self.assertEqual(
            self.client.post("/api/agristore/lots", json={"warehouse_id": self.wh1_id, "commodity": "Arecanut", "quantity_kg": 100}).status_code,
            403,
        )

        # Operator can render /agristore/operator with 0 withdrawals
        self.client.get("/logout")
        self.client.post("/login", data={"username": "p1_operator", "password": "Pass1234!"})
        r_op0 = self.client.get("/agristore/operator")
        self.assertEqual(r_op0.status_code, 200)
        self.assertIn(b"WH Alpha", r_op0.data)
        self.assertIn(b"WH Beta", r_op0.data)

        # Capacity overflow rejected on legacy intake (409)
        self.assertEqual(
            self.client.post("/api/agristore/lots", json={"warehouse_id": self.wh1_id, "commodity": "Arecanut", "quantity_kg": 5000}).status_code,
            409,
        )

        # Valid operator intake via POST /api/agristore/lots creates lot + receipt
        conn = self.app_mod.get_connection(self.u_db)
        farmer_id = conn.execute("SELECT id FROM users WHERE username = 'p1_farmer'").fetchone()["id"]
        conn.close()
        r_lot = self.client.post(
            "/api/agristore/lots",
            json={"warehouse_id": self.wh1_id, "farmer_user_id": farmer_id, "commodity": "Arecanut", "quantity_kg": 400},
        )
        self.assertEqual(r_lot.status_code, 201)
        lot_id = r_lot.get_json()["data"]["lot"]["id"]
        self.assertIsNotNone(r_lot.get_json()["data"]["receipt"]["id"])

        # Farmer requests 2 withdrawals -> test rendering with 1, multiple, and NULL remaining_quantity_kg
        self.client.get("/logout")
        self.client.post("/login", data={"username": "p1_farmer", "password": "Pass1234!"})
        self.assertEqual(self.client.post(f"/api/agristore/lots/{lot_id}/withdrawals", json={"requested_kg": 100}).status_code, 201)
        self.assertEqual(self.client.post(f"/api/agristore/lots/{lot_id}/withdrawals", json={"requested_kg": 100}).status_code, 201)

        # Force NULL remaining_quantity_kg on lot to verify template resilience
        conn = self.app_mod.get_connection(self.u_db)
        conn.execute("UPDATE storage_lots SET remaining_quantity_kg = NULL WHERE id = ?", (lot_id,))
        conn.commit()
        conn.close()

        self.client.get("/logout")
        self.client.post("/login", data={"username": "p1_operator", "password": "Pass1234!"})
        r_op_multi = self.client.get("/agristore/operator")
        self.assertEqual(r_op_multi.status_code, 200)
        self.assertIn(b"--", r_op_multi.data)

        # Farmer ID QR and Storage Lot QR both still work
        self.client.get("/logout")
        self.client.post("/login", data={"username": "p1_farmer", "password": "Pass1234!"})
        self.assertEqual(self.client.get("/api/qr/my-code").status_code, 200)
        self.assertEqual(self.client.get(f"/api/agristore/lots/{lot_id}/qr/download").status_code, 200)


if __name__ == "__main__":
    unittest.main()
