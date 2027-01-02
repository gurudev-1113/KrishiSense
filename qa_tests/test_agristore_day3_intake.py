"""QA Tests for Day 2 Fixes + Day 3 Product Intake, Inspection, Allocation, Lot & QR."""
import os
import shutil
import unittest
from unittest.mock import patch

import agristore_db as ag_db
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAgriStoreDay3Intake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_day3_test.db")
        cls.client = cls.app.test_client()

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()
            with cls.client.session_transaction() as s:
                s["user_id"] = "admin"
                s["username"] = "admin"
                s["is_admin"] = True
                s["agristore_preview_role"] = "admin"

            cls.wh1 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D3-1", "name": "Mangalore Agro Hub", "location": "Mangalore", "district": "Dakshina Kannada"
            }).get_json()["warehouse"]["id"]
            cls.wh2 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D3-2", "name": "Udupi Store", "location": "Udupi", "district": "Udupi"
            }).get_json()["warehouse"]["id"]
            cls.z1 = cls.client.post("/api/agristore/admin/zones", json={
                "warehouse_id": cls.wh1, "zone_code": "Z-DRY", "name": "Grain Storage", "storage_type": "dry", "max_capacity_kg": 1000
            }).get_json()["zone_id"]
            cls.z2 = cls.client.post("/api/agristore/admin/zones", json={
                "warehouse_id": cls.wh2, "zone_code": "Z-U2", "name": "Cold Storage", "storage_type": "cold", "max_capacity_kg": 1000
            }).get_json()["zone_id"]
            cls.client.post("/api/agristore/admin/racks", json={
                "warehouse_id": cls.wh1, "zone_id": cls.z1, "row_label": "A", "count": 2, "capacity_kg": 300
            })
            cls.client.post("/api/agristore/admin/racks", json={
                "warehouse_id": cls.wh2, "zone_id": cls.z2, "row_label": "B", "count": 1, "capacity_kg": 300
            })
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh1, "krishisense_user_id": 601, "username": "op601", "role": "operator"
            })
            # Fetch rack IDs
            wh1_det = cls.client.get(f"/api/agristore/inventory/warehouses/{cls.wh1}").get_json()
            racks = wh1_det["zones"][0]["racks"]
            cls.rack_a1 = [r["id"] for r in racks if r["rack_code"] == "A1"][0]
            cls.rack_a2 = [r["id"] for r in racks if r["rack_code"] == "A2"][0]
            wh2_det = cls.client.get(f"/api/agristore/inventory/warehouses/{cls.wh2}").get_json()
            cls.rack_b1 = wh2_det["zones"][0]["racks"][0]["id"]

            # Put A2 in maintenance
            cls.client.post(f"/api/agristore/admin/racks/{cls.rack_a2}/status", json={"status": "maintenance"})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _login_farmer(self, uid=701):
        with self.client.session_transaction() as s:
            s["user_id"] = uid
            s["username"] = f"farmer_{uid}"
            s["is_admin"] = False
            s.pop("agristore_preview_role", None)

    def _login_operator(self):
        with self.client.session_transaction() as s:
            s["user_id"] = 601
            s["username"] = "op601"
            s["is_admin"] = False
            s.pop("agristore_preview_role", None)

    def test_01_day2_warehouse_edit_farmer_booking_and_cancellation(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            # Deactivate wh2 -> farmer booking rejected
            with self.client.session_transaction() as s:
                s["user_id"] = "admin"; s["is_admin"] = True; s["agristore_preview_role"] = "admin"
            self.assertEqual(self.client.post(f"/api/agristore/admin/warehouses/{self.wh2}", json={
                "name": "Udupi Store", "location": "Udupi", "district": "Udupi", "status": "inactive"
            }).status_code, 200)

            self._login_farmer(701)
            whs = self.client.get("/api/agristore/farmer/warehouses").get_json()["warehouses"]
            self.assertEqual([w["id"] for w in whs], [self.wh1])

            # Inactive wh2 rejects booking
            self.assertEqual(self.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": self.wh2, "zone_id": self.z2, "commodity": "Rice", "requested_kg": 100, "start_date": "2026-12-31"
            }).status_code, 400)
            # Insufficient capacity rejected
            self.assertEqual(self.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": self.wh1, "zone_id": self.z1, "commodity": "Rice", "requested_kg": 5000, "start_date": "2026-12-31"
            }).status_code, 400)

            # Valid booking -> approve -> cancel releases reserved_kg
            r_bk = self.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": self.wh1, "zone_id": self.z1, "commodity": "Maize", "requested_kg": 200, "start_date": "2026-12-31"
            })
            self.assertEqual(r_bk.status_code, 201)
            bk_id = r_bk.get_json()["booking_id"]

            self._login_operator()
            self.assertEqual(self.client.post(f"/api/agristore/bookings/{bk_id}/decision", json={"decision": "approve"}).status_code, 200)
            # Duplicate approval blocked
            self.assertEqual(self.client.post(f"/api/agristore/bookings/{bk_id}/decision", json={"decision": "approve"}).status_code, 400)

            self._login_farmer(701)
            # Confirmed booking requires mandatory reason + operator approval
            self.assertEqual(self.client.post(f"/api/agristore/farmer/bookings/{bk_id}/cancel", json={}).status_code, 400)
            r_creq = self.client.post(f"/api/agristore/farmer/bookings/{bk_id}/cancel", json={"reason": "Harvest delayed"})
            self.assertEqual(r_creq.status_code, 202)
            creq_id = r_creq.get_json()["cancellation_request_id"]

            self._login_operator()
            # Capacity still reserved until operator approves cancellation
            self.assertEqual(self.client.get(f"/api/agristore/inventory/warehouses/{self.wh1}").get_json()["summary"]["reserved_kg"], 200.0)
            self.assertEqual(self.client.post(f"/api/agristore/cancellations/{creq_id}/decision", json={"decision": "approve"}).status_code, 200)
            wh_det = self.client.get(f"/api/agristore/inventory/warehouses/{self.wh1}").get_json()
            self.assertEqual(wh_det["summary"]["reserved_kg"], 0.0)

    def test_02_day3_full_intake_inspection_allocation_lot_qr_and_farmer_portal(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._login_farmer(702)
            bk_id = self.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": self.wh1, "zone_id": self.z1, "commodity": "Rice", "requested_kg": 250, "start_date": "2026-12-31"
            }).get_json()["booking_id"]

            # Pending booking cannot enter intake
            self._login_operator()
            self.assertEqual(self.client.get("/agristore/operator/intake").status_code, 200)
            self.assertEqual(self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 702, "gross_weight_kg": 200, "tare_weight_kg": 0
            }).status_code, 400)

            # Approve booking
            self.assertEqual(self.client.post(f"/api/agristore/bookings/{bk_id}/decision", json={"decision": "approve"}).status_code, 200)

            # Farmer cannot start intake
            self._login_farmer(702)
            self.assertEqual(self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 702, "gross_weight_kg": 200, "tare_weight_kg": 0
            }).status_code, 403)

            # Weighing validations
            self._login_operator()
            # Wrong farmer ID rejected
            self.assertEqual(self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 999, "gross_weight_kg": 200, "tare_weight_kg": 0
            }).status_code, 400)
            # Zero/negative net weight rejected
            self.assertEqual(self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 702, "gross_weight_kg": 50, "tare_weight_kg": 60
            }).status_code, 400)
            # Excess weight without exception rejected
            self.assertEqual(self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 702, "gross_weight_kg": 280, "tare_weight_kg": 10
            }).status_code, 400)

            # Valid intake start (220 - 20 = 200 kg)
            r_in = self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 702, "product_name": "Sona Masoori Rice",
                "gross_weight_kg": 220, "tare_weight_kg": 20, "bag_count": 4
            })
            self.assertEqual(r_in.status_code, 201)
            intake_id = r_in.get_json()["intake_id"]
            self.assertEqual(r_in.get_json()["net_weight_kg"], 200.0)

            # Duplicate intake rejected
            self.assertEqual(self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 702, "gross_weight_kg": 200, "tare_weight_kg": 0
            }).status_code, 409)

            # Inspection: invalid moisture rejected
            self.assertEqual(self.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={
                "moisture_pct": 120, "outcome": "accepted"
            }).status_code, 400)
            # Reinspection keeps pending
            self.assertEqual(self.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={
                "moisture_pct": 14.0, "outcome": "requires_reinspection"
            }).status_code, 200)
            # Cannot allocate while reinspection
            self.assertEqual(self.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
                "zone_id": self.z1, "rack_id": self.rack_a1
            }).status_code, 400)

            # Pass inspection
            self.assertEqual(self.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={
                "moisture_pct": 12.2, "quality_grade": "Grade A", "outcome": "accepted"
            }).status_code, 200)

            # Blocked rack A2 rejected; cross-warehouse rack B1 rejected
            self.assertEqual(self.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
                "zone_id": self.z1, "rack_id": self.rack_a2
            }).status_code, 400)
            self.assertEqual(self.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
                "zone_id": self.z1, "rack_id": self.rack_b1
            }).status_code, 400)

            # Valid allocation to A1
            r_al = self.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
                "zone_id": self.z1, "rack_id": self.rack_a1
            })
            self.assertEqual(r_al.status_code, 201)
            al = r_al.get_json()
            lot_id = al["lot_id"]
            qr_tok = al["lot_qr_token"]

            # Duplicate allocation rejected
            self.assertEqual(self.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
                "zone_id": self.z1, "rack_id": self.rack_a1
            }).status_code, 400)

            # Inventory UI updated with real lot
            r_rk = self.client.get(f"/api/agristore/inventory/racks/{self.rack_a1}").get_json()
            self.assertEqual(r_rk["rack"]["occupied_kg"], 200.0)
            self.assertEqual(r_rk["items"][0]["lot_code"], al["lot_code"])

            # Storage Lot QR download & public verify (zero PII)
            r_png = self.client.get(f"/api/agristore/lots/{lot_id}/qr/download")
            self.assertEqual(r_png.status_code, 200)
            self.assertEqual(r_png.mimetype, "image/png")

            self.client.get("/logout")
            r_ver = self.client.get(f"/api/agristore/lots/verify/{qr_tok}")
            self.assertEqual(r_ver.status_code, 200)
            ver_json = r_ver.get_json()
            self.assertTrue(ver_json["valid"])
            self.assertNotIn("farmer_user_id", ver_json)
            self.assertEqual(self.client.get("/api/agristore/lots/verify/bad_token").status_code, 404)
            # Unauthenticated cannot view full lot
            self.assertEqual(self.client.get(f"/api/agristore/lots/{lot_id}").status_code, 401)

            # Farmer 702 sees lot & receipt; Farmer 999 blocked
            self._login_farmer(999)
            self.assertEqual(self.client.get(f"/api/agristore/lots/{lot_id}").status_code, 403)
            self._login_farmer(702)
            self.assertEqual(self.client.get(f"/api/agristore/lots/{lot_id}").status_code, 200)
            lots = self.client.get("/api/agristore/farmer/lots").get_json()["lots"]
            self.assertEqual(len(lots), 1)
            self.assertEqual(lots[0]["lot_code"], al["lot_code"])

    def test_03_rejected_inspection_creates_no_lot_and_releases_reserved(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._login_farmer(703)
            bk_id = self.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": self.wh1, "zone_id": self.z1, "commodity": "Wheat", "requested_kg": 100, "start_date": "2026-12-31"
            }).get_json()["booking_id"]
            self._login_operator()
            self.client.post(f"/api/agristore/bookings/{bk_id}/decision", json={"decision": "approve"})
            intake_id = self.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 703, "gross_weight_kg": 100, "tare_weight_kg": 0
            }).get_json()["intake_id"]
            r_rej = self.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={
                "moisture_pct": 28.5, "outcome": "rejected", "remarks": "High moisture & mold"
            })
            self.assertEqual(r_rej.status_code, 200)
            self.assertEqual(r_rej.get_json()["intake_status"], "rejected")
            wh_det = self.client.get(f"/api/agristore/inventory/warehouses/{self.wh1}").get_json()
            self.assertEqual(wh_det["summary"]["reserved_kg"], 0.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
