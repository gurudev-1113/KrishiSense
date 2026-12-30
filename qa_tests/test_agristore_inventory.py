"""QA Tests for KrishiSense AgriStore Warehouse Inventory UI & APIs."""
import os
import shutil
import sqlite3
import unittest
from unittest.mock import patch

import agristore_db as ag_db
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAgriStoreInventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_inv_test.db")
        cls.client = cls.app.test_client()

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()
            conn = sqlite3.connect(cls.ag_sqlite)
            cls.wh_a = ag_db.new_uuid()
            cls.wh_b = ag_db.new_uuid()
            cls.zone_grain = ag_db.new_uuid()
            cls.zone_veg = ag_db.new_uuid()
            cls.zone_b = ag_db.new_uuid()
            cls.rack_a1 = ag_db.new_uuid()
            cls.rack_a2 = ag_db.new_uuid()
            cls.rack_b1 = ag_db.new_uuid()
            cls.rack_other = ag_db.new_uuid()

            conn.execute(
                "INSERT INTO warehouses (id, code, name, location, district) VALUES (?, ?, ?, ?, ?)",
                (cls.wh_a, "WH-A", "Bantwal Agro Hub", "Bantwal", "Dakshina Kannada"),
            )
            conn.execute(
                "INSERT INTO warehouses (id, code, name, location, district) VALUES (?, ?, ?, ?, ?)",
                (cls.wh_b, "WH-B", "Puttur Cold Store", "Puttur", "Dakshina Kannada"),
            )
            conn.execute(
                "INSERT INTO warehouse_staff (id, warehouse_id, krishisense_user_id, username, role, status) VALUES (?, ?, ?, ?, ?, ?)",
                (ag_db.new_uuid(), cls.wh_a, 501, "op_bantwal", "operator", "active"),
            )
            conn.execute(
                "INSERT INTO warehouse_zones (id, warehouse_id, zone_code, name, storage_type, max_capacity_kg) VALUES (?, ?, ?, ?, ?, ?)",
                (cls.zone_grain, cls.wh_a, "Z-GRN", "Grain Storage", "dry", 2000.0),
            )
            conn.execute(
                "INSERT INTO warehouse_zones (id, warehouse_id, zone_code, name, storage_type, max_capacity_kg) VALUES (?, ?, ?, ?, ?, ?)",
                (cls.zone_veg, cls.wh_a, "Z-VEG", "Vegetable Storage", "cold", 1000.0),
            )
            conn.execute(
                "INSERT INTO warehouse_zones (id, warehouse_id, zone_code, name, storage_type, max_capacity_kg) VALUES (?, ?, ?, ?, ?, ?)",
                (cls.zone_b, cls.wh_b, "Z-B1", "Fruit Storage", "cold", 1500.0),
            )
            conn.execute(
                "INSERT INTO warehouse_capacity (id, warehouse_id, zone_id, total_capacity_kg, reserved_kg, occupied_kg) VALUES (?, ?, ?, ?, ?, ?)",
                (ag_db.new_uuid(), cls.wh_a, cls.zone_grain, 2000.0, 300.0, 500.0),
            )
            conn.execute(
                "INSERT INTO warehouse_racks (id, warehouse_id, zone_id, rack_code, row_label, col_index, capacity_kg, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (cls.rack_a1, cls.wh_a, cls.zone_grain, "A1", "A", 1, 1000.0, "available"),
            )
            conn.execute(
                "INSERT INTO warehouse_racks (id, warehouse_id, zone_id, rack_code, row_label, col_index, capacity_kg, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (cls.rack_a2, cls.wh_a, cls.zone_grain, "A2", "A", 2, 1000.0, "available"),
            )
            conn.execute(
                "INSERT INTO warehouse_racks (id, warehouse_id, zone_id, rack_code, row_label, col_index, capacity_kg, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (cls.rack_b1, cls.wh_a, cls.zone_veg, "B1", "B", 1, 500.0, "available"),
            )
            conn.execute(
                "INSERT INTO warehouse_racks (id, warehouse_id, zone_id, rack_code, row_label, col_index, capacity_kg, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (cls.rack_other, cls.wh_b, cls.zone_b, "C1", "C", 1, 800.0, "available"),
            )
            # Booking must NEVER appear as stored inventory
            conn.execute(
                "INSERT INTO warehouse_bookings (id, booking_ref, warehouse_id, zone_id, farmer_user_id, commodity, requested_kg, start_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ag_db.new_uuid(), "BK-001", cls.wh_a, cls.zone_grain, 42, "Wheat", 300.0, "2026-12-30", "confirmed"),
            )
            lot_a1 = ag_db.new_uuid()
            conn.execute(
                "INSERT INTO storage_lots (id, lot_code, lot_qr_token, warehouse_id, zone_id, rack_id, farmer_user_id, commodity, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (lot_a1, "LOT-RICE-01", "lot_tok_rice_01", cls.wh_a, cls.zone_grain, cls.rack_a1, 42, "Rice", "active"),
            )
            conn.execute(
                "INSERT INTO storage_items (id, lot_id, rack_id, item_name, quantity_kg, bag_count) VALUES (?, ?, ?, ?, ?, ?)",
                (ag_db.new_uuid(), lot_a1, cls.rack_a1, "Sona Masoori Rice", 500.0, 10),
            )
            lot_b = ag_db.new_uuid()
            conn.execute(
                "INSERT INTO storage_lots (id, lot_code, lot_qr_token, warehouse_id, zone_id, rack_id, farmer_user_id, commodity, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (lot_b, "LOT-TOM-99", "lot_tok_tom_99", cls.wh_b, cls.zone_b, cls.rack_other, 99, "Tomato", 200.0 and "active"),
            )
            conn.execute(
                "INSERT INTO storage_items (id, lot_id, rack_id, item_name, quantity_kg, bag_count) VALUES (?, ?, ?, ?, ?, ?)",
                (ag_db.new_uuid(), lot_b, cls.rack_other, "Nati Tomato", 800.0, 40),
            )
            conn.commit()
            conn.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_01_auth_and_farmer_blocked(self):
        self.client.get("/logout")
        self.assertEqual(self.client.get("/agristore/operator/inventory").status_code, 302)
        self.assertEqual(self.client.get("/api/agristore/inventory/warehouses").status_code, 401)

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            with self.client.session_transaction() as s:
                s["user_id"] = 42
                s["username"] = "farmer42"
                s["is_admin"] = False
            self.assertEqual(self.client.get("/agristore/operator/inventory").status_code, 403)
            self.assertEqual(self.client.get("/api/agristore/inventory/warehouses").status_code, 403)

    def test_02_operator_scope_and_cross_warehouse_isolation(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            with self.client.session_transaction() as s:
                s["user_id"] = 501
                s["username"] = "op_bantwal"
                s["is_admin"] = False

            r_page = self.client.get("/agristore/operator/inventory")
            self.assertEqual(r_page.status_code, 200)
            self.assertIn("Warehouse Storage", r_page.get_data(as_text=True))
            self.assertIn("Add New Stock", r_page.get_data(as_text=True))

            # Operator only sees WH-A
            r_whs = self.client.get("/api/agristore/inventory/warehouses")
            self.assertEqual(r_whs.status_code, 200)
            whs = r_whs.get_json()["warehouses"]
            self.assertEqual([w["code"] for w in whs], ["WH-A"])

            # Cross-warehouse access blocked
            self.assertEqual(self.client.get(f"/api/agristore/inventory/warehouses/{self.wh_b}").status_code, 403)
            self.assertEqual(self.client.get(f"/api/agristore/inventory/racks/{self.rack_other}").status_code, 403)

    def test_03_dynamic_zones_racks_capacity_and_rack_details(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            with self.client.session_transaction() as s:
                s["user_id"] = 501
                s["username"] = "op_bantwal"
                s["is_admin"] = False

            r_det = self.client.get(f"/api/agristore/inventory/warehouses/{self.wh_a}")
            self.assertEqual(r_det.status_code, 200)
            payload = r_det.get_json()
            summary = payload["summary"]
            self.assertEqual(summary["total_capacity_kg"], 3000.0)
            self.assertEqual(summary["reserved_kg"], 300.0)
            self.assertEqual(summary["occupied_kg"], 500.0)
            self.assertEqual(summary["available_kg"], 2200.0)

            zones = {z["zone_code"]: z for z in payload["zones"]}
            self.assertEqual(set(zones.keys()), {"Z-GRN", "Z-VEG"})
            a1 = [r for r in zones["Z-GRN"]["racks"] if r["rack_code"] == "A1"][0]
            self.assertEqual(a1["status"], "partial")
            self.assertEqual(a1["occupied_kg"], 500.0)
            self.assertEqual(a1["occupancy_pct"], 50.0)

            # Rack A1 details: shows Rice, never shows Wheat booking, never leaks PII
            r_a1 = self.client.get(f"/api/agristore/inventory/racks/{self.rack_a1}")
            self.assertEqual(r_a1.status_code, 200)
            d_a1 = r_a1.get_json()
            self.assertEqual(len(d_a1["items"]), 1)
            self.assertEqual(d_a1["items"][0]["product_name"], "Sona Masoori Rice")
            self.assertEqual(d_a1["items"][0]["lot_code"], "LOT-RICE-01")
            self.assertEqual(d_a1["items"][0]["farmer_ref"], "FRM-0042")

            # Empty rack A2
            r_a2 = self.client.get(f"/api/agristore/inventory/racks/{self.rack_a2}")
            self.assertEqual(r_a2.status_code, 200)
            self.assertEqual(r_a2.get_json()["items"], [])
            self.assertEqual(r_a2.get_json()["empty_message"], "No stock currently stored in this rack.")

            # Search filter for LOT-RICE-01
            r_search = self.client.get(f"/api/agristore/inventory/warehouses/{self.wh_a}?q=LOT-RICE-01")
            self.assertEqual(r_search.status_code, 200)
            self.assertEqual(len(r_search.get_json()["zones"]), 1)
            self.assertEqual([r["rack_code"] for r in r_search.get_json()["zones"][0]["racks"]], ["A1"])

    def test_04_platform_admin_sees_all_warehouses(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            with self.client.session_transaction() as s:
                s["user_id"] = "admin"
                s["username"] = "admin"
                s["is_admin"] = True

            r_whs = self.client.get("/api/agristore/inventory/warehouses")
            self.assertEqual(r_whs.status_code, 200)
            codes = sorted(w["code"] for w in r_whs.get_json()["warehouses"])
            self.assertEqual(codes, ["WH-A", "WH-B"])

            r_b = self.client.get(f"/api/agristore/inventory/racks/{self.rack_other}")
            self.assertEqual(r_b.status_code, 200)
            self.assertEqual(r_b.get_json()["rack"]["status"], "full")
            self.assertEqual(r_b.get_json()["items"][0]["product_name"], "Nati Tomato")


if __name__ == "__main__":
    unittest.main(verbosity=2)
