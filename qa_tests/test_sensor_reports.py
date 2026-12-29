"""Comprehensive tests for Daily Sensor Activity Summary & Consolidated Monthly Reports."""
import os
import sqlite3
import tempfile
import unittest

import blueprints.sensor_reports as sr
import blueprints.telemetry_module as tm
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestSensorReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        sr.TELEMETRY_DB = cls.telemetry_db
        sr.init_sensor_reports_db()
        cls.client = cls.app.test_client()
        cls.client.post("/register", data={
            "username": "farmer_sr",
            "password": "Password1!",
            "confirm_password": "Password1!",
        })
        cls.client.post("/login", data={"username": "farmer_sr", "password": "Password1!"})

    def _insert_reading(self, device_id, ts, moisture=None, air_temp=None, humidity=None, soil_temp=None, ph=None, quarantined=0):
        conn = sqlite3.connect(self.telemetry_db)
        conn.execute(
            """INSERT INTO readings (device_id, ts, moisture_pct, air_temp_c, humidity_pct, soil_temp_c, ph, quarantined)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (device_id, ts, moisture, air_temp, humidity, soil_temp, ph, quarantined),
        )
        conn.commit()
        conn.close()

    def test_01_daily_aggregation_multiple_sensors_and_duplicates(self):
        # 3 valid readings + 1 exact duplicate + 1 quarantined + 1 missing-ph reading on 2026-12-05 (IST)
        self._insert_reading("dev-test-1", "2026-12-05T04:00:00+00:00", moisture=40.0, air_temp=24.0, humidity=60.0, soil_temp=22.0, ph=6.5)
        self._insert_reading("dev-test-1", "2026-12-05T04:00:00+00:00", moisture=40.0, air_temp=24.0, humidity=60.0, soil_temp=22.0, ph=6.5)  # duplicate
        self._insert_reading("dev-test-1", "2026-12-05T06:00:00+00:00", moisture=50.0, air_temp=28.0, humidity=65.0, soil_temp=24.0, ph=6.7)
        self._insert_reading("dev-test-1", "2026-12-05T08:00:00+00:00", moisture=60.0, air_temp=26.0, humidity=70.0, soil_temp=23.0, ph=None)
        self._insert_reading("dev-test-1", "2026-12-05T09:00:00+00:00", moisture=999.0, air_temp=26.0, humidity=70.0, soil_temp=23.0, ph=6.5, quarantined=1)

        res = sr.compute_and_store_daily_summary("2026-12-05", device_id="dev-test-1", farmer_username="farmer_sr")
        self.assertEqual(res["total_readings"], 3)
        self.assertEqual(res["sensors"]["moisture_pct"]["avg"], 50.0)
        self.assertEqual(res["sensors"]["moisture_pct"]["min"], 40.0)
        self.assertEqual(res["sensors"]["moisture_pct"]["max"], 60.0)
        self.assertEqual(res["sensors"]["moisture_pct"]["first"], 40.0)
        self.assertEqual(res["sensors"]["moisture_pct"]["last"], 60.0)
        self.assertEqual(res["sensors"]["ph"]["count"], 2)  # None was NOT treated as 0
        self.assertEqual(res["sensors"]["ph"]["status"], "Insufficient Data")
        self.assertEqual(res["sensors"]["moisture_pct"]["status"], "Healthy")

        # Update with new reading & rerun -> must remain 1 row (idempotent upsert)
        self._insert_reading("dev-test-1", "2026-12-05T10:00:00+00:00", moisture=50.0, air_temp=26.0, humidity=65.0, soil_temp=23.0, ph=6.6)
        res2 = sr.compute_and_store_daily_summary("2026-12-05", device_id="dev-test-1", farmer_username="farmer_sr")
        self.assertEqual(res2["total_readings"], 4)
        self.assertEqual(res2["overall_status"], "Healthy")

        conn = sqlite3.connect(self.telemetry_db)
        cnt = conn.execute(
            "SELECT COUNT(*) FROM daily_sensor_summaries WHERE farmer_username='farmer_sr' AND device_id='dev-test-1' AND summary_date='2026-12-05'"
        ).fetchone()[0]
        conn.close()
        self.assertEqual(cnt, 1)

    def test_02_timezone_midnight_boundary_ist(self):
        # 18:29 UTC = 23:59 IST (same day 2026-12-06); 18:31 UTC = 00:01 IST (next day 2026-12-07)
        self._insert_reading("dev-tz", "2026-12-06T18:29:00Z", moisture=42.0, air_temp=25.0, humidity=60.0, soil_temp=22.0, ph=6.5)
        self._insert_reading("dev-tz", "2026-12-06T18:31:00Z", moisture=55.0, air_temp=25.0, humidity=60.0, soil_temp=22.0, ph=6.5)
        d6 = sr.compute_and_store_daily_summary("2026-12-06", device_id="dev-tz", farmer_username="__global__")
        d7 = sr.compute_and_store_daily_summary("2026-12-07", device_id="dev-tz", farmer_username="__global__")
        self.assertEqual(d6["total_readings"], 1)
        self.assertEqual(d6["sensors"]["moisture_pct"]["avg"], 42.0)
        self.assertEqual(d7["total_readings"], 1)
        self.assertEqual(d7["sensors"]["moisture_pct"]["avg"], 55.0)

    def test_03_multi_farmer_isolation_and_monthly_consolidation(self):
        sr.assign_farmer_device("farmer_a", "dev-a")
        sr.assign_farmer_device("farmer_b", "dev-b")
        for h in ("03", "05", "07"):
            self._insert_reading("dev-a", f"2026-11-10T{h}:00:00Z", moisture=45.0, air_temp=25.0, humidity=60.0, soil_temp=22.0, ph=6.5)
            self._insert_reading("dev-b", f"2026-11-10T{h}:00:00Z", moisture=15.0, air_temp=40.0, humidity=60.0, soil_temp=22.0, ph=6.5)

        ra = sr.compute_and_store_daily_summary("2026-11-10", device_id="dev-a", farmer_username="farmer_a")
        rb = sr.compute_and_store_daily_summary("2026-11-10", device_id="dev-b", farmer_username="farmer_b")
        self.assertEqual(ra["overall_status"], "Healthy")
        self.assertEqual(rb["overall_status"], "Critical")

        # Verify monthly endpoint returns strictly 1 row per date and existing dashboard still works
        sr.assign_farmer_device("farmer_sr", "dev-test-1")
        r_month = self.client.get("/api/sensor-reports/monthly?month=2026-12&device_id=dev-test-1")
        self.assertEqual(r_month.status_code, 200)
        m_data = r_month.get_json()
        dates = [d["date"] for d in m_data["days"]]
        self.assertEqual(len(dates), len(set(dates)))  # No duplicate dates!
        self.assertIn("2026-12-05", dates)

        # Verify backfill recovery & recalculate endpoint
        sr.backfill_missing_summaries(days_back=30)
        r_recalc = self.client.post("/api/sensor-reports/recalculate", json={"date": "2026-12-05", "device_id": "dev-test-1"})
        self.assertEqual(r_recalc.status_code, 200)

        # Regression: existing client dashboard & history still return 200
        self.assertEqual(self.client.get("/client-dashboard").status_code, 200)
        self.assertEqual(self.client.get("/api/client/history").status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
