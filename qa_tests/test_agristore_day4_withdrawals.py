"""QA Tests for Day 4 Warehouse Withdrawal, Release, Capacity Sync, Receipts & Bilingual UI."""
import os
import shutil
import sqlite3
import unittest
from unittest.mock import patch

import agristore_db as ag_db
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAgriStoreDay4Withdrawals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_day4_test.db")
        cls.client = cls.app.test_client()

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()
            with cls.client.session_transaction() as s:
                s["user_id"] = "admin"
                s["username"] = "admin"
                s["is_admin"] = True
                s["agristore_preview_role"] = "admin"

            cls.wh1 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D4-1", "name": "Belthangady Store", "location": "Belthangady", "district": "Dakshina Kannada"
            }).get_json()["warehouse"]["id"]
            cls.wh2 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D4-2", "name": "Sullia Store", "location": "Sullia", "district": "Dakshina Kannada"
            }).get_json()["warehouse"]["id"]
            cls.z1 = cls.client.post("/api/agristore/admin/zones", json={
                "warehouse_id": cls.wh1, "zone_code": "Z-D4", "name": "Grain Storage", "storage_type": "dry", "max_capacity_kg": 1000
            }).get_json()["zone_id"]
            cls.client.post("/api/agristore/admin/racks", json={
                "warehouse_id": cls.wh1, "zone_id": cls.z1, "row_label": "A", "count": 2, "capacity_kg": 500
            })
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh1, "krishisense_user_id": 801, "username": "op801", "role": "operator"
            })
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh2, "krishisense_user_id": 802, "username": "op802", "role": "operator"
            })
            wh1_det = cls.client.get(f"/api/agristore/inventory/warehouses/{cls.wh1}").get_json()
            cls.rack_a1 = [r["id"] for r in wh1_det["zones"][0]["racks"] if r["rack_code"] == "A1"][0]

            # Complete a Day 3 intake of 250 kg Rice for Farmer 901 in wh1/z1/rack_a1
            with cls.client.session_transaction() as s:
                s["user_id"] = 901; s["username"] = "farmer901"; s["is_admin"] = False; s.pop("agristore_preview_role", None)
            bk = cls.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": cls.wh1, "zone_id": cls.z1, "commodity": "Rice", "requested_kg": 250, "start_date": "2026-12-31"
            }).get_json()["booking_id"]

            with cls.client.session_transaction() as s:
                s["user_id"] = 801; s["username"] = "op801"; s["is_admin"] = False
            cls.client.post(f"/api/agristore/bookings/{bk}/decision", json={"decision": "approve"})
            intake_id = cls.client.post("/api/agristore/intake/start", json={
                "booking_id": bk, "farmer_user_id": 901, "product_name": "Red Rice", "gross_weight_kg": 250, "tare_weight_kg": 0
            }).get_json()["intake_id"]
            cls.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={"moisture_pct": 12.0, "outcome": "accepted"})
            al = cls.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={"zone_id": cls.z1, "rack_id": cls.rack_a1}).get_json()
            cls.lot_id = al["lot_id"]
            cls.lot_code = al["lot_code"]
            cls.qr_tok = al["lot_qr_token"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _as_farmer(self, uid=901):
        with self.client.session_transaction() as s:
            s["user_id"] = uid; s["username"] = f"farmer{uid}"; s["is_admin"] = False; s.pop("agristore_preview_role", None)

    def _as_operator(self, uid=801):
        with self.client.session_transaction() as s:
            s["user_id"] = uid; s["username"] = f"op{uid}"; s["is_admin"] = False; s.pop("agristore_preview_role", None)

    def _as_admin(self):
        with self.client.session_transaction() as s:
            s["user_id"] = "admin"; s["username"] = "admin"; s["is_admin"] = True; s["agristore_preview_role"] = "admin"

    def test_01_validation_ownership_and_rejection(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            # Farmer 902 cannot request withdrawal on Farmer 901's lot
            self._as_farmer(902)
            self.assertEqual(self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": self.lot_id, "requested_kg": 50, "preferred_date": "2026-12-31"
            }).status_code, 403)

            # Farmer 901 cannot request > 250 kg or <= 0 kg
            self._as_farmer(901)
            self.assertEqual(self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": self.lot_id, "requested_kg": 300, "preferred_date": "2026-12-31"
            }).status_code, 400)
            self.assertEqual(self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": self.lot_id, "requested_kg": 0, "preferred_date": "2026-12-31"
            }).status_code, 400)

            # Valid request -> unassigned operator 802 blocked -> assigned operator 801 rejects with reason
            r_wd = self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": self.lot_id, "requested_kg": 100, "preferred_date": "2026-12-31"
            })
            self.assertEqual(r_wd.status_code, 201)
            wd_id = r_wd.get_json()["withdrawal_id"]

            # Duplicate active request blocked
            self.assertEqual(self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": self.lot_id, "requested_kg": 50, "preferred_date": "2026-12-31"
            }).status_code, 409)

            self._as_operator(802)
            self.assertEqual(self.client.get(f"/api/agristore/withdrawals?warehouse_id={self.wh1}").status_code, 403)
            self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd_id}/decision", json={"decision": "approve"}).status_code, 403)

            self._as_operator(801)
            # Reject without reason -> 400
            self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd_id}/decision", json={"decision": "reject"}).status_code, 400)
            self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd_id}/decision", json={
                "decision": "reject", "rejection_reason": "Weekend closure"
            }).status_code, 200)

    def test_02_partial_and_complete_withdrawal_sync_receipt_and_rollback(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            # 1) Partial withdrawal: 100 kg out of 250 kg
            self._as_farmer(901)
            wd1 = self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": self.lot_id, "requested_kg": 100, "preferred_date": "2026-12-31", "farmer_notes": "Partial pickup"
            }).get_json()["withdrawal_id"]

            self._as_operator(801)
            self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd1}/decision", json={"decision": "approve"}).status_code, 200)
            self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd1}/decision", json={"decision": "ready"}).status_code, 200)

            # Invalid QR or invalid qty rejected
            self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd1}/release", json={
                "qr_verification": "wrong_qr", "released_kg": 100
            }).status_code, 400)
            self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd1}/release", json={
                "qr_verification": self.qr_tok, "released_kg": 999
            }).status_code, 400)

            # Valid partial release (100 kg)
            r_rel1 = self.client.post(f"/api/agristore/withdrawals/{wd1}/release", json={
                "qr_verification": self.qr_tok, "released_kg": 100
            })
            self.assertEqual(r_rel1.status_code, 200)
            d1 = r_rel1.get_json()
            self.assertEqual(d1["remaining_quantity_kg"], 150.0)
            self.assertEqual(d1["lot_status"], "partial_withdrawn")
            self.assertTrue(d1["receipt_no"].startswith("RCP-WD-"))

            # Duplicate release rejected (409)
            self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd1}/release", json={
                "qr_verification": self.qr_tok, "released_kg": 100
            }).status_code, 409)

            # Verify storage_lots.remaining_quantity_kg == storage_items.quantity_kg == 150, occupied_kg == 150
            conn = sqlite3.connect(self.ag_sqlite)
            lot_row = conn.execute("SELECT initial_quantity_kg, remaining_quantity_kg, status FROM storage_lots WHERE id = ?", (self.lot_id,)).fetchone()
            item_row = conn.execute("SELECT quantity_kg FROM storage_items WHERE lot_id = ?", (self.lot_id,)).fetchone()
            cap_row = conn.execute("SELECT occupied_kg FROM warehouse_capacity WHERE zone_id = ?", (self.z1,)).fetchone()
            conn.close()
            self.assertEqual(lot_row, (250.0, 150.0, "partial_withdrawn"))
            self.assertEqual(item_row[0], 150.0)
            self.assertEqual(cap_row[0], 150.0)

            # Receipt endpoint works for farmer owner & admin, blocked for farmer 902
            self._as_farmer(902)
            self.assertEqual(self.client.get(f"/api/agristore/withdrawals/{wd1}/receipt").status_code, 403)
            self._as_farmer(901)
            rec = self.client.get(f"/api/agristore/withdrawals/{wd1}/receipt").get_json()["receipt"]
            self.assertEqual(rec["initial_quantity_kg"], 250.0)
            self.assertEqual(rec["released_kg"], 100.0)
            self.assertEqual(rec["remaining_quantity_kg"], 150.0)

            # 2) Complete withdrawal of remaining 150 kg
            wd2 = self.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": self.lot_id, "requested_kg": 150, "preferred_date": "2026-12-31"
            }).get_json()["withdrawal_id"]
            self._as_operator(801)
            self.client.post(f"/api/agristore/withdrawals/{wd2}/decision", json={"decision": "approve"})

            # Test rollback on simulated DB failure during release (before commit)
            import blueprints.warehouse_module as wm_mod
            orig_exec = wm_mod._db_exec
            call_count = {"n": 0}
            def failing_exec(c, pg, sq, params=()):
                call_count["n"] += 1
                if call_count["n"] == 4:
                    raise RuntimeError("Simulated DB failure mid-transaction")
                return orig_exec(c, pg, sq, params)
            with patch.object(wm_mod, "_db_exec", side_effect=failing_exec):
                r_fail = self.client.post(f"/api/agristore/withdrawals/{wd2}/release", json={
                    "qr_verification": self.qr_tok, "released_kg": 150
                })
                self.assertEqual(r_fail.status_code, 400)
            conn = sqlite3.connect(self.ag_sqlite)
            self.assertEqual(conn.execute("SELECT remaining_quantity_kg FROM storage_lots WHERE id = ?", (self.lot_id,)).fetchone()[0], 150.0)
            conn.close()

            # Valid complete release
            r_rel2 = self.client.post(f"/api/agristore/withdrawals/{wd2}/release", json={
                "qr_verification": self.qr_tok, "released_kg": 150
            })
            self.assertEqual(r_rel2.status_code, 200)
            self.assertEqual(r_rel2.get_json()["lot_status"], "withdrawn")
            self.assertEqual(r_rel2.get_json()["remaining_quantity_kg"], 0.0)

            # Rack A1 is now available with 0 occupied
            rk_det = self.client.get(f"/api/agristore/inventory/racks/{self.rack_a1}").get_json()
            self.assertEqual(rk_det["rack"]["status"], "available")
            self.assertEqual(rk_det["rack"]["occupied_kg"], 0.0)

    def test_03_admin_access_and_bilingual_ui(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._as_admin()
            r_ui = self.client.get("/agristore/operator/withdrawals")
            self.assertEqual(r_ui.status_code, 200)
            html = r_ui.get_data(as_text=True)
            self.assertIn('data-i18n="wd.title"', html)
            self.assertIn("ಕನ್ನಡ", html)

            r_fm = self.client.get("/agristore/farmer")
            self.assertEqual(r_fm.status_code, 200)
            self.assertIn('data-i18n="wd.reqTitle"', r_fm.get_data(as_text=True))

            r_all = self.client.get("/api/agristore/withdrawals")
            self.assertEqual(r_all.status_code, 200)
            self.assertGreaterEqual(len(r_all.get_json()["withdrawals"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
