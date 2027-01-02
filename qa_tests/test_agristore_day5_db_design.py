"""Day 5 Database Design & Integrity Validation Tests (Isolated Test DB Only)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import agristore_db as ag_db


PROPOSED_DESIGN_DDL = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS storage_types (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS crop_catalogue (
    id TEXT PRIMARY KEY,
    crop_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    standard_bag_weight_kg REAL NOT NULL CHECK (standard_bag_weight_kg > 0)
);
CREATE TABLE IF NOT EXISTS crop_storage_rates (
    id TEXT PRIMARY KEY,
    crop_id TEXT NOT NULL REFERENCES crop_catalogue(id) ON DELETE RESTRICT,
    storage_type_id TEXT NOT NULL REFERENCES storage_types(id) ON DELETE RESTRICT,
    rate_per_kg_day REAL NOT NULL CHECK (rate_per_kg_day >= 0),
    UNIQUE (crop_id, storage_type_id)
);
CREATE TABLE IF NOT EXISTS rate_history (
    id TEXT PRIMARY KEY,
    rate_id TEXT NOT NULL REFERENCES crop_storage_rates(id) ON DELETE RESTRICT,
    previous_rate REAL NOT NULL CHECK (previous_rate >= 0),
    new_rate REAL NOT NULL CHECK (new_rate >= 0),
    changed_by_admin_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS parent_bookings (
    id TEXT PRIMARY KEY,
    parent_booking_ref TEXT NOT NULL UNIQUE,
    farmer_user_id INTEGER NOT NULL,
    crop_id TEXT NOT NULL REFERENCES crop_catalogue(id) ON DELETE RESTRICT,
    storage_type_id TEXT NOT NULL REFERENCES storage_types(id) ON DELETE RESTRICT,
    total_requested_kg REAL NOT NULL CHECK (total_requested_kg > 0),
    allow_split INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'partial', 'confirmed', 'cancelled', 'completed'))
);
CREATE TABLE IF NOT EXISTS booking_allocations (
    id TEXT PRIMARY KEY,
    allocation_ref TEXT NOT NULL UNIQUE,
    parent_booking_id TEXT NOT NULL REFERENCES parent_bookings(id) ON DELETE RESTRICT,
    warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    zone_id TEXT NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
    requested_kg REAL NOT NULL CHECK (requested_kg > 0),
    agreed_rate_per_kg_day REAL NOT NULL CHECK (agreed_rate_per_kg_day >= 0),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'cancel_requested', 'cancelled', 'completed'))
);
"""


class TestAgriStoreDay5DBDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="agristore_day5_")
        cls.db_path = os.path.join(cls.tmp, "day5_design.db")
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.db_path}):
            ag_db.init_agristore_db()
        conn = sqlite3.connect(cls.db_path)
        conn.executescript(PROPOSED_DESIGN_DDL)

        cls.wh1 = ag_db.new_uuid()
        cls.wh2 = ag_db.new_uuid()
        cls.z1 = ag_db.new_uuid()
        cls.z2 = ag_db.new_uuid()
        cls.st_dry = ag_db.new_uuid()
        cls.crop_rice = ag_db.new_uuid()
        cls.rate_id = ag_db.new_uuid()

        conn.execute("INSERT INTO warehouses (id, code, name, location, district) VALUES (?, 'WH-1', 'W1', 'L1', 'D1')", (cls.wh1,))
        conn.execute("INSERT INTO warehouses (id, code, name, location, district) VALUES (?, 'WH-2', 'W2', 'L2', 'D2')", (cls.wh2,))
        conn.execute("INSERT INTO warehouse_zones (id, warehouse_id, zone_code, name, storage_type, max_capacity_kg) VALUES (?, ?, 'Z1', 'Dry 1', 'dry', 500)", (cls.z1, cls.wh1))
        conn.execute("INSERT INTO warehouse_zones (id, warehouse_id, zone_code, name, storage_type, max_capacity_kg) VALUES (?, ?, 'Z2', 'Dry 2', 'dry', 500)", (cls.z2, cls.wh2))
        conn.execute("INSERT INTO warehouse_capacity (id, warehouse_id, zone_id, total_capacity_kg, reserved_kg, occupied_kg) VALUES (?, ?, ?, 500, 0, 0)", (ag_db.new_uuid(), cls.wh1, cls.z1))
        conn.execute("INSERT INTO warehouse_capacity (id, warehouse_id, zone_id, total_capacity_kg, reserved_kg, occupied_kg) VALUES (?, ?, ?, 500, 0, 0)", (ag_db.new_uuid(), cls.wh2, cls.z2))
        cls.st_dry = conn.execute("SELECT id FROM storage_types WHERE code = 'dry'").fetchone()[0]
        conn.execute("INSERT INTO crop_catalogue (id, crop_code, name, standard_bag_weight_kg) VALUES (?, 'RICE', 'Rice', 50.0)", (cls.crop_rice,))
        conn.execute("INSERT INTO crop_storage_rates (id, crop_id, storage_type_id, rate_per_kg_day) VALUES (?, ?, ?, 0.65)", (cls.rate_id, cls.crop_rice, cls.st_dry))
        conn.commit()
        conn.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _conn(self):
        c = sqlite3.connect(self.db_path)
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def test_01_parent_booking_single_and_split_allocations_and_rejection_isolation(self):
        conn = self._conn()
        try:
            # Single allocation == parent total (300 == 300)
            pb1 = ag_db.new_uuid()
            conn.execute("INSERT INTO parent_bookings (id, parent_booking_ref, farmer_user_id, crop_id, storage_type_id, total_requested_kg, allow_split, preferred_start_date) VALUES (?, 'PB-1', 10, ?, ?, 300, 0, '2026-12-31')", (pb1, self.crop_rice, self.st_dry))
            rate_snap = conn.execute("SELECT rate_per_kg_day FROM crop_storage_rates WHERE id = ?", (self.rate_id,)).fetchone()[0]
            conn.execute("INSERT INTO booking_allocations (id, allocation_ref, parent_booking_id, warehouse_id, zone_id, requested_kg, agreed_rate_per_kg_day, status) VALUES (?, 'AL-1', ?, ?, ?, 300, ?, 'approved')", (ag_db.new_uuid(), pb1, self.wh1, self.z1, rate_snap))
            total_alloc = conn.execute("SELECT SUM(requested_kg) FROM booking_allocations WHERE parent_booking_id = ?", (pb1,)).fetchone()[0]
            self.assertEqual(total_alloc, 300.0)

            # Multi-warehouse split allocation (200 + 250 == 450), one rejected does not corrupt approved one
            pb2 = ag_db.new_uuid()
            conn.execute("INSERT INTO parent_bookings (id, parent_booking_ref, farmer_user_id, crop_id, storage_type_id, total_requested_kg, allow_split, preferred_start_date) VALUES (?, 'PB-2', 11, ?, ?, 450, 1, '2026-12-31')", (pb2, self.crop_rice, self.st_dry))
            al_ok = ag_db.new_uuid()
            al_rej = ag_db.new_uuid()
            conn.execute("INSERT INTO booking_allocations (id, allocation_ref, parent_booking_id, warehouse_id, zone_id, requested_kg, agreed_rate_per_kg_day, status) VALUES (?, 'AL-2A', ?, ?, ?, 200, ?, 'approved')", (al_ok, pb2, self.wh1, self.z1, rate_snap))
            conn.execute("INSERT INTO booking_allocations (id, allocation_ref, parent_booking_id, warehouse_id, zone_id, requested_kg, agreed_rate_per_kg_day, status) VALUES (?, 'AL-2B', ?, ?, ?, 250, ?, 'rejected')", (al_rej, pb2, self.wh2, self.z2, rate_snap))
            self.assertEqual(conn.execute("SELECT status FROM booking_allocations WHERE id = ?", (al_ok,)).fetchone()[0], "approved")
            self.assertEqual(conn.execute("SELECT status FROM booking_allocations WHERE id = ?", (al_rej,)).fetchone()[0], "rejected")
            conn.commit()
        finally:
            conn.close()

    def test_02_rate_snapshot_immutable_after_rate_update(self):
        conn = self._conn()
        try:
            # Update common rate from 0.65 -> 0.90 and log rate_history
            conn.execute("INSERT INTO rate_history (id, rate_id, previous_rate, new_rate, changed_by_admin_id) VALUES (?, ?, 0.65, 0.90, 1)", (ag_db.new_uuid(), self.rate_id))
            conn.execute("UPDATE crop_storage_rates SET rate_per_kg_day = 0.90 WHERE id = ?", (self.rate_id,))
            conn.commit()

            # Existing allocation AL-1 still retains 0.65 snapshot
            snap = conn.execute("SELECT agreed_rate_per_kg_day FROM booking_allocations WHERE allocation_ref = 'AL-1'").fetchone()[0]
            self.assertEqual(snap, 0.65)
        finally:
            conn.close()

    def test_03_capacity_constraints_and_fk_enforcement(self):
        conn = self._conn()
        try:
            # Capacity cannot become negative
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE warehouse_capacity SET reserved_kg = -10 WHERE zone_id = ?", (self.z1,))
            # Capacity cannot exceed total_capacity_kg (500)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE warehouse_capacity SET reserved_kg = 400, occupied_kg = 200 WHERE zone_id = ?", (self.z1,))
            # Foreign key prevents invalid warehouse reference
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO warehouse_zones (id, warehouse_id, zone_code, name, storage_type, max_capacity_kg) VALUES (?, 'missing-wh', 'ZX', 'Bad', 'dry', 100)", (ag_db.new_uuid(),))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
