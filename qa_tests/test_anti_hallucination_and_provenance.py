import io
import os
import shutil
import sys
import unittest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAntiHallucinationAndProvenance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _login(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 3
            sess["username"] = "Pavan"
            sess["role"] = "user"
            sess["is_admin"] = False

    def test_01_crop_rejects_missing_and_out_of_range(self):
        self._login()
        r_empty = self.client.post("/api/predict-crop", json={"skip_ai": True})
        self.assertEqual(r_empty.status_code, 400)
        self.assertIn("Missing required input", r_empty.get_json()["error"])

        r_oor = self.client.post("/api/predict-crop", json={
            "N": -10, "P": 40, "K": 40, "temperature": 25, "humidity": 70, "ph": 99, "rainfall": 200, "skip_ai": True
        })
        self.assertEqual(r_oor.status_code, 400)
        self.assertIn("outside validated agronomic range", r_oor.get_json()["error"])

        r_reg_oor = self.client.post("/api/predict-regional-crop", json={
            "location": "Puttur", "soil_type": "Laterite", "irrigation": "Rainfed",
            "rainfall": -5, "temperature": 28, "humidity": 80
        })
        self.assertEqual(r_reg_oor.status_code, 400)

        r_ok = self.client.post("/api/predict-crop", json={
            "N": 90, "P": 42, "K": 43, "temperature": 20.8, "humidity": 82.0, "ph": 6.5, "rainfall": 202.9, "skip_ai": True
        })
        self.assertEqual(r_ok.status_code, 200)
        data = r_ok.get_json()
        self.assertIn("provenance", data)
        self.assertIn("reliable", data)

    def test_02_disease_uncertainty_no_fake_treatment(self):
        self._login()
        buf = io.BytesIO()
        Image.new("RGB", (224, 224), (34, 139, 34)).save(buf, format="JPEG")
        buf.seek(0)
        r = self.client.post("/disease/predict", data={"image": (buf, "qa_uncertain.jpg")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertTrue(data["success"])
        if data.get("uncertain"):
            self.assertFalse(data["reliable"])
            self.assertEqual(data["confidence"], "N/A")
            self.assertIsNone(data["remedy"]["cure_product"])
            self.assertIn("Unable to identify the disease reliably", data["remedy"]["summary_en"])

    def test_03_price_provenance_and_benchmark_exclusion(self):
        self._login()
        r = self.client.get("/api/predict?commodity=Arecanut&market=Mangalore")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("actual_market_price", data)
        self.assertIn("provenance", data)
        # Mangalore had only Agmarknet Live Benchmark on 2026-12-30, not a real direct Agmarknet row
        self.assertFalse(data["actual_market_price"]["available_today"])
        if not data["provenance"]["lstm_available"]:
            self.assertIsNone(data["model_predictions"]["lstm"])

    def test_04_iot_auth_and_staleness(self):
        anon = self.app.test_client()
        self.assertEqual(anon.get("/api/plant-health").status_code, 401)

        self._login()
        r_latest = self.client.get("/api/latest")
        self.assertEqual(r_latest.status_code, 200)
        latest = r_latest.get_json()
        if "node_online" in latest:
            self.assertIn("is_stale", latest)
            self.assertIn("freshness_status", latest)

    def test_05_channagiri_no_statewide_fallback_and_verify_endpoint(self):
        self._login()
        r = self.client.get("/api/predict?commodity=Arecanut&market=Channagiri&month=12")
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d["market"], "Channagiri")
        self.assertFalse(d["provenance"]["uses_fallback_market"])
        self.assertFalse(d["prediction"]["available"])
        self.assertIsNone(d["predicted_price"])
        self.assertEqual(d["recommendation"], "INSUFFICIENT DATA")
        if d["actual_market_data"]["available"]:
            self.assertIsNotNone(d["actual_market_data"]["date"])
            self.assertGreater(d["actual_market_data"]["modal_price"], 0)
            self.assertIsNotNone(d["actual_market_data"]["variety"])

        r_tumcos = self.client.get("/api/market-price/verify?commodity=Arecanut&market=TUMCOS%20Channagiri&date=2026-12-28")
        self.assertEqual(r_tumcos.status_code, 200)
        vt = r_tumcos.get_json()
        self.assertFalse(vt["actual_market_data"]["available"])

        r_ch = self.client.get("/api/market-price/verify?commodity=Arecanut&market=Channagiri&variety=Rashi&date=2026-12-28")
        self.assertEqual(r_ch.status_code, 200)
        vc = r_ch.get_json()
        self.assertFalse(vc["actual_market_data"]["available"])
        self.assertIsNotNone(vc["nearest_available"]["date"])
        self.assertGreater(vc["nearest_available"]["modal_price"], 0)

        r_var = self.client.get("/api/varieties/Arecanut?market=Channagiri")
        self.assertEqual(r_var.status_code, 200)
        self.assertIn("Rashi", r_var.get_json())

    def test_06_chatbot_tumcos_safeguard(self):
        self._login()
        r = self.client.post("/api/assistant/chat", json={"message": "What is today's TUMCOS Channagiri Arecanut price?"})
        self.assertEqual(r.status_code, 200)
        reply = r.get_json().get("reply", "")
        self.assertIn("Verified TUMCOS Channagiri Arecanut price data is unavailable", reply)

    def test_07_agmarknet_filters_and_sync_status(self):
        self._login()
        r = self.client.get("/api/agmarknet/prices?district=Davangere&market=Channagiri&commodity=Arecanut&variety=Rashi&arrival_date=2026-11-30")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["records"][0]["modal_price"], 45015.0)
        self.assertEqual(data["records"][0]["source"], "Agmarknet Live API")

        r_sync = self.client.get("/api/agmarknet/sync-status")
        self.assertEqual(r_sync.status_code, 200)
        self.assertTrue(r_sync.get_json()["success"])

    def test_08_agmarknet_pagination_and_key_env(self):
        import json as _json
        from unittest.mock import patch
        import live_price_sync as lps

        pages = [
            {"total": 3, "records": [{"market": "Channagiri", "commodity": "Arecanut", "arrival_date": "30/11/2026", "modal_price": 45015}, {"market": "Sagar", "commodity": "Arecanut", "arrival_date": "30/11/2026", "modal_price": 40629}]},
            {"total": 3, "records": [{"market": "Puttur", "commodity": "Arecanut", "arrival_date": "30/11/2026", "modal_price": 31000}]},
        ]
        call_offsets = []

        class _Resp:
            def __init__(self, payload):
                self._b = _json.dumps(payload).encode("utf-8")
            def read(self):
                return self._b
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def _fake_urlopen(req, timeout=25):
            idx = len(call_offsets)
            call_offsets.append(req.full_url)
            return _Resp(pages[idx])

        with patch.dict(os.environ, {"AGMARKNET_API_KEY": "test-key-only"}):
            with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                res = lps.fetch_live_mandi_data(limit=2, district="Davangere", commodity="Arecanut")

        self.assertTrue(res["success"])
        self.assertEqual(res["pages_fetched"], 2)
        self.assertEqual(len(res["records"]), 3)
        self.assertIn("offset=0", call_offsets[0])
        self.assertIn("offset=2", call_offsets[1])


if __name__ == "__main__":
    unittest.main()
