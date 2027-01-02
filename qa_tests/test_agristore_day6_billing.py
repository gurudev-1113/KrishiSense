"""QA Tests for Day 6 Storage Billing, Rate Snapshots, Extensions, Partial/Final Withdrawals & RBAC."""
import os
import shutil
import sqlite3
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import agristore_db as ag_db
import agristore_billing as billing
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAgriStoreDay6Billing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_day6_test.db")
        cls.client = cls.app.test_client()

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()
            with cls.client.session_transaction() as s:
                s["user_id"] = "admin"
                s["username"] = "admin"
                s["is_admin"] = True
                s["agristore_preview_role"] = "admin"

            # Setup 2 warehouses, zones, racks, operators
            cls.wh1 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D6-1", "name": "Bantwal Store", "location": "Bantwal", "district": "Dakshina Kannada"
            }).get_json()["warehouse"]["id"]
            cls.wh2 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D6-2", "name": "Puttur Store", "location": "Puttur", "district": "Dakshina Kannada"
            }).get_json()["warehouse"]["id"]

            cls.z1 = cls.client.post("/api/agristore/admin/zones", json={
                "warehouse_id": cls.wh1, "zone_code": "Z-DRY", "name": "Dry Storage", "storage_type": "dry", "max_capacity_kg": 10000
            }).get_json()["zone_id"]
            cls.z1_sp = cls.client.post("/api/agristore/admin/zones", json={
                "warehouse_id": cls.wh1, "zone_code": "Z-COLD", "name": "Cold Storage", "storage_type": "cold", "max_capacity_kg": 5000
            }).get_json()["zone_id"]

            cls.client.post("/api/agristore/admin/racks", json={
                "warehouse_id": cls.wh1, "zone_id": cls.z1, "row_label": "A", "count": 2, "capacity_kg": 5000
            })
            cls.client.post("/api/agristore/admin/racks", json={
                "warehouse_id": cls.wh1, "zone_id": cls.z1_sp, "row_label": "S", "count": 1, "capacity_kg": 5000
            })
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh1, "krishisense_user_id": 811, "username": "op811", "role": "operator"
            })
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh2, "krishisense_user_id": 812, "username": "op812", "role": "operator"
            })

            wh1_det = cls.client.get(f"/api/agristore/inventory/warehouses/{cls.wh1}").get_json()
            cls.rack_a1 = [r["id"] for z in wh1_det["zones"] if z["id"] == cls.z1 for r in z["racks"]][0]
            cls.rack_s1 = [r["id"] for z in wh1_det["zones"] if z["id"] == cls.z1_sp for r in z["racks"]][0]

            # Admin configures common crop & storage-type rates
            cls.client.post("/api/agristore/admin/rates", json={
                "crop_name": "Arecanut", "storage_type_code": "dry", "rate_per_bag_day": "2.00", "standard_bag_weight_kg": 50, "change_reason": "Initial Day 6 rate"
            })
            cls.client.post("/api/agristore/admin/rates", json={
                "crop_name": "Arecanut", "storage_type_code": "cold", "rate_per_bag_day": "3.00", "standard_bag_weight_kg": 50, "change_reason": "Initial cold rate"
            })

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _switch_user(self, uid, username, is_admin=False):
        with self.client.session_transaction() as s:
            s["user_id"] = uid
            s["username"] = username
            s["is_admin"] = is_admin
            if is_admin:
                s["agristore_preview_role"] = "admin"
            else:
                s.pop("agristore_preview_role", None)

    def test_01_decimal_billable_days_and_amount_math(self):
        days = billing.calculate_billable_days(date(2026, 1, 1), date(2026, 1, 10))
        self.assertEqual(days, 10)  # Deposit day included
        amt = billing.calculate_charge_amount(100, Decimal("2.00"), days)
        self.assertEqual(amt, Decimal("2000.00"))
        self.assertIsInstance(amt, Decimal)

    def test_02_no_billing_before_confirmed_intake(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._switch_user(911, "farmer911")
            r_bk = self.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": self.wh1, "zone_id": self.z1, "commodity": "Arecanut",
                "requested_kg": 500, "start_date": "2026-01-01", "end_date": "2026-01-10"
            })
            self.assertEqual(r_bk.status_code, 201)
            bk_id = r_bk.get_json()["booking_id"]

            # Approve booking — still NO billing before physical intake
            self._switch_user(811, "op811")
            self.assertEqual(self.client.post(f"/api/agristore/bookings/{bk_id}/decision", json={"decision": "approve"}).status_code, 200)

            self._switch_user(911, "farmer911")
            b_data = self.client.get("/api/agristore/farmer/billing").get_json()
            self.assertEqual(len(b_data["agreements"]), 0)

            # Complete physical intake: 10 bags * 50 kg = 500 kg
            self._switch_user(811, "op811")
            intake_id = self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 911, "product_name": "Arecanut",
                "gross_weight_kg": 500, "tare_weight_kg": 0, "bag_count": 10
            }).get_json()["intake_id"]
            self.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={"moisture_pct": 11.0, "outcome": "accepted"})
            al = self.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
                "zone_id": self.z1, "rack_id": self.rack_a1, "deposit_date": "2026-01-01"
            }).get_json()
            self.assertTrue(al["ok"])
            self.assertEqual(al["billing"]["rate_per_bag_day"], "2.00")
            self.assertEqual(al["billing"]["billable_days"], 10)
            self.assertEqual(al["billing"]["estimated_amount"], "200.00")

    def test_03_rate_selection_and_immutable_snapshot(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            # Create special storage intake at ₹3.00/bag/day
            self._switch_user(912, "farmer912")
            bk_id = self.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": self.wh1, "zone_id": self.z1_sp, "commodity": "Arecanut",
                "requested_kg": 250, "start_date": "2026-02-01", "end_date": "2026-02-05"
            }).get_json()["booking_id"]
            self._switch_user(811, "op811")
            self.client.post(f"/api/agristore/bookings/{bk_id}/decision", json={"decision": "approve"})
            intake_id = self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 912, "product_name": "Arecanut",
                "gross_weight_kg": 250, "tare_weight_kg": 0, "bag_count": 5
            }).get_json()["intake_id"]
            self.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={"moisture_pct": 10.5, "outcome": "accepted"})
            al = self.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
                "zone_id": self.z1_sp, "rack_id": self.rack_s1, "deposit_date": "2026-02-01"
            }).get_json()
            self.assertEqual(al["billing"]["rate_per_bag_day"], "3.00")
            self.assertEqual(al["billing"]["billable_days"], 5)
            self.assertEqual(al["billing"]["estimated_amount"], "75.00")

            # Admin increases Arecanut cold rate to ₹9.00/bag/day
            self._switch_user("admin", "admin", is_admin=True)
            r_up = self.client.post("/api/agristore/admin/rates", json={
                "crop_name": "Arecanut", "storage_type_code": "cold", "rate_per_bag_day": "9.00", "standard_bag_weight_kg": 50, "change_reason": "Seasonal hike"
            })
            self.assertEqual(r_up.status_code, 200)

            # Existing farmer912 agreement MUST retain ₹3.00 snapshot
            self._switch_user(912, "farmer912")
            ags = self.client.get("/api/agristore/farmer/billing").get_json()["agreements"]
            self.assertEqual(float(ags[0]["rate_per_bag_day"]), 3.0)
            self.assertEqual(float(ags[0]["total_amount"]), 75.0)

    def test_04_extension_approval_rejection_and_no_duplicate_days(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._switch_user(911, "farmer911")
            b_data = self.client.get("/api/agristore/farmer/billing").get_json()
            ag = b_data["agreements"][0]
            lot_id = ag["lot_id"]

            # Farmer requests extension to 2026-01-15 (+5 days: Jan 11..Jan 15)
            r_ext = self.client.post("/api/agristore/farmer/extensions", json={
                "lot_id": lot_id, "requested_end_date": "2026-01-15", "reason": "Waiting for better mandi price"
            })
            self.assertEqual(r_ext.status_code, 201)
            ext_id = r_ext.get_json()["extension_id"]

            # Unassigned operator 812 cannot approve
            self._switch_user(812, "op812")
            self.assertEqual(self.client.post(f"/api/agristore/extensions/{ext_id}/decision", json={"decision": "approve"}).status_code, 403)

            # Assigned operator 811 approves
            self._switch_user(811, "op811")
            r_dec = self.client.post(f"/api/agristore/extensions/{ext_id}/decision", json={"decision": "approve", "decision_notes": "Space available"})
            self.assertEqual(r_dec.status_code, 200)
            dec_data = r_dec.get_json()
            self.assertEqual(dec_data["extension_days"], 5)
            self.assertEqual(dec_data["extension_amount"], "100.00")  # 10 bags * ₹2 * 5 days
            self.assertEqual(dec_data["total_days"], 15)
            self.assertEqual(dec_data["total_amount"], "300.00")  # 200 + 100, NO duplicate days

            # Duplicate approval rejected
            self.assertEqual(self.client.post(f"/api/agristore/extensions/{ext_id}/decision", json={"decision": "approve"}).status_code, 400)

            # Rejected extension does not alter billing
            self._switch_user(911, "farmer911")
            ext2 = self.client.post("/api/agristore/farmer/extensions", json={
                "lot_id": lot_id, "requested_end_date": "2026-01-20", "reason": "Second request"
            }).get_json()["extension_id"]
            self._switch_user(811, "op811")
            self.assertEqual(self.client.post(f"/api/agristore/extensions/{ext2}/decision", json={"decision": "reject", "decision_notes": "Maintenance"}).status_code, 200)
            self._switch_user(911, "farmer911")
            ag_after = self.client.get("/api/agristore/farmer/billing").get_json()["agreements"][0]
            self.assertEqual(ag_after["billable_days"], 15)
            self.assertEqual(float(ag_after["total_amount"]), 300.0)

    def test_05_partial_and_final_withdrawal_billing(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._switch_user(911, "farmer911")
            ag = self.client.get("/api/agristore/farmer/billing").get_json()["agreements"][0]
            lot_id = ag["lot_id"]

            # Partial withdrawal: 200 kg (4 bags out of 10)
            wd1 = self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": lot_id, "requested_kg": 200, "preferred_date": "2026-01-15"
            }).get_json()["withdrawal_id"]
            self._switch_user(811, "op811")
            self.client.post(f"/api/agristore/withdrawals/{wd1}/decision", json={"decision": "approve"})
            self.client.post(f"/api/agristore/withdrawals/{wd1}/decision", json={"decision": "ready"})
            rel1 = self.client.post(f"/api/agristore/withdrawals/{wd1}/release", json={
                "released_kg": 200, "withdrawn_bags": 4, "withdrawal_date": "2026-01-15", "qr_verification": ag["lot_code"]
            })
            self.assertEqual(rel1.status_code, 200)

            self._switch_user(911, "farmer911")
            ag_part = self.client.get("/api/agristore/farmer/billing").get_json()["agreements"][0]
            self.assertEqual(ag_part["current_billable_bags"], 6)
            self.assertEqual(ag_part["agreement_status"], "active")
            self.assertEqual(ag_part["charge_status"], "accruing")  # Not paid, still active

            # Final withdrawal: remaining 300 kg (6 bags)
            wd2 = self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": lot_id, "requested_kg": 300, "preferred_date": "2026-01-15"
            }).get_json()["withdrawal_id"]
            self._switch_user(811, "op811")
            self.client.post(f"/api/agristore/withdrawals/{wd2}/decision", json={"decision": "approve"})
            self.client.post(f"/api/agristore/withdrawals/{wd2}/decision", json={"decision": "ready"})
            rel2 = self.client.post(f"/api/agristore/withdrawals/{wd2}/release", json={
                "released_kg": 300, "withdrawn_bags": 6, "withdrawal_date": "2026-01-15", "qr_verification": ag["lot_code"]
            })
            self.assertEqual(rel2.status_code, 200)

            self._switch_user(911, "farmer911")
            ag_final = self.client.get("/api/agristore/farmer/billing").get_json()["agreements"][0]
            self.assertEqual(ag_final["current_billable_bags"], 0)
            self.assertEqual(ag_final["agreement_status"], "closed")
            self.assertEqual(ag_final["charge_status"], "invoiced")
            self.assertEqual(ag_final["is_estimate"], 0)

    def test_06_duplicate_period_constraint_and_rbac(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            # Farmer912 cannot request extension for farmer911's lot
            self._switch_user(911, "farmer911")
            lot911 = self.client.get("/api/agristore/farmer/billing").get_json()["agreements"][0]["lot_id"]
            self._switch_user(912, "farmer912")
            self.assertEqual(self.client.post("/api/agristore/farmer/extensions", json={
                "lot_id": lot911, "requested_end_date": "2026-01-25"
            }).status_code, 403)

            # Operator cannot edit common crop rates
            self._switch_user(811, "op811")
            self.assertEqual(self.client.post("/api/agristore/admin/rates", json={
                "crop_name": "Arecanut", "storage_type_code": "dry", "rate_per_bag_day": "1.00"
            }).status_code, 403)

            # Farmer cannot open operator billing console
            self._switch_user(912, "farmer912")
            self.assertEqual(self.client.get("/agristore/operator/billing").status_code, 403)

            # Admin can view billing overview and rate history
            self._switch_user("admin", "admin", is_admin=True)
            ov = self.client.get("/api/agristore/admin/billing/overview")
            self.assertEqual(ov.status_code, 200)
            self.assertIn("Arecanut", ov.get_json()["by_crop"])
            crops = self.client.get("/api/agristore/crops").get_json()
            self.assertGreaterEqual(len(crops["rate_history"]), 3)

            # Duplicate period blocked at DB level
            conn = sqlite3.connect(self.ag_sqlite)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO storage_charge_periods (id, agreement_id, lot_id, period_start, period_end, period_type, billable_bags, rate_per_bag_day, billable_days, amount) "
                    "SELECT 'dup-1', agreement_id, lot_id, period_start, period_end, period_type, billable_bags, rate_per_bag_day, billable_days, amount "
                    "FROM storage_charge_periods LIMIT 1"
                )
            conn.close()


if __name__ == "__main__":
    unittest.main()
