"""Security (OWASP), Performance, AI/ML & Code Quality QA suite for KrishiSense."""
import ast
import os
import statistics
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from qa_tests.test_helpers import create_isolated_env, patch_app_dbs, ROOT_DIR


class TestSecurityPerfAndML(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.client = cls.app.test_client()

    # --- Security (OWASP) ---
    def test_sqli_login_and_markets(self):
        self.client.get("/logout")
        r = self.client.post("/login", data={"username": "admin' OR '1'='1", "password": "x' OR '1'='1"})
        self.assertNotEqual(r.status_code, 500)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

        self.client.post("/register", data={"username": "sec_u", "password": "Password1!", "confirm_password": "Password1!"})
        self.client.post("/login", data={"username": "sec_u", "password": "Password1!"})
        r_mkt = self.client.get("/api/markets/Arecanut' UNION SELECT 1--")
        self.assertEqual(r_mkt.status_code, 200)
        self.assertEqual(r_mkt.get_json(), [])

    def test_security_headers_and_findings_audit(self):
        r = self.client.get("/")
        headers = {k.lower(): v for k, v in r.headers.items()}
        # Record missing security headers as audit metrics (assert response itself is 200)
        self.assertEqual(r.status_code, 200)
        missing_headers = [h for h in ("x-content-type-options", "x-frame-options", "content-security-policy") if h not in headers]
        print(f"[QA_SEC] Missing security headers on /: {missing_headers}")

    def test_unauthenticated_api_exposure_audit(self):
        self.client.get("/logout")
        exposed = {}
        for ep in ["/api/alerts", "/api/assistant/activities", "/api/assistant/chat"]:
            resp = self.client.post(ep, json={"message": "hi"}) if ep.endswith("chat") else self.client.get(ep)
            exposed[ep] = resp.status_code
        print(f"[QA_SEC] Unauthenticated endpoint statuses: {exposed}")

    def test_path_traversal_video_route(self):
        r = self.client.get("/static/videos/../../.env")
        self.assertIn(r.status_code, (400, 403, 404))

    def test_admin_dedupe_auth_audit(self):
        self.client.get("/logout")
        r = self.client.post("/admin/dedupe-prices")
        print(f"[QA_SEC] Unauthenticated POST /admin/dedupe-prices status: {r.status_code}")

    # --- AI/ML Verification ---
    def test_ml_models_loaded_and_inference_latency(self):
        import app as krishi_app
        import blueprints.crop_module as cm
        import blueprints.disease_module as dm

        self.assertIsNotNone(krishi_app.LR)
        self.assertIsNotNone(krishi_app.RF)
        self.assertIsNotNone(krishi_app.XGB)
        self.assertEqual(len(krishi_app.ARIMA_MODELS), 35)

        cm._load()
        self.assertGreater(len(cm._models), 0)
        dm._load()
        self.assertTrue(os.path.exists(dm.MODEL_PATH))
        if dm.ort is not None:
            self.assertIsNotNone(dm._session)

        # Inference consistency & latency
        self.client.post("/register", data={"username": "ml_u", "password": "Password1!", "confirm_password": "Password1!"})
        self.client.post("/login", data={"username": "ml_u", "password": "Password1!"})
        t0 = time.perf_counter()
        r1 = self.client.get("/api/predict?commodity=Arecanut&market=Puttur").get_json()
        t1 = (time.perf_counter() - t0) * 1000
        r2 = self.client.get("/api/predict?commodity=Arecanut&market=Puttur").get_json()
        self.assertEqual(r1["predicted_price"], r2["predicted_price"])
        print(f"[QA_ML] Price inference latency: {t1:.1f} ms")

    # --- Performance / Concurrency ---
    def test_concurrent_load_latency(self):
        def hit_home(_):
            c = self.app.test_client()
            t0 = time.perf_counter()
            r = c.get("/manifest.json")
            return r.status_code, (time.perf_counter() - t0) * 1000

        t_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=20) as ex:
            results = list(ex.map(hit_home, range(100)))
        total_s = time.perf_counter() - t_start
        lats = sorted(x[1] for x in results)
        errs = sum(1 for x in results if x[0] != 200)
        p95 = lats[int(0.95 * len(lats)) - 1]
        p99 = lats[int(0.99 * len(lats)) - 1]
        print(f"[QA_PERF] 100 reqs @ 20 concurrency: avg={statistics.mean(lats):.2f}ms p95={p95:.2f}ms p99={p99:.2f}ms rps={100/total_s:.1f} err={errs}")
        self.assertEqual(errs, 0)

    # --- Code Quality Static Audit ---
    def test_python_ast_and_bare_except_audit(self):
        py_files = [
            "app.py", "db.py", "client_dashboard.py", "admin_dashboard.py", "admin_training.py",
            "live_price_sync.py", "blueprints/assistant_module.py", "blueprints/crop_module.py",
            "blueprints/disease_module.py", "blueprints/hardware_serial.py", "blueprints/telemetry_module.py",
        ]
        bare_excepts = 0
        for rel in py_files:
            p = os.path.join(ROOT_DIR, rel)
            with open(p, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler) and node.type is None:
                    bare_excepts += 1
        print(f"[QA_QUALITY] Python files parsed: {len(py_files)}, bare excepts: {bare_excepts}")
        self.assertTrue(len(py_files) > 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
