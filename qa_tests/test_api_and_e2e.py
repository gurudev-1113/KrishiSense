"""Functional, Integration, API & E2E QA test suite for KrishiSense."""
import io
import os
import unittest
from PIL import Image

from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestApiAndE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.client = cls.app.test_client()

    def _login_user(self, username="e2e_user", password="Password123!"):
        self.client.post("/register", data={
            "username": username,
            "password": password,
            "confirm_password": password,
            "email": f"{username}@test.local",
        })
        return self.client.post("/login", data={"username": username, "password": password})

    def test_public_routes(self):
        for path in ["/", "/login", "/register", "/manifest.json", "/sw.js"]:
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, f"{path} returned {r.status_code}")

    def test_landing_has_four_modules(self):
        html = self.client.get("/").get_data(as_text=True)
        for label in ["Real-Time Monitoring", "Crop Recommender", "Leaf Disease Detection", "Mandi Price Forecast"]:
            self.assertIn(label, html)

    def test_auth_protection_when_logged_out(self):
        self.client.get("/logout")
        for path in ["/dashboard", "/telemetry", "/crop", "/disease", "/farmer-dashboard", "/admin-dashboard"]:
            r = self.client.get(path)
            self.assertEqual(r.status_code, 302, f"{path} did not redirect when unauthenticated")
        for api in ["/api/predict?commodity=Arecanut&market=Puttur", "/api/latest", "/api/client/stats", "/api/admin/stats"]:
            r = self.client.get(api)
            self.assertEqual(r.status_code, 401, f"{api} returned {r.status_code} instead of 401")

    def test_registration_validation(self):
        r = self.client.post("/register", data={"username": "u1", "password": "123", "confirm_password": "123"})
        self.assertIn("at least 6", r.get_data(as_text=True))
        r2 = self.client.post("/register", data={"username": "u1", "password": "Password1!", "confirm_password": "Password2!"})
        self.assertIn("do not match", r2.get_data(as_text=True))

    def test_e2e_register_login_dashboard_and_logout(self):
        r = self._login_user("e2e_farmer1")
        self.assertEqual(r.status_code, 302)
        for page in ["/dashboard", "/farmer-dashboard", "/telemetry", "/crop", "/disease"]:
            resp = self.client.get(page)
            self.assertEqual(resp.status_code, 200, f"Logged-in GET {page} returned {resp.status_code}")
        self.client.get("/logout")
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

    def test_price_dss_apis(self):
        self._login_user("e2e_price")
        r_comm = self.client.get("/api/commodities")
        self.assertEqual(r_comm.status_code, 200)
        self.assertIn("Arecanut", r_comm.get_json())

        r_mkt = self.client.get("/api/markets/Arecanut")
        self.assertEqual(r_mkt.status_code, 200)
        self.assertIn("Puttur", r_mkt.get_json())

        r_pred = self.client.get("/api/predict?commodity=Arecanut&market=Puttur")
        self.assertEqual(r_pred.status_code, 200)
        data = r_pred.get_json()
        self.assertIn("predicted_price", data)
        self.assertIn("recommendation", data)

        r_bad = self.client.get("/api/predict?commodity=InvalidCrop&market=InvalidMkt")
        self.assertIn(r_bad.status_code, (400, 404))

    def test_crop_apis(self):
        self._login_user("e2e_crop")
        r = self.client.post("/api/predict-crop", json={
            "N": 80, "P": 45, "K": 40, "temperature": 27, "humidity": 75, "ph": 6.5, "rainfall": 200
        })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()["top3"]), 3)

        r_bad = self.client.post("/api/predict-crop", json={"N": "bad"})
        self.assertEqual(r_bad.status_code, 400)

        r_reg = self.client.post("/api/predict-regional-crop", json={
            "location": "Puttur", "soil_type": "Laterite", "irrigation": "Rainfed",
            "rainfall": 3000, "temperature": 28, "humidity": 80
        })
        self.assertIn(r_reg.status_code, (200, 400))

    def test_disease_api(self):
        self._login_user("e2e_disease")
        r_empty = self.client.post("/disease/predict", data={})
        self.assertEqual(r_empty.status_code, 400)

        r_txt = self.client.post("/disease/predict", data={"image": (io.BytesIO(b"hello"), "bad.txt")},
                                 content_type="multipart/form-data")
        self.assertEqual(r_txt.status_code, 400)

        buf = io.BytesIO()
        Image.new("RGB", (224, 224), (34, 139, 34)).save(buf, format="JPEG")
        buf.seek(0)
        r_leaf = self.client.post("/disease/predict", data={"image": (buf, "qa_test_leaf.jpg")},
                                  content_type="multipart/form-data")
        self.assertEqual(r_leaf.status_code, 200)
        self.assertTrue(r_leaf.get_json()["success"])

    def test_telemetry_api_token_and_flow(self):
        r_unauth = self.client.post("/api/telemetry", json={"moisture_pct": 50}, headers={"X-Device-Token": "wrong"})
        self.assertEqual(r_unauth.status_code, 401)

        token = os.environ.get("KRISHISENSE_DEVICE_TOKEN", "demo-node-token")
        r_ok = self.client.post("/api/telemetry", json={"moisture_pct": 48.5, "air_temp_c": 29.0, "humidity_pct": 68.0, "ph": 6.6},
                                headers={"X-Device-Token": token})
        self.assertEqual(r_ok.status_code, 200)

        self._login_user("e2e_tel")
        r_lat = self.client.get("/api/latest")
        self.assertEqual(r_lat.status_code, 200)
        self.assertEqual(r_lat.get_json()["moisture_pct"], 48.5)

    def test_rbac_admin_blocked_for_normal_user(self):
        self._login_user("regular_farmer")
        self.assertEqual(self.client.get("/api/admin/stats").status_code, 401)
        self.assertEqual(self.client.get("/api/admin/users").status_code, 401)
        self.assertEqual(self.client.post("/admin/train").status_code, 403)


if __name__ == "__main__":
    unittest.main(verbosity=2)
