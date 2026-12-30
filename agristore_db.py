"""
Dedicated database adapter and schema foundation for KrishiSense AgriStore.
- Strictly isolated from the existing KrishiSense database (DATABASE_URL / users.db).
- Uses AGRISTORE_SUPABASE_URL, AGRISTORE_SUPABASE_ANON_KEY, and AGRISTORE_DATABASE_URL.
- Never silently falls back to the existing KrishiSense database.
"""

import os
import sqlite3
import threading
import uuid
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import psycopg2
    from psycopg2 import pool as pg_pool
    from psycopg2.extras import RealDictCursor
    HAS_PSYCOPG2 = True
except ImportError:
    psycopg2 = None
    pg_pool = None
    RealDictCursor = None
    HAS_PSYCOPG2 = False


class AgriStoreConfigError(RuntimeError):
    """Raised when the dedicated AgriStore database configuration is missing or invalid."""


_POOL = None
_POOL_LOCK = threading.Lock()

AGRISTORE_TABLES = [
    "warehouses",
    "warehouse_zones",
    "warehouse_racks",
    "warehouse_staff",
    "warehouse_capacity",
    "warehouse_bookings",
    "warehouse_intakes",
    "storage_lots",
    "storage_items",
    "storage_movements",
    "storage_inspections",
    "storage_withdrawals",
    "warehouse_devices",
    "warehouse_readings",
    "storage_charges",
    "storage_payments",
    "storage_receipts",
    "warehouse_incidents",
    "warehouse_access_logs",
]


def _normalize_pg_url(url: str) -> str:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "sslmode" not in qs:
        qs["sslmode"] = ["require"]
    return urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))


def get_agristore_config():
    return {
        "supabase_url": (os.environ.get("AGRISTORE_SUPABASE_URL") or "").strip(),
        "anon_key_set": bool((os.environ.get("AGRISTORE_SUPABASE_ANON_KEY") or "").strip()),
        "database_url": (os.environ.get("AGRISTORE_DATABASE_URL") or "").strip(),
        "test_sqlite_path": (os.environ.get("AGRISTORE_TEST_SQLITE_PATH") or "").strip(),
    }


def is_agristore_db_configured() -> bool:
    cfg = get_agristore_config()
    if cfg["test_sqlite_path"]:
        return True
    return bool(cfg["database_url"] and HAS_PSYCOPG2)


def _assert_isolated_from_krishisense():
    """Ensure AgriStore never silently targets the existing KrishiSense database."""
    cfg = get_agristore_config()
    ag_url = cfg["database_url"]
    ks_url = (os.environ.get("DATABASE_URL") or "").strip()
    if ag_url and ks_url and ag_url == ks_url:
        raise AgriStoreConfigError(
            "AGRISTORE_DATABASE_URL must target a separate Supabase project, not KrishiSense DATABASE_URL."
        )


def _get_pg_pool():
    global _POOL
    _assert_isolated_from_krishisense()
    cfg = get_agristore_config()
    if not cfg["database_url"]:
        raise AgriStoreConfigError("AGRISTORE_DATABASE_URL is not configured.")
    if not HAS_PSYCOPG2:
        raise AgriStoreConfigError("psycopg2 is required for AgriStore PostgreSQL connections.")
    if _POOL is None:
        with _POOL_LOCK:
            if _POOL is None:
                dsn = _normalize_pg_url(cfg["database_url"])
                _POOL = pg_pool.ThreadedConnectionPool(1, 10, dsn, connect_timeout=5)
    return _POOL


def reset_agristore_pool():
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None:
            try:
                _POOL.closeall()
            except Exception:
                pass
            _POOL = None


def get_agristore_connection():
    """Return a dedicated AgriStore DB connection. Never falls back to KrishiSense DB."""
    cfg = get_agristore_config()
    if cfg["test_sqlite_path"]:
        conn = sqlite3.connect(cfg["test_sqlite_path"], timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    if not cfg["database_url"]:
        raise AgriStoreConfigError(
            "AGRISTORE_DATABASE_URL is not configured. Please set it in .env for the dedicated KrishiSense AgriStore Supabase project."
        )
    pool = _get_pg_pool()
    return pool.getconn()


def release_agristore_connection(conn):
    if conn is None:
        return
    if isinstance(conn, sqlite3.Connection):
        conn.close()
        return
    if _POOL is not None:
        try:
            _POOL.putconn(conn)
        except Exception:
            pass


def verify_agristore_connection():
    """Perform a read-only connectivity and isolation check."""
    cfg = get_agristore_config()
    if not is_agristore_db_configured():
        return {
            "configured": False,
            "connected": False,
            "isolated": True,
            "status": "missing_configuration",
            "message": "AGRISTORE_DATABASE_URL is not configured.",
        }

    _assert_isolated_from_krishisense()
    conn = get_agristore_connection()
    try:
        if isinstance(conn, sqlite3.Connection):
            row = conn.execute("SELECT 1").fetchone()
            return {
                "configured": True,
                "connected": bool(row and row[0] == 1),
                "isolated": True,
                "backend": "sqlite_isolated_test",
                "supabase_url_set": bool(cfg["supabase_url"]),
            }
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), 1")
            db_name, ok = cur.fetchone()
        return {
            "configured": True,
            "connected": ok == 1,
            "isolated": True,
            "backend": "postgresql",
            "database": db_name,
            "supabase_url_set": bool(cfg["supabase_url"]),
        }
    finally:
        release_agristore_connection(conn)


def _postgres_schema_sql() -> str:
    return """
    CREATE EXTENSION IF NOT EXISTS pgcrypto;

    CREATE TABLE IF NOT EXISTS warehouses (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        code VARCHAR(40) NOT NULL UNIQUE,
        name VARCHAR(160) NOT NULL,
        location VARCHAR(160) NOT NULL,
        district VARCHAR(100) NOT NULL,
        state VARCHAR(80) NOT NULL DEFAULT 'Karnataka',
        status VARCHAR(24) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'maintenance')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS warehouse_zones (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_code VARCHAR(40) NOT NULL,
        name VARCHAR(120) NOT NULL,
        storage_type VARCHAR(40) NOT NULL DEFAULT 'ambient' CHECK (storage_type IN ('ambient', 'cold', 'dry', 'controlled')),
        max_capacity_kg NUMERIC(14, 2) NOT NULL CHECK (max_capacity_kg > 0),
        status VARCHAR(24) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'full')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (warehouse_id, zone_code)
    );
    CREATE INDEX IF NOT EXISTS idx_wh_zones_wh ON warehouse_zones(warehouse_id);

    CREATE TABLE IF NOT EXISTS warehouse_racks (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id UUID NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        rack_code VARCHAR(24) NOT NULL,
        row_label VARCHAR(16) NOT NULL DEFAULT 'A',
        col_index INTEGER NOT NULL DEFAULT 1 CHECK (col_index > 0),
        capacity_kg NUMERIC(14, 2) NOT NULL CHECK (capacity_kg > 0),
        status VARCHAR(24) NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'partial', 'full', 'maintenance')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (zone_id, rack_code)
    );
    CREATE INDEX IF NOT EXISTS idx_wh_racks_wh_zone ON warehouse_racks(warehouse_id, zone_id);

    CREATE TABLE IF NOT EXISTS warehouse_staff (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        krishisense_user_id INTEGER NOT NULL,
        username VARCHAR(120) NOT NULL,
        role VARCHAR(32) NOT NULL DEFAULT 'operator' CHECK (role IN ('operator', 'supervisor', 'inspector')),
        status VARCHAR(24) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'suspended')),
        assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (warehouse_id, krishisense_user_id)
    );
    CREATE INDEX IF NOT EXISTS idx_wh_staff_user ON warehouse_staff(krishisense_user_id, status);

    CREATE TABLE IF NOT EXISTS warehouse_capacity (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id UUID NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        total_capacity_kg NUMERIC(14, 2) NOT NULL CHECK (total_capacity_kg >= 0),
        reserved_kg NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (reserved_kg >= 0),
        occupied_kg NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (occupied_kg >= 0),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CHECK (reserved_kg + occupied_kg <= total_capacity_kg),
        UNIQUE (warehouse_id, zone_id)
    );

    CREATE TABLE IF NOT EXISTS warehouse_bookings (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        booking_ref VARCHAR(48) NOT NULL UNIQUE,
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id UUID REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        commodity VARCHAR(100) NOT NULL,
        requested_kg NUMERIC(12, 2) NOT NULL CHECK (requested_kg > 0),
        start_date DATE NOT NULL,
        end_date DATE,
        status VARCHAR(24) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'cancelled', 'completed')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_wh_bookings_farmer ON warehouse_bookings(farmer_user_id, status);

    CREATE TABLE IF NOT EXISTS storage_lots (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        lot_code VARCHAR(48) NOT NULL UNIQUE,
        lot_qr_token VARCHAR(96) NOT NULL UNIQUE,
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id UUID NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        booking_id UUID REFERENCES warehouse_bookings(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        commodity VARCHAR(100) NOT NULL,
        variety VARCHAR(100),
        grade VARCHAR(40),
        status VARCHAR(24) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'partial_withdrawn', 'withdrawn', 'quarantined')),
        intake_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_storage_lots_farmer ON storage_lots(farmer_user_id, status);
    CREATE INDEX IF NOT EXISTS idx_storage_lots_wh ON storage_lots(warehouse_id, zone_id);

    CREATE TABLE IF NOT EXISTS storage_items (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        lot_id UUID NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        item_name VARCHAR(120) NOT NULL,
        quantity_kg NUMERIC(12, 2) NOT NULL CHECK (quantity_kg >= 0),
        bag_count INTEGER NOT NULL DEFAULT 0 CHECK (bag_count >= 0),
        unit_weight_kg NUMERIC(10, 2) CHECK (unit_weight_kg IS NULL OR unit_weight_kg > 0),
        moisture_pct NUMERIC(5, 2) CHECK (moisture_pct IS NULL OR (moisture_pct >= 0 AND moisture_pct <= 100)),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_storage_items_lot ON storage_items(lot_id);

    CREATE TABLE IF NOT EXISTS storage_movements (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        lot_id UUID NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        from_zone_id UUID REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        to_zone_id UUID REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        movement_type VARCHAR(24) NOT NULL CHECK (movement_type IN ('intake', 'transfer', 'withdrawal', 'adjustment')),
        quantity_kg NUMERIC(12, 2) NOT NULL CHECK (quantity_kg > 0),
        operator_user_id INTEGER,
        notes TEXT,
        occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_storage_movements_lot ON storage_movements(lot_id, occurred_at);

    CREATE TABLE IF NOT EXISTS storage_inspections (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        lot_id UUID NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        inspector_user_id INTEGER,
        moisture_pct NUMERIC(5, 2) CHECK (moisture_pct IS NULL OR (moisture_pct >= 0 AND moisture_pct <= 100)),
        pest_status VARCHAR(40),
        quality_grade VARCHAR(40),
        passed BOOLEAN NOT NULL DEFAULT TRUE,
        remarks TEXT,
        inspected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS warehouse_devices (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id UUID REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        device_code VARCHAR(64) NOT NULL UNIQUE,
        device_type VARCHAR(48) NOT NULL DEFAULT 'env_node',
        status VARCHAR(24) NOT NULL DEFAULT 'offline' CHECK (status IN ('online', 'offline', 'maintenance')),
        last_seen_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS warehouse_readings (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        device_id UUID NOT NULL REFERENCES warehouse_devices(id) ON DELETE RESTRICT,
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        temperature_c NUMERIC(6, 2),
        humidity_pct NUMERIC(5, 2) CHECK (humidity_pct IS NULL OR (humidity_pct >= 0 AND humidity_pct <= 100)),
        moisture_pct NUMERIC(5, 2) CHECK (moisture_pct IS NULL OR (moisture_pct >= 0 AND moisture_pct <= 100)),
        co2_ppm NUMERIC(8, 2),
        recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_wh_readings_wh_ts ON warehouse_readings(warehouse_id, recorded_at);

    CREATE TABLE IF NOT EXISTS storage_charges (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        lot_id UUID NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        billing_start DATE NOT NULL,
        billing_end DATE,
        rate_per_kg_day NUMERIC(10, 4) NOT NULL CHECK (rate_per_kg_day >= 0),
        total_amount NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
        currency VARCHAR(8) NOT NULL DEFAULT 'INR',
        status VARCHAR(24) NOT NULL DEFAULT 'accruing' CHECK (status IN ('accruing', 'invoiced', 'paid', 'waived')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_storage_charges_farmer ON storage_charges(farmer_user_id, status);

    CREATE TABLE IF NOT EXISTS storage_payments (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        charge_id UUID NOT NULL REFERENCES storage_charges(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
        payment_method VARCHAR(40) NOT NULL,
        reference_no VARCHAR(80) NOT NULL UNIQUE,
        status VARCHAR(24) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'completed', 'failed', 'refunded')),
        paid_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS storage_receipts (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        receipt_no VARCHAR(64) NOT NULL UNIQUE,
        payment_id UUID NOT NULL REFERENCES storage_payments(id) ON DELETE RESTRICT,
        lot_id UUID NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        amount NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
        issued_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS warehouse_incidents (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id UUID REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        lot_id UUID REFERENCES storage_lots(id) ON DELETE RESTRICT,
        reported_by_user_id INTEGER,
        severity VARCHAR(20) NOT NULL DEFAULT 'medium' CHECK (severity IN ('low', 'medium', 'high', 'critical')),
        category VARCHAR(60) NOT NULL,
        description TEXT NOT NULL,
        status VARCHAR(24) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'investigating', 'resolved')),
        reported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        resolved_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS warehouse_access_logs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        warehouse_id UUID REFERENCES warehouses(id) ON DELETE RESTRICT,
        actor_user_id INTEGER,
        actor_role VARCHAR(32) NOT NULL,
        action VARCHAR(80) NOT NULL,
        resource_type VARCHAR(60),
        resource_id VARCHAR(80),
        outcome VARCHAR(24) NOT NULL DEFAULT 'allowed' CHECK (outcome IN ('allowed', 'denied', 'error')),
        ip_address VARCHAR(64),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_wh_access_logs_actor ON warehouse_access_logs(actor_user_id, created_at);

    ALTER TABLE storage_lots ADD COLUMN IF NOT EXISTS rack_id UUID REFERENCES warehouse_racks(id) ON DELETE RESTRICT;
    ALTER TABLE storage_items ADD COLUMN IF NOT EXISTS rack_id UUID REFERENCES warehouse_racks(id) ON DELETE RESTRICT;
    CREATE INDEX IF NOT EXISTS idx_storage_lots_rack ON storage_lots(rack_id);
    CREATE INDEX IF NOT EXISTS idx_storage_items_rack ON storage_items(rack_id);

    ALTER TABLE warehouse_zones ADD COLUMN IF NOT EXISTS rate_per_kg_day NUMERIC(10, 4) NOT NULL DEFAULT 0.50;

    CREATE TABLE IF NOT EXISTS warehouse_intakes (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        intake_ref VARCHAR(48) NOT NULL UNIQUE,
        booking_id UUID NOT NULL UNIQUE REFERENCES warehouse_bookings(id) ON DELETE RESTRICT,
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id UUID REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        rack_id UUID REFERENCES warehouse_racks(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        operator_user_id INTEGER,
        product_name VARCHAR(120) NOT NULL,
        product_category VARCHAR(80),
        vehicle_ref VARCHAR(80),
        bag_count INTEGER NOT NULL DEFAULT 0 CHECK (bag_count >= 0),
        gross_weight_kg NUMERIC(12, 2) NOT NULL CHECK (gross_weight_kg > 0),
        tare_weight_kg NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (tare_weight_kg >= 0),
        net_weight_kg NUMERIC(12, 2) NOT NULL CHECK (net_weight_kg > 0),
        excess_exception BOOLEAN NOT NULL DEFAULT FALSE,
        excess_reason TEXT,
        status VARCHAR(32) NOT NULL DEFAULT 'pending_inspection' CHECK (status IN ('pending_inspection', 'reinspection', 'inspected', 'rejected', 'completed', 'cancelled')),
        operator_notes TEXT,
        arrived_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_wh_intakes_wh_status ON warehouse_intakes(warehouse_id, status);

    ALTER TABLE storage_lots ADD COLUMN IF NOT EXISTS intake_id UUID REFERENCES warehouse_intakes(id) ON DELETE RESTRICT;
    ALTER TABLE storage_lots ADD COLUMN IF NOT EXISTS product_category VARCHAR(80);
    ALTER TABLE storage_lots ADD COLUMN IF NOT EXISTS initial_quantity_kg NUMERIC(12, 2);
    ALTER TABLE storage_lots ADD COLUMN IF NOT EXISTS remaining_quantity_kg NUMERIC(12, 2);
    ALTER TABLE storage_lots ADD COLUMN IF NOT EXISTS inspection_id UUID;
    ALTER TABLE storage_lots ADD COLUMN IF NOT EXISTS created_by_operator_id INTEGER;

    ALTER TABLE storage_inspections ALTER COLUMN lot_id DROP NOT NULL;
    ALTER TABLE storage_inspections ADD COLUMN IF NOT EXISTS intake_id UUID REFERENCES warehouse_intakes(id) ON DELETE RESTRICT;
    ALTER TABLE storage_inspections ADD COLUMN IF NOT EXISTS quality_condition VARCHAR(60);
    ALTER TABLE storage_inspections ADD COLUMN IF NOT EXISTS visible_damage TEXT;
    ALTER TABLE storage_inspections ADD COLUMN IF NOT EXISTS contamination_notes TEXT;
    ALTER TABLE storage_inspections ADD COLUMN IF NOT EXISTS outcome VARCHAR(32) DEFAULT 'accepted';

    ALTER TABLE storage_receipts ALTER COLUMN payment_id DROP NOT NULL;
    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS receipt_type VARCHAR(24) NOT NULL DEFAULT 'intake';
    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS intake_id UUID REFERENCES warehouse_intakes(id) ON DELETE RESTRICT;
    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS warehouse_id UUID REFERENCES warehouses(id) ON DELETE RESTRICT;
    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS zone_id UUID REFERENCES warehouse_zones(id) ON DELETE RESTRICT;
    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS rack_id UUID REFERENCES warehouse_racks(id) ON DELETE RESTRICT;
    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS net_weight_kg NUMERIC(12, 2);
    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS inspection_status VARCHAR(32);
    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS operator_ref VARCHAR(64);

    CREATE TABLE IF NOT EXISTS storage_withdrawals (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        withdrawal_ref VARCHAR(48) NOT NULL UNIQUE,
        lot_id UUID NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id UUID NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        rack_id UUID REFERENCES warehouse_racks(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        farmer_name VARCHAR(120),
        requested_kg NUMERIC(12, 2) NOT NULL CHECK (requested_kg > 0),
        released_kg NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (released_kg >= 0),
        preferred_date DATE NOT NULL,
        farmer_notes TEXT,
        status VARCHAR(32) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'ready_for_collection', 'released', 'cancelled')),
        rejection_reason TEXT,
        operator_user_id INTEGER,
        operator_name VARCHAR(120),
        qr_verified BOOLEAN NOT NULL DEFAULT FALSE,
        approved_at TIMESTAMPTZ,
        ready_at TIMESTAMPTZ,
        released_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS idx_storage_wd_farmer ON storage_withdrawals(farmer_user_id, status);
    CREATE INDEX IF NOT EXISTS idx_storage_wd_wh ON storage_withdrawals(warehouse_id, status);

    ALTER TABLE storage_receipts ADD COLUMN IF NOT EXISTS withdrawal_id UUID REFERENCES storage_withdrawals(id) ON DELETE RESTRICT;
    """


def _sqlite_test_schema_sql() -> str:
    """SQLite-compatible mirror of the 16-table schema for isolated QA tests only."""
    return """
    CREATE TABLE IF NOT EXISTS warehouses (
        id TEXT PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        location TEXT NOT NULL,
        district TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'Karnataka',
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'maintenance')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS warehouse_zones (
        id TEXT PRIMARY KEY,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_code TEXT NOT NULL,
        name TEXT NOT NULL,
        storage_type TEXT NOT NULL DEFAULT 'ambient' CHECK (storage_type IN ('ambient', 'cold', 'dry', 'controlled')),
        max_capacity_kg REAL NOT NULL CHECK (max_capacity_kg > 0),
        rate_per_kg_day REAL NOT NULL DEFAULT 0.50 CHECK (rate_per_kg_day >= 0),
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'full')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (warehouse_id, zone_code)
    );
    CREATE TABLE IF NOT EXISTS warehouse_racks (
        id TEXT PRIMARY KEY,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        rack_code TEXT NOT NULL,
        row_label TEXT NOT NULL DEFAULT 'A',
        col_index INTEGER NOT NULL DEFAULT 1 CHECK (col_index > 0),
        capacity_kg REAL NOT NULL CHECK (capacity_kg > 0),
        status TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'partial', 'full', 'maintenance')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (zone_id, rack_code)
    );
    CREATE TABLE IF NOT EXISTS warehouse_staff (
        id TEXT PRIMARY KEY,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        krishisense_user_id INTEGER NOT NULL,
        username TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'operator' CHECK (role IN ('operator', 'supervisor', 'inspector')),
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'suspended')),
        assigned_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (warehouse_id, krishisense_user_id)
    );
    CREATE TABLE IF NOT EXISTS warehouse_capacity (
        id TEXT PRIMARY KEY,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        total_capacity_kg REAL NOT NULL CHECK (total_capacity_kg >= 0),
        reserved_kg REAL NOT NULL DEFAULT 0 CHECK (reserved_kg >= 0),
        occupied_kg REAL NOT NULL DEFAULT 0 CHECK (occupied_kg >= 0),
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        CHECK (reserved_kg + occupied_kg <= total_capacity_kg),
        UNIQUE (warehouse_id, zone_id)
    );
    CREATE TABLE IF NOT EXISTS warehouse_bookings (
        id TEXT PRIMARY KEY,
        booking_ref TEXT NOT NULL UNIQUE,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        commodity TEXT NOT NULL,
        requested_kg REAL NOT NULL CHECK (requested_kg > 0),
        start_date TEXT NOT NULL,
        end_date TEXT,
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'cancelled', 'completed')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS warehouse_intakes (
        id TEXT PRIMARY KEY,
        intake_ref TEXT NOT NULL UNIQUE,
        booking_id TEXT NOT NULL UNIQUE REFERENCES warehouse_bookings(id) ON DELETE RESTRICT,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        rack_id TEXT REFERENCES warehouse_racks(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        operator_user_id INTEGER,
        product_name TEXT NOT NULL,
        product_category TEXT,
        vehicle_ref TEXT,
        bag_count INTEGER NOT NULL DEFAULT 0 CHECK (bag_count >= 0),
        gross_weight_kg REAL NOT NULL CHECK (gross_weight_kg > 0),
        tare_weight_kg REAL NOT NULL DEFAULT 0 CHECK (tare_weight_kg >= 0),
        net_weight_kg REAL NOT NULL CHECK (net_weight_kg > 0),
        excess_exception INTEGER NOT NULL DEFAULT 0,
        excess_reason TEXT,
        status TEXT NOT NULL DEFAULT 'pending_inspection' CHECK (status IN ('pending_inspection', 'reinspection', 'inspected', 'rejected', 'completed', 'cancelled')),
        operator_notes TEXT,
        arrived_at TEXT NOT NULL DEFAULT (datetime('now')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS storage_lots (
        id TEXT PRIMARY KEY,
        lot_code TEXT NOT NULL UNIQUE,
        lot_qr_token TEXT NOT NULL UNIQUE,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        rack_id TEXT REFERENCES warehouse_racks(id) ON DELETE RESTRICT,
        booking_id TEXT REFERENCES warehouse_bookings(id) ON DELETE RESTRICT,
        intake_id TEXT REFERENCES warehouse_intakes(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        commodity TEXT NOT NULL,
        product_category TEXT,
        variety TEXT,
        grade TEXT,
        initial_quantity_kg REAL,
        remaining_quantity_kg REAL,
        inspection_id TEXT,
        created_by_operator_id INTEGER,
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'partial_withdrawn', 'withdrawn', 'quarantined')),
        intake_at TEXT NOT NULL DEFAULT (datetime('now')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS storage_items (
        id TEXT PRIMARY KEY,
        lot_id TEXT NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        rack_id TEXT REFERENCES warehouse_racks(id) ON DELETE RESTRICT,
        item_name TEXT NOT NULL,
        quantity_kg REAL NOT NULL CHECK (quantity_kg >= 0),
        bag_count INTEGER NOT NULL DEFAULT 0 CHECK (bag_count >= 0),
        unit_weight_kg REAL,
        moisture_pct REAL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS storage_movements (
        id TEXT PRIMARY KEY,
        lot_id TEXT NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        from_zone_id TEXT REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        to_zone_id TEXT REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        movement_type TEXT NOT NULL CHECK (movement_type IN ('intake', 'transfer', 'withdrawal', 'adjustment')),
        quantity_kg REAL NOT NULL CHECK (quantity_kg > 0),
        operator_user_id INTEGER,
        notes TEXT,
        occurred_at TEXT NOT NULL DEFAULT (datetime('now')),
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS storage_inspections (
        id TEXT PRIMARY KEY,
        lot_id TEXT REFERENCES storage_lots(id) ON DELETE RESTRICT,
        intake_id TEXT REFERENCES warehouse_intakes(id) ON DELETE RESTRICT,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        inspector_user_id INTEGER,
        moisture_pct REAL,
        pest_status TEXT,
        quality_grade TEXT,
        quality_condition TEXT,
        visible_damage TEXT,
        contamination_notes TEXT,
        outcome TEXT DEFAULT 'accepted',
        passed INTEGER NOT NULL DEFAULT 1,
        remarks TEXT,
        inspected_at TEXT NOT NULL DEFAULT (datetime('now')),
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS warehouse_devices (
        id TEXT PRIMARY KEY,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        device_code TEXT NOT NULL UNIQUE,
        device_type TEXT NOT NULL DEFAULT 'env_node',
        status TEXT NOT NULL DEFAULT 'offline' CHECK (status IN ('online', 'offline', 'maintenance')),
        last_seen_at TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS warehouse_readings (
        id TEXT PRIMARY KEY,
        device_id TEXT NOT NULL REFERENCES warehouse_devices(id) ON DELETE RESTRICT,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        temperature_c REAL,
        humidity_pct REAL,
        moisture_pct REAL,
        co2_ppm REAL,
        recorded_at TEXT NOT NULL DEFAULT (datetime('now')),
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS storage_charges (
        id TEXT PRIMARY KEY,
        lot_id TEXT NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        billing_start TEXT NOT NULL,
        billing_end TEXT,
        rate_per_kg_day REAL NOT NULL CHECK (rate_per_kg_day >= 0),
        total_amount REAL NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
        currency TEXT NOT NULL DEFAULT 'INR',
        status TEXT NOT NULL DEFAULT 'accruing' CHECK (status IN ('accruing', 'invoiced', 'paid', 'waived')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS storage_payments (
        id TEXT PRIMARY KEY,
        charge_id TEXT NOT NULL REFERENCES storage_charges(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        amount REAL NOT NULL CHECK (amount > 0),
        payment_method TEXT NOT NULL,
        reference_no TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'completed', 'failed', 'refunded')),
        paid_at TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS storage_receipts (
        id TEXT PRIMARY KEY,
        receipt_no TEXT NOT NULL UNIQUE,
        receipt_type TEXT NOT NULL DEFAULT 'intake',
        payment_id TEXT REFERENCES storage_payments(id) ON DELETE RESTRICT,
        lot_id TEXT NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        intake_id TEXT REFERENCES warehouse_intakes(id) ON DELETE RESTRICT,
        withdrawal_id TEXT REFERENCES storage_withdrawals(id) ON DELETE RESTRICT,
        warehouse_id TEXT REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        rack_id TEXT REFERENCES warehouse_racks(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        net_weight_kg REAL,
        inspection_status TEXT,
        operator_ref TEXT,
        amount REAL NOT NULL DEFAULT 0 CHECK (amount >= 0),
        issued_at TEXT NOT NULL DEFAULT (datetime('now')),
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS storage_withdrawals (
        id TEXT PRIMARY KEY,
        withdrawal_ref TEXT NOT NULL UNIQUE,
        lot_id TEXT NOT NULL REFERENCES storage_lots(id) ON DELETE RESTRICT,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        rack_id TEXT REFERENCES warehouse_racks(id) ON DELETE RESTRICT,
        farmer_user_id INTEGER NOT NULL,
        farmer_name TEXT,
        requested_kg REAL NOT NULL CHECK (requested_kg > 0),
        released_kg REAL NOT NULL DEFAULT 0 CHECK (released_kg >= 0),
        preferred_date TEXT NOT NULL,
        farmer_notes TEXT,
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'ready_for_collection', 'released', 'cancelled')),
        rejection_reason TEXT,
        operator_user_id INTEGER,
        operator_name TEXT,
        qr_verified INTEGER NOT NULL DEFAULT 0,
        approved_at TEXT,
        ready_at TEXT,
        released_at TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS warehouse_incidents (
        id TEXT PRIMARY KEY,
        warehouse_id TEXT NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        zone_id TEXT REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
        lot_id TEXT REFERENCES storage_lots(id) ON DELETE RESTRICT,
        reported_by_user_id INTEGER,
        severity TEXT NOT NULL DEFAULT 'medium' CHECK (severity IN ('low', 'medium', 'high', 'critical')),
        category TEXT NOT NULL,
        description TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'investigating', 'resolved')),
        reported_at TEXT NOT NULL DEFAULT (datetime('now')),
        resolved_at TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS warehouse_access_logs (
        id TEXT PRIMARY KEY,
        warehouse_id TEXT REFERENCES warehouses(id) ON DELETE RESTRICT,
        actor_user_id INTEGER,
        actor_role TEXT NOT NULL,
        action TEXT NOT NULL,
        resource_type TEXT,
        resource_id TEXT,
        outcome TEXT NOT NULL DEFAULT 'allowed' CHECK (outcome IN ('allowed', 'denied', 'error')),
        ip_address TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """


def init_agristore_db():
    """
    Safely initialize the 16 AgriStore tables ONLY in the dedicated AgriStore database.
    Stops and reports missing configuration if AGRISTORE_DATABASE_URL is not set.
    """
    status = verify_agristore_connection()
    if not status.get("configured"):
        print(f"[agristore_db] {status.get('message')}")
        return status

    conn = get_agristore_connection()
    try:
        if isinstance(conn, sqlite3.Connection):
            conn.executescript(_sqlite_test_schema_sql())
            for tbl in ("storage_lots", "storage_items"):
                cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                if "rack_id" not in cols:
                    conn.execute(f"ALTER TABLE {tbl} ADD COLUMN rack_id TEXT REFERENCES warehouse_racks(id) ON DELETE RESTRICT")
            conn.commit()
        else:
            with conn.cursor() as cur:
                cur.execute(_postgres_schema_sql())
            conn.commit()
        return {
            "configured": True,
            "initialized": True,
            "isolated": True,
            "tables": list(AGRISTORE_TABLES),
            "backend": status.get("backend"),
        }
    finally:
        release_agristore_connection(conn)


def new_uuid() -> str:
    return str(uuid.uuid4())
