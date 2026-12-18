"""Unit & Database QA test suite for KrishiSense (isolated fixtures)."""
import io
import os
import sqlite3
import tempfile
import unittest
from PIL import Image

from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestUnitAndDatabase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.flask_app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)

    # --- Unit Tests: db.py ---
    def test_db_replace_qmarks(self):
        import db
        self.assertEqual(db._replace_qmarks("SELECT * FROM users WHERE id = ? AND name = '?'"),
                         "SELECT * FROM users WHERE id = %s AND name = '?'")

    def test_db_compat_row(self):
        import db
        row = db._CompatRow({"Commodity": "Arecanut", "Modal_Price": 45000})
        self.assertEqual(row[0], "Arecanut")
        self.assertEqual(row["commodity"], "Arecanut")
        self.assertEqual(row.get("Modal_Price"), 45000)
        c, p = row
        self.assertEqual((c, p), ("Arecanut", 45000))
        self.assertEqual(dict(row), {"Commodity": "Arecanut", "Modal_Price": 45000})

    def test_db_translate_sql(self):
        import db
        s = db._translate_sql("SELECT strftime('%m', Date) FROM prices WHERE Commodity = ?")
        self.assertIn('to_char(("Date")::date', s)
        self.assertIn('"Commodity" = %s', s)

    # --- Unit Tests: telemetry_module.py & hardware_serial.py ---
    def test_telemetry_ranges_and_rules(self):
        import blueprints.telemetry_module as tm
        self.assertTrue(tm._in_range("moisture_pct", 50.0))
        self.assertFalse(tm._in_range("moisture_pct", 150.0))
        self.assertFalse(tm._in_range("ph", 16.0))
        conds = tm._evaluate_conditions({"moisture_pct": 20.0, "air_temp_c": 39.0, "ph": 5.0})
        self.assertIn("moisture_low", conds)
        self.assertIn("heat_stress", conds)
        self.assertIn("acidic_soil", conds)

    def test_hardware_serial_parsers(self):
        import blueprints.hardware_serial as hs
        j = hs.parse_json_line('{"moisture_pct": 55.2, "temperature": 28.4, "humidity": 65.0, "ph": 6.7}')
        self.assertIsNotNone(j)
        self.assertEqual(j["moisture_pct"], 55.2)
        self.assertEqual(j["water_needed"], 0)
        self.assertIsNone(hs.parse_json_line("not json"))

        leg = hs.parse_legacy_line("Moisture: 30.0% Temp: 29.1 Humidity: 60.0 pH: 6.5")
        self.assertIsNotNone(leg)
        self.assertEqual(leg["water_needed"], 1)

    # --- Unit Tests: disease_module.py ---
    def test_disease_allowed_file_and_cibrc(self):
        import blueprints.disease_module as dm
        self.assertTrue(dm.allowed_file("leaf.jpg"))
        self.assertTrue(dm.allowed_file("leaf.PNG"))
        self.assertFalse(dm.allowed_file("shell.exe"))
        self.assertFalse(dm.allowed_file("noext"))

        areca = dm.lookup_cibrc_products("Arecanut", "Arecanut Koleroga", False)
        self.assertGreater(len(areca), 0)
        self.assertEqual(dm.lookup_cibrc_products("Arecanut", "Arecanut Healthy", True), [])

    def test_verify_leaf_suitability(self):
        import blueprints.disease_module as dm
        green_path = os.path.join(self.tmp, "green_leaf.png")
        Image.new("RGB", (100, 100), (34, 139, 34)).save(green_path)
        ok, reason, ratio = dm.verify_leaf_and_crop_suitability(green_path)
        self.assertTrue(ok)
        self.assertGreater(ratio, 0.9)

        blue_path = os.path.join(self.tmp, "non_leaf.png")
        Image.new("RGB", (100, 100), (10, 20, 200)).save(blue_path)
        ok2, reason2, _ = dm.verify_leaf_and_crop_suitability(blue_path)
        self.assertFalse(ok2)
        self.assertEqual(reason2, "NOT_A_LEAF")

    # --- Unit Tests: client_dashboard.py ---
    def test_format_relative_date(self):
        import client_dashboard as cd
        from datetime import datetime
        today_str = datetime.now().strftime("%Y-%m-%d")
        self.assertEqual(cd.format_relative_date(today_str), "Today")
        self.assertEqual(cd.format_relative_date(""), "Unknown")

    # --- Database CRUD & Integrity Tests ---
    def test_user_crud_and_duplicate(self):
        import app as krishi_app
        ok = krishi_app.create_user("qa_farmer", "Secret123!", "qa@example.com")
        self.assertTrue(ok)
        dup = krishi_app.create_user("qa_farmer", "Secret123!", "qa@example.com")
        self.assertFalse(dup)
        u = krishi_app.verify_user("qa_farmer", "Secret123!")
        self.assertIsNotNone(u)
        self.assertEqual(u[1], "qa_farmer")
        self.assertIsNone(krishi_app.verify_user("qa_farmer", "WrongPass"))

    def test_telemetry_ingest_and_quarantine(self):
        import blueprints.telemetry_module as tm
        res_ok = tm.record_reading({"device_id": "pot-node-1", "moisture_pct": 52.0, "air_temp_c": 28.0, "humidity_pct": 65.0, "ph": 6.8})
        self.assertFalse(res_ok["quarantined"])
        res_bad = tm.record_reading({"device_id": "pot-node-1", "moisture_pct": 999.0, "air_temp_c": 28.0, "humidity_pct": 65.0, "ph": 6.8})
        self.assertTrue(res_bad["quarantined"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
