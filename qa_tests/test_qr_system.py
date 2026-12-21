import os
import sys
import shutil
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_helpers  # noqa: E402


class TestUserQRSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir, cls.u_db, cls.t_db, cls.p_db = test_helpers.create_isolated_env()
        import app as app_mod
        test_helpers.patch_app_dbs(app_mod, cls.u_db, cls.t_db, cls.p_db)
        import blueprints.qr_module as qr_mod
        qr_mod.USER_DB_PATH = cls.u_db
        qr_mod.init_qr_db()
        app_mod.app.config["TESTING"] = True
        cls.app_mod = app_mod
        cls.qr_mod = qr_mod
        cls.client = app_mod.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def _register_and_login(self, username, password="Password123!"):
        self.client.get("/logout")
        self.client.post(
            "/register",
            data={
                "username": username,
                "email": f"{username}@example.com",
                "password": password,
                "confirm_password": password,
            },
            follow_redirects=False,
        )
        r = self.client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )
        self.assertIn(r.status_code, (200, 302))

    def test_01_auto_qr_on_register_and_unique_per_user(self):
        self._register_and_login("qr_user_a")
        r1 = self.client.get("/api/qr/my-code")
        self.assertEqual(r1.status_code, 200)
        d1 = r1.get_json()["qr"]
        self.assertEqual(d1["qr_status"], "active")
        self.assertTrue(len(d1["qr_token"]) >= 24)

        self._register_and_login("qr_user_b")
        r2 = self.client.get("/api/qr/my-code")
        self.assertEqual(r2.status_code, 200)
        d2 = r2.get_json()["qr"]
        self.assertNotEqual(d1["qr_token"], d2["qr_token"])
        self.assertNotEqual(d1["user_id"], d2["user_id"])

    def test_02_existing_user_backfill_and_dashboard_display(self):
        # Insert a legacy user directly without going through /register
        conn = self.app_mod.get_connection(self.u_db)
        hashed = self.app_mod.hash_password("LegacyPass99")
        conn.execute(
            "INSERT INTO users (username, password, email) VALUES (?, ?, ?)",
            ("legacy_farmer", hashed, "legacy@example.com"),
        )
        conn.commit()
        conn.close()

        self.client.get("/logout")
        self.client.post("/login", data={"username": "legacy_farmer", "password": "LegacyPass99"})
        r_dash = self.client.get("/client-dashboard")
        self.assertEqual(r_dash.status_code, 200)
        self.assertIn(b"userQrSection", r_dash.data)

        r_qr = self.client.get("/api/qr/my-code")
        self.assertEqual(r_qr.status_code, 200)
        self.assertEqual(r_qr.get_json()["qr"]["qr_status"], "active")

    def test_03_download_png_and_verify_valid_invalid_unknown(self):
        self._register_and_login("qr_user_dl")
        my_qr = self.client.get("/api/qr/my-code").get_json()["qr"]

        r_dl = self.client.get("/api/qr/download")
        self.assertEqual(r_dl.status_code, 200)
        self.assertEqual(r_dl.mimetype, "image/png")
        self.assertTrue(r_dl.data.startswith(b"\x89PNG"))
        self.assertIn(f"krishisense-user-{my_qr['user_id']}-qr.png", r_dl.headers.get("Content-Disposition", ""))

        # Verify via API (both token and full URL) and HTML page
        r_v1 = self.client.post("/api/qr/verify", json={"token": my_qr["qr_token"]})
        self.assertEqual(r_v1.status_code, 200)
        v1 = r_v1.get_json()
        self.assertTrue(v1["valid"])
        self.assertEqual(v1["user"]["username"], "qr_user_dl")
        self.assertNotIn("password", v1["user"])
        self.assertNotIn("email", v1["user"])

        r_v2 = self.client.post("/api/qr/verify", json={"token": my_qr["verification_url"]})
        self.assertEqual(r_v2.status_code, 200)
        self.assertTrue(r_v2.get_json()["valid"])

        r_page = self.client.get(f"/qr/verify/{my_qr['qr_token']}")
        self.assertEqual(r_page.status_code, 200)
        self.assertIn(b"qr_user_dl", r_page.data)

        # Invalid & unknown tokens
        self.assertEqual(self.client.post("/api/qr/verify", json={"token": "bad!"}).status_code, 400)
        r_unk = self.client.post("/api/qr/verify", json={"token": "UnknownValidFormatToken123456"})
        self.assertEqual(r_unk.status_code, 404)
        self.assertEqual(r_unk.get_json()["status"], "unknown")

    def test_04_regenerate_and_revoke_invalidate_old_tokens(self):
        self._register_and_login("qr_user_regen")
        old_token = self.client.get("/api/qr/my-code").get_json()["qr"]["qr_token"]

        r_reg = self.client.post("/api/qr/regenerate")
        self.assertEqual(r_reg.status_code, 200)
        new_token = r_reg.get_json()["qr"]["qr_token"]
        self.assertNotEqual(old_token, new_token)

        # Old token must be rejected as revoked; new token valid
        r_old = self.client.post("/api/qr/verify", json={"token": old_token})
        self.assertFalse(r_old.get_json()["valid"])
        self.assertEqual(r_old.get_json()["status"], "revoked")
        self.assertTrue(self.client.post("/api/qr/verify", json={"token": new_token}).get_json()["valid"])

        # Revoke active token
        r_rev = self.client.post("/api/qr/revoke")
        self.assertEqual(r_rev.status_code, 200)
        self.assertEqual(r_rev.get_json()["qr"]["qr_status"], "revoked")
        r_after = self.client.post("/api/qr/verify", json={"token": new_token})
        self.assertFalse(r_after.get_json()["valid"])
        self.assertEqual(r_after.get_json()["status"], "revoked")

    def test_05_cross_user_isolation_and_admin_users_qr_column(self):
        self._register_and_login("qr_victim")
        victim_uid = self.client.get("/api/qr/my-code").get_json()["qr"]["user_id"]

        self._register_and_login("qr_attacker")
        self.assertEqual(self.client.post("/api/qr/revoke", json={"user_id": victim_uid}).status_code, 403)
        self.assertEqual(self.client.post("/api/qr/regenerate", json={"user_id": victim_uid}).status_code, 403)
        self.assertEqual(self.client.get(f"/api/qr/download?user_id={victim_uid}").status_code, 403)

        # Admin sees QR Code column data for all users
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
        r_admin = self.client.get("/api/admin/users")
        self.assertEqual(r_admin.status_code, 200)
        users = r_admin.get_json()["users"]
        self.assertTrue(len(users) >= 2)
        self.assertTrue(all("qr_image_url" in u and "qr_status" in u for u in users))


if __name__ == "__main__":
    unittest.main()
