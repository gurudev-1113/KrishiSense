"""
KrishiSense - AgriStore Agricultural Warehouse Management Blueprint (Day 1 & Day 2)
====================================================================================
Independent modular Blueprint integrated with KrishiSense's existing `db.py`
connection pool and session-based authentication / RBAC.
"""

import io
import json
import math
import secrets
from datetime import datetime
import qrcode
from flask import Blueprint, jsonify, redirect, render_template, request, send_file, session, url_for

from db import get_connection, is_postgres_enabled

warehouse_bp = Blueprint("warehouse_bp", __name__)

USER_DB_PATH = "users.db"
VALID_STORAGE_TYPES = ("ambient", "cold_storage", "hermetic")
VALID_STAFF_ROLES = ("operator", "inspector", "manager", "warehouse_admin")
VALID_BOOKING_UNITS = ("kg", "quintal", "ton", "bags")
VALID_BOOKING_STATUSES = ("pending", "approved", "rejected", "cancelled", "completed")
VALID_WITHDRAWAL_STATUSES = ("pending", "approved", "rejected", "completed")
VALID_PAYMENT_MODES = ("upi", "cash", "bank_transfer", "card", "cheque")
VALID_PAYMENT_STATUSES = ("pending", "successful", "failed", "refunded")

AGRISTORE_TABLES = (
    "warehouses",
    "warehouse_zones",
    "warehouse_staff",
    "warehouse_capacity",
    "warehouse_bookings",
    "storage_lots",
    "storage_items",
    "storage_movements",
    "storage_inspections",
    "warehouse_devices",
    "warehouse_readings",
    "storage_charges",
    "storage_payments",
    "storage_receipts",
    "warehouse_incidents",
    "warehouse_access_logs",
)


def _ok(data=None, status=200):
    return jsonify({"success": True, "data": data or {}, "error": None}), status


def _err(message, status=400):
    return jsonify({"success": False, "data": None, "error": message}), status


def init_warehouse_db():
    """Safely create all 16 normalized AgriStore tables without touching existing tables."""
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    cursor = conn.cursor()
    try:
        statements = [
            """
            CREATE TABLE IF NOT EXISTS warehouses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER NOT NULL,
                code TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                district TEXT NOT NULL DEFAULT 'Dakshina Kannada',
                address TEXT,
                storage_type TEXT NOT NULL DEFAULT 'ambient',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (owner_user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS warehouse_zones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                warehouse_id INTEGER NOT NULL,
                zone_code TEXT NOT NULL,
                name TEXT NOT NULL,
                zone_type TEXT NOT NULL DEFAULT 'ambient',
                target_temp_c REAL,
                target_humidity_pct REAL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS warehouse_staff (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                warehouse_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                staff_role TEXT NOT NULL DEFAULT 'operator',
                status TEXT NOT NULL DEFAULT 'active',
                assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS warehouse_capacity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                warehouse_id INTEGER NOT NULL,
                zone_id INTEGER,
                total_capacity_kg REAL NOT NULL DEFAULT 0,
                used_capacity_kg REAL NOT NULL DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
                FOREIGN KEY (zone_id) REFERENCES warehouse_zones(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS warehouse_bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                booking_code TEXT UNIQUE NOT NULL,
                warehouse_id INTEGER NOT NULL,
                zone_id INTEGER,
                farmer_user_id INTEGER NOT NULL,
                commodity TEXT NOT NULL,
                requested_kg REAL NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
                FOREIGN KEY (zone_id) REFERENCES warehouse_zones(id),
                FOREIGN KEY (farmer_user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS storage_lots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lot_code TEXT UNIQUE NOT NULL,
                lot_qr_token TEXT UNIQUE NOT NULL,
                warehouse_id INTEGER NOT NULL,
                zone_id INTEGER,
                farmer_user_id INTEGER NOT NULL,
                booking_id INTEGER,
                status TEXT NOT NULL DEFAULT 'stored',
                intake_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                released_at TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
                FOREIGN KEY (zone_id) REFERENCES warehouse_zones(id),
                FOREIGN KEY (farmer_user_id) REFERENCES users(id),
                FOREIGN KEY (booking_id) REFERENCES warehouse_bookings(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS storage_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lot_id INTEGER NOT NULL,
                commodity TEXT NOT NULL,
                variety TEXT,
                quantity_kg REAL NOT NULL DEFAULT 0,
                unit_bags INTEGER NOT NULL DEFAULT 0,
                quality_grade TEXT NOT NULL DEFAULT 'Standard',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (lot_id) REFERENCES storage_lots(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS storage_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lot_id INTEGER NOT NULL,
                actor_user_id INTEGER NOT NULL,
                movement_type TEXT NOT NULL,
                quantity_kg REAL NOT NULL,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (lot_id) REFERENCES storage_lots(id),
                FOREIGN KEY (actor_user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS storage_inspections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lot_id INTEGER NOT NULL,
                inspector_user_id INTEGER NOT NULL,
                moisture_pct REAL,
                measured_weight_kg REAL,
                grade_assigned TEXT,
                remarks TEXT,
                inspected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (lot_id) REFERENCES storage_lots(id),
                FOREIGN KEY (inspector_user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS warehouse_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                warehouse_id INTEGER NOT NULL,
                zone_id INTEGER,
                device_uid TEXT UNIQUE NOT NULL,
                device_type TEXT NOT NULL DEFAULT 'env_sensor',
                status TEXT NOT NULL DEFAULT 'active',
                last_seen TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
                FOREIGN KEY (zone_id) REFERENCES warehouse_zones(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS warehouse_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                temp_c REAL,
                humidity_pct REAL,
                co2_ppm REAL,
                recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES warehouse_devices(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS storage_charges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lot_id INTEGER NOT NULL,
                farmer_user_id INTEGER NOT NULL,
                rate_per_kg_day REAL NOT NULL DEFAULT 0,
                days_billed INTEGER NOT NULL DEFAULT 0,
                amount_inr REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'unpaid',
                generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (lot_id) REFERENCES storage_lots(id),
                FOREIGN KEY (farmer_user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS storage_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                charge_id INTEGER NOT NULL,
                farmer_user_id INTEGER NOT NULL,
                amount_inr REAL NOT NULL,
                payment_ref TEXT UNIQUE NOT NULL,
                payment_mode TEXT NOT NULL DEFAULT 'upi',
                status TEXT NOT NULL DEFAULT 'completed',
                paid_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (charge_id) REFERENCES storage_charges(id),
                FOREIGN KEY (farmer_user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS storage_receipts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                receipt_no TEXT UNIQUE NOT NULL,
                lot_id INTEGER NOT NULL,
                farmer_user_id INTEGER NOT NULL,
                receipt_type TEXT NOT NULL DEFAULT 'intake',
                issued_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (lot_id) REFERENCES storage_lots(id),
                FOREIGN KEY (farmer_user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS warehouse_incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                warehouse_id INTEGER NOT NULL,
                lot_id INTEGER,
                reported_by_user_id INTEGER NOT NULL,
                severity TEXT NOT NULL DEFAULT 'medium',
                title TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
                FOREIGN KEY (lot_id) REFERENCES storage_lots(id),
                FOREIGN KEY (reported_by_user_id) REFERENCES users(id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS warehouse_access_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                warehouse_id INTEGER,
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_wh_owner ON warehouses(owner_user_id)",
            "CREATE INDEX IF NOT EXISTS idx_wh_staff_user ON warehouse_staff(user_id)",
            "CREATE INDEX IF NOT EXISTS idx_wh_zones_wh ON warehouse_zones(warehouse_id)",
            "CREATE INDEX IF NOT EXISTS idx_wh_cap_wh_zone ON warehouse_capacity(warehouse_id, zone_id)",
            "CREATE INDEX IF NOT EXISTS idx_bookings_wh_status ON warehouse_bookings(warehouse_id, status)",
            "CREATE INDEX IF NOT EXISTS idx_bookings_farmer ON warehouse_bookings(farmer_user_id)",
            "CREATE INDEX IF NOT EXISTS idx_lots_farmer ON storage_lots(farmer_user_id)",
            "CREATE INDEX IF NOT EXISTS idx_lots_booking ON storage_lots(booking_id)",
            "CREATE INDEX IF NOT EXISTS idx_lots_qr ON storage_lots(lot_qr_token)",
            "CREATE INDEX IF NOT EXISTS idx_insp_lot ON storage_inspections(lot_id)",
            "CREATE INDEX IF NOT EXISTS idx_mov_lot ON storage_movements(lot_id)",
            "CREATE INDEX IF NOT EXISTS idx_charges_farmer ON storage_charges(farmer_user_id)",
            "CREATE INDEX IF NOT EXISTS idx_access_user ON warehouse_access_logs(user_id)",
            """
            CREATE TABLE IF NOT EXISTS storage_withdrawals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                withdrawal_code TEXT UNIQUE NOT NULL,
                lot_id INTEGER NOT NULL,
                warehouse_id INTEGER NOT NULL,
                farmer_user_id INTEGER NOT NULL,
                requested_kg REAL NOT NULL,
                released_kg REAL NOT NULL DEFAULT 0,
                withdrawal_type TEXT NOT NULL DEFAULT 'partial',
                status TEXT NOT NULL DEFAULT 'pending',
                notes TEXT,
                rejection_reason TEXT,
                reviewed_by INTEGER,
                reviewed_at TIMESTAMP,
                released_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (lot_id) REFERENCES storage_lots(id),
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
                FOREIGN KEY (farmer_user_id) REFERENCES users(id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_wd_lot ON storage_withdrawals(lot_id)",
            "CREATE INDEX IF NOT EXISTS idx_wd_farmer ON storage_withdrawals(farmer_user_id)",
            "CREATE INDEX IF NOT EXISTS idx_wd_wh_status ON storage_withdrawals(warehouse_id, status)",
        ]
        for stmt in statements:
            cursor.execute(stmt)
        conn.commit()

        # Safe, repeatable Day 2 & Day 3 column migrations (SQLite & PostgreSQL compatible)
        _ensure_column(conn, "warehouses", "rate_per_kg_day", "REAL NOT NULL DEFAULT 0.05")
        _ensure_column(conn, "warehouses", "tax_rate_pct", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "warehouse_zones", "updated_at", "TIMESTAMP")
        _ensure_column(conn, "warehouse_staff", "assigned_by", "INTEGER")
        _ensure_column(conn, "warehouse_staff", "updated_by", "INTEGER")
        _ensure_column(conn, "warehouse_staff", "updated_at", "TIMESTAMP")
        _ensure_column(conn, "warehouse_capacity", "reserved_capacity_kg", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "warehouse_bookings", "unit", "TEXT NOT NULL DEFAULT 'kg'")
        _ensure_column(conn, "warehouse_bookings", "storage_type", "TEXT DEFAULT 'ambient'")
        _ensure_column(conn, "warehouse_bookings", "reviewed_by", "INTEGER")
        _ensure_column(conn, "warehouse_bookings", "reviewed_at", "TIMESTAMP")
        _ensure_column(conn, "warehouse_bookings", "rejection_reason", "TEXT")
        _ensure_column(conn, "warehouse_bookings", "updated_at", "TIMESTAMP")
        _ensure_column(conn, "storage_lots", "storage_location", "TEXT")
        _ensure_column(conn, "storage_lots", "intake_photo_path", "TEXT")
        _ensure_column(conn, "storage_lots", "created_by", "INTEGER")
        _ensure_column(conn, "storage_lots", "agreed_rate_per_kg_day", "REAL NOT NULL DEFAULT 0.05")
        _ensure_column(conn, "storage_lots", "original_quantity_kg", "REAL")
        _ensure_column(conn, "storage_lots", "remaining_quantity_kg", "REAL")
        _ensure_column(conn, "storage_items", "unit", "TEXT NOT NULL DEFAULT 'kg'")
        _ensure_column(conn, "storage_items", "gross_weight_kg", "REAL")
        _ensure_column(conn, "storage_items", "tare_weight_kg", "REAL")
        _ensure_column(conn, "storage_items", "net_weight_kg", "REAL")
        _ensure_column(conn, "storage_items", "original_quantity_kg", "REAL")
        _ensure_column(conn, "storage_inspections", "condition", "TEXT DEFAULT 'good'")
        _ensure_column(conn, "storage_charges", "withdrawal_id", "INTEGER")
        _ensure_column(conn, "storage_charges", "charge_type", "TEXT NOT NULL DEFAULT 'finalized'")
        _ensure_column(conn, "storage_charges", "billable_quantity_kg", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "storage_charges", "tax_rate_pct", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "storage_charges", "tax_amount_inr", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "storage_charges", "total_amount_inr", "REAL NOT NULL DEFAULT 0")
        _ensure_column(conn, "storage_charges", "period_start", "TIMESTAMP")
        _ensure_column(conn, "storage_charges", "period_end", "TIMESTAMP")
        _ensure_column(conn, "storage_payments", "lot_id", "INTEGER")
        _ensure_column(conn, "storage_payments", "recorded_by", "INTEGER")
        _ensure_column(conn, "storage_payments", "notes", "TEXT")
        _ensure_column(conn, "storage_receipts", "withdrawal_id", "INTEGER")
        _ensure_column(conn, "storage_receipts", "payment_id", "INTEGER")
        _ensure_column(conn, "storage_receipts", "charge_id", "INTEGER")
        _ensure_column(conn, "storage_receipts", "receipt_payload", "TEXT")
        _ensure_column(conn, "storage_receipts", "issued_by", "INTEGER")
        conn.commit()
    finally:
        conn.close()


def _ensure_column(conn, table, column, col_def):
    """Safely add a column if it does not exist, compatible with SQLite3 and PostgreSQL."""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    existing = set()
    for r in rows:
        if isinstance(r, dict) or hasattr(r, "keys"):
            try:
                existing.add((r["name"] if "name" in r.keys() else r[1]).lower())
            except Exception:
                existing.add(str(r[1]).lower())
        else:
            existing.add(str(r[1]).lower())
    if column.lower() not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


# ------------------------------------------------------------------
# Authorization & Audit Helpers
# ------------------------------------------------------------------

def _resolve_user_id(raw_uid):
    if raw_uid is None:
        return None
    s = str(raw_uid).strip()
    if s.isdigit():
        return int(s)
    # Handle built-in string session IDs such as 'admin' with real users.id for FK integrity
    uname = (session.get("username") or s).strip() or "admin"
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        row = conn.execute("SELECT id FROM users WHERE username = ? LIMIT 1", (uname,)).fetchone()
        if row:
            return int(row["id"])
        if session.get("is_admin"):
            try:
                conn.execute(
                    "INSERT INTO users (username, password) VALUES (?, ?)",
                    (uname, f"LOCKED_{secrets.token_hex(32)}"),
                )
                conn.commit()
            except Exception:
                conn.rollback()
            row = conn.execute("SELECT id FROM users WHERE username = ? LIMIT 1", (uname,)).fetchone()
            if row:
                return int(row["id"])
    except Exception:
        pass
    finally:
        conn.close()
    return None


def _require_farmer():
    uid = _resolve_user_id(session.get("user_id"))
    if uid is None:
        return None, _err("Authentication required", 401)
    return uid, None


def _is_warehouse_operator(user_id, warehouse_id=None):
    if session.get("is_admin"):
        return True
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        if warehouse_id is not None:
            row = conn.execute(
                "SELECT id FROM warehouse_staff WHERE user_id = ? AND warehouse_id = ? AND status = 'active' LIMIT 1",
                (int(user_id), int(warehouse_id)),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id FROM warehouse_staff WHERE user_id = ? AND status = 'active' LIMIT 1",
                (int(user_id),),
            ).fetchone()
        return row is not None
    finally:
        conn.close()


def _require_operator(warehouse_id=None):
    uid, err = _require_farmer()
    if err:
        return None, err
    if not _is_warehouse_operator(uid, warehouse_id=warehouse_id):
        return None, _err("Warehouse operator authorization required", 403)
    return uid, None


def _require_admin():
    uid, err = _require_farmer()
    if err:
        return None, err
    if not session.get("is_admin"):
        return None, _err("Admin authorization required", 403)
    return uid, None


def _is_warehouse_admin(user_id, warehouse_id):
    if session.get("is_admin"):
        return True
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh = conn.execute(
            "SELECT owner_user_id FROM warehouses WHERE id = ?",
            (int(warehouse_id),),
        ).fetchone()
        if wh and int(wh["owner_user_id"]) == int(user_id):
            return True
        staff = conn.execute(
            """
            SELECT id FROM warehouse_staff
            WHERE warehouse_id = ? AND user_id = ? AND status = 'active'
              AND staff_role IN ('manager', 'warehouse_admin', 'admin')
            LIMIT 1
            """,
            (int(warehouse_id), int(user_id)),
        ).fetchone()
        return staff is not None
    finally:
        conn.close()


def _require_warehouse_admin(warehouse_id):
    uid, err = _require_farmer()
    if err:
        return None, err
    if not _is_warehouse_admin(uid, warehouse_id):
        return None, _err("Warehouse admin authorization required", 403)
    return uid, None


def _iso_utc(val):
    if not val:
        return None
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%dT%H:%M:%SZ")
    s = str(val).strip()
    if "T" not in s and " " in s:
        s = s.replace(" ", "T")
    if "." in s:
        s = s.split(".")[0]
    if not s.endswith("Z") and "+" not in s:
        s += "Z"
    return s


def _compute_billable_days(start_ts, end_ts=None):
    """Consistent minimum 1-day billing duration from start_ts to end_ts (or UTC now)."""
    iso_start = _iso_utc(start_ts)
    if not iso_start:
        return 1
    try:
        dt_start = datetime.strptime(iso_start, "%Y-%m-%dT%H:%M:%SZ")
        if end_ts:
            iso_end = _iso_utc(end_ts)
            dt_end = datetime.strptime(iso_end, "%Y-%m-%dT%H:%M:%SZ")
        else:
            dt_end = datetime.utcnow()
        elapsed_sec = max(0.0, (dt_end - dt_start).total_seconds())
        return max(1, int(math.ceil(elapsed_sec / 86400.0)) if elapsed_sec > 0 else 1)
    except Exception:
        return 1


def _compute_live_storage_price(intake_at, quantity_kg, rate_per_kg_day=0.05):
    qty = float(quantity_kg or 0.0)
    rate = float(rate_per_kg_day or 0.05)
    if qty <= 0 or not intake_at:
        return 0.0
    days = _compute_billable_days(intake_at)
    return round(qty * rate * days, 2)


def _get_lot_billing_summary(conn, lot_id):
    """
    Compute complete, double-billing-free billing summary for a storage lot:
    - Finalized charges (`storage_charges`) apply strictly to released quantities.
    - Accrued charges apply strictly to current `remaining_quantity_kg`.
    """
    lot = conn.execute(
        """
        SELECT l.*, w.name AS warehouse_name, w.address AS warehouse_address,
               COALESCE(w.rate_per_kg_day, 0.05) AS wh_rate_per_kg_day,
               COALESCE(w.tax_rate_pct, 0) AS tax_rate_pct,
               i.commodity, i.variety, i.quantity_kg AS item_qty_kg, i.unit, i.quality_grade,
               i.original_quantity_kg AS item_orig_kg
        FROM storage_lots l
        JOIN warehouses w ON w.id = l.warehouse_id
        LEFT JOIN storage_items i ON i.lot_id = l.id
        WHERE l.id = ?
        """,
        (int(lot_id),),
    ).fetchone()
    if not lot:
        return None

    lot_d = dict(lot)
    orig_qty = float(
        lot_d.get("original_quantity_kg")
        if lot_d.get("original_quantity_kg") is not None
        else (lot_d.get("item_orig_kg") if lot_d.get("item_orig_kg") is not None else (lot_d.get("item_qty_kg") or 0.0))
    )
    rem_qty = float(
        lot_d.get("remaining_quantity_kg")
        if lot_d.get("remaining_quantity_kg") is not None
        else (0.0 if lot_d.get("status") == "released" else (lot_d.get("item_qty_kg") or 0.0))
    )
    released_qty = round(max(0.0, orig_qty - rem_qty), 3)
    agreed_rate = float(lot_d.get("agreed_rate_per_kg_day") or lot_d.get("wh_rate_per_kg_day") or 0.05)
    tax_rate = float(lot_d.get("tax_rate_pct") or 0.0)

    charges_rows = conn.execute(
        "SELECT * FROM storage_charges WHERE lot_id = ? ORDER BY id ASC",
        (int(lot_id),),
    ).fetchall()
    finalized_charges = [dict(r) for r in charges_rows]
    finalized_total = round(
        sum(
            float(
                c.get("total_amount_inr")
                if c.get("total_amount_inr")
                else (c.get("amount_inr") or 0.0)
            )
            for c in finalized_charges
        ),
        2,
    )

    end_ref = lot_d.get("released_at") if lot_d.get("status") == "released" else None
    elapsed_days = _compute_billable_days(lot_d.get("intake_at"), end_ref)

    accrued_base = round(rem_qty * agreed_rate * elapsed_days, 2) if rem_qty > 0 else 0.0
    accrued_tax = round(accrued_base * (tax_rate / 100.0), 2) if tax_rate > 0 else 0.0
    accrued_total = round(accrued_base + accrued_tax, 2)
    total_charges = round(finalized_total + accrued_total, 2)

    pay_rows = conn.execute(
        "SELECT * FROM storage_payments WHERE lot_id = ? ORDER BY id DESC",
        (int(lot_id),),
    ).fetchall()
    payments = [dict(r) for r in pay_rows]
    paid_total = round(
        sum(float(p.get("amount_inr") or 0.0) for p in payments if p.get("status") == "successful"),
        2,
    )
    outstanding = round(max(0.0, total_charges - paid_total), 2)

    if total_charges <= 0:
        pay_status = "settled"
    elif outstanding <= 0.009:
        pay_status = "paid"
    elif paid_total > 0:
        pay_status = "partial"
    else:
        pay_status = "pending"

    return {
        "lot_id": int(lot_id),
        "lot_code": lot_d["lot_code"],
        "warehouse_id": int(lot_d["warehouse_id"]),
        "warehouse_name": lot_d["warehouse_name"],
        "warehouse_address": lot_d.get("warehouse_address") or "",
        "farmer_user_id": int(lot_d["farmer_user_id"]),
        "commodity": lot_d.get("commodity") or "",
        "unit": lot_d.get("unit") or "kg",
        "lot_status": lot_d.get("status"),
        "original_quantity_kg": orig_qty,
        "remaining_quantity_kg": rem_qty,
        "released_quantity_kg": released_qty,
        "agreed_rate_per_kg_day": agreed_rate,
        "tax_rate_pct": tax_rate,
        "intake_at_iso": _iso_utc(lot_d.get("intake_at")),
        "released_at_iso": _iso_utc(lot_d.get("released_at")),
        "timer_stopped": lot_d.get("status") == "released",
        "elapsed_days": elapsed_days,
        "finalized_charges": finalized_charges,
        "finalized_total_inr": finalized_total,
        "accrued_remaining_inr": accrued_total,
        "total_charges_inr": total_charges,
        "paid_total_inr": paid_total,
        "outstanding_inr": outstanding,
        "payment_status": pay_status,
        "payments": payments,
    }


def _issue_receipt(conn, lot_id, receipt_type, issued_by, withdrawal_id=None, payment_id=None, charge_id=None, extra=None):
    """Create an immutable receipt record with full snapshot payload in storage_receipts."""
    summary = _get_lot_billing_summary(conn, lot_id)
    if not summary:
        return None
    prefix_map = {
        "intake": "RCP-IN",
        "partial_withdrawal": "RCP-PWD",
        "final_withdrawal": "RCP-FWD",
        "billing": "RCP-BIL",
        "payment": "RCP-PAY",
    }
    prefix = prefix_map.get(receipt_type, "RCP")
    receipt_no = f"{prefix}-{lot_id}-{secrets.token_hex(4).upper()}"

    rep_row = conn.execute("SELECT username FROM users WHERE id = ? LIMIT 1", (int(issued_by),)).fetchone()
    rep_name = rep_row["username"] if rep_row else f"Staff #{issued_by}"

    payload = {
        "receipt_no": receipt_no,
        "receipt_type": receipt_type,
        "issued_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "warehouse_name": summary["warehouse_name"],
        "warehouse_address": summary["warehouse_address"] or "Registered AgriStore Facility",
        "farmer_ref": f"Farmer ID #{summary['farmer_user_id']}",
        "lot_id": summary["lot_id"],
        "lot_code": summary["lot_code"],
        "commodity": summary["commodity"],
        "original_quantity_kg": summary["original_quantity_kg"],
        "released_quantity_kg": summary["released_quantity_kg"],
        "remaining_quantity_kg": summary["remaining_quantity_kg"],
        "rate_per_kg_day": summary["agreed_rate_per_kg_day"],
        "billable_days": summary["elapsed_days"],
        "total_charges_inr": summary["total_charges_inr"],
        "paid_total_inr": summary["paid_total_inr"],
        "outstanding_inr": summary["outstanding_inr"],
        "payment_status": summary["payment_status"],
        "authorized_representative": rep_name,
    }
    if extra:
        payload.update(extra)

    conn.execute(
        """
        INSERT INTO storage_receipts
        (receipt_no, lot_id, farmer_user_id, receipt_type, withdrawal_id, payment_id, charge_id, receipt_payload, issued_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            receipt_no,
            int(lot_id),
            summary["farmer_user_id"],
            receipt_type,
            withdrawal_id,
            payment_id,
            charge_id,
            json.dumps(payload),
            int(issued_by),
        ),
    )
    row = conn.execute("SELECT * FROM storage_receipts WHERE receipt_no = ?", (receipt_no,)).fetchone()
    return dict(row)


def _pdf_escape(text):
    return str(text or "").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_receipt_pdf_bytes(receipt_dict):
    """Build a valid, zero-dependency PDF-1.4 digital receipt from immutable receipt payload."""
    try:
        payload = json.loads(receipt_dict.get("receipt_payload") or "{}")
    except Exception:
        payload = {}

    lines = [
        ("KrishiSense AgriStore - Official Digital Receipt", True),
        ("------------------------------------------------------------", False),
        (f"Receipt No       : {payload.get('receipt_no') or receipt_dict.get('receipt_no')}", False),
        (f"Receipt Type     : {str(payload.get('receipt_type') or receipt_dict.get('receipt_type')).upper()}", False),
        (f"Issued At (UTC)  : {payload.get('issued_at') or receipt_dict.get('issued_at')}", False),
        (f"Warehouse        : {payload.get('warehouse_name', '--')}", False),
        (f"Address          : {payload.get('warehouse_address', '--')}", False),
        (f"Farmer Reference : {payload.get('farmer_ref', '--')}", False),
        (f"Storage Lot      : {payload.get('lot_code', '--')} (ID #{payload.get('lot_id', '--')})", False),
        (f"Commodity        : {payload.get('commodity', '--')}", False),
        (f"Original Qty     : {payload.get('original_quantity_kg', 0)} kg", False),
        (f"Released Qty     : {payload.get('released_quantity_kg', 0)} kg", False),
        (f"Remaining Qty    : {payload.get('remaining_quantity_kg', 0)} kg", False),
        (f"Storage Rate     : INR {payload.get('rate_per_kg_day', 0.05)} / kg / day", False),
        (f"Billable Days    : {payload.get('billable_days', 1)} day(s)", False),
        (f"Total Charges    : INR {payload.get('total_charges_inr', 0)}", False),
        (f"Amount Paid      : INR {payload.get('paid_total_inr', 0)}", False),
        (f"Outstanding Bal  : INR {payload.get('outstanding_inr', 0)}", False),
        (f"Payment Status   : {str(payload.get('payment_status', 'pending')).upper()}", False),
        (f"Authorized Rep   : {payload.get('authorized_representative', 'Warehouse Officer')}", False),
        ("------------------------------------------------------------", False),
        ("Immutable AgriStore digital record. Verify via KrishiSense.", False),
    ]

    stream_cmds = ["BT", "/F1 11 Tf", "50 760 Td", "18 TL"]
    for idx, (text, is_bold) in enumerate(lines):
        if idx == 0 and is_bold:
            stream_cmds.append("/F1 14 Tf")
            stream_cmds.append(f"({_pdf_escape(text)}) Tj T*")
            stream_cmds.append("/F1 11 Tf")
        else:
            stream_cmds.append(f"({_pdf_escape(text)}) Tj T*")
    stream_cmds.append("ET")
    stream_bytes = "\n".join(stream_cmds).encode("latin-1", errors="replace")

    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii") + stream_bytes + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for o in objs:
        offsets.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return io.BytesIO(bytes(out))


def _begin_tx(conn):
    """Begin an explicit transaction safely for SQLite3 and PostgreSQL."""
    if not is_postgres_enabled():
        conn.execute("BEGIN IMMEDIATE")


def _compute_capacity_dict(cap_row):
    if not cap_row:
        return {
            "total_capacity_kg": 0.0,
            "used_capacity_kg": 0.0,
            "reserved_capacity_kg": 0.0,
            "available_capacity_kg": 0.0,
        }
    total = float(cap_row["total_capacity_kg"] or 0.0)
    used = float(cap_row["used_capacity_kg"] or 0.0)
    reserved = float(cap_row["reserved_capacity_kg"] or 0.0) if "reserved_capacity_kg" in cap_row.keys() else 0.0
    avail = max(0.0, total - used - reserved)
    return {
        "total_capacity_kg": total,
        "used_capacity_kg": used,
        "reserved_capacity_kg": reserved,
        "available_capacity_kg": avail,
    }


def _get_capacity_row(conn, warehouse_id, zone_id=None):
    if zone_id is not None:
        return conn.execute(
            "SELECT * FROM warehouse_capacity WHERE warehouse_id = ? AND zone_id = ? LIMIT 1",
            (int(warehouse_id), int(zone_id)),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM warehouse_capacity WHERE warehouse_id = ? AND zone_id IS NULL LIMIT 1",
        (int(warehouse_id),),
    ).fetchone()


def _generate_lot_qr_png_bytes(verification_url):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=4,
    )
    qr.add_data(verification_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def _log_access(user_id, action, warehouse_id=None, details=None):
    try:
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            conn.execute(
                "INSERT INTO warehouse_access_logs (warehouse_id, user_id, action, details) VALUES (?, ?, ?, ?)",
                (warehouse_id, int(user_id), action, details),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------

@warehouse_bp.route("/agristore", methods=["GET"])
def agristore_landing():
    """Authenticated farmer-facing AgriStore landing page."""
    if "user_id" not in session:
        return redirect(url_for("login"))

    init_warehouse_db()
    user_id = _resolve_user_id(session.get("user_id"))
    if user_id is None:
        return redirect(url_for("login"))
    username = session.get("username", "Farmer")

    qr_info = None
    try:
        from blueprints.qr_module import ensure_user_qr_code
        qr_info = ensure_user_qr_code(user_id)
    except Exception:
        qr_info = None

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh_rows = conn.execute(
            """
            SELECT w.*, COALESCE(c.total_capacity_kg, 0) AS total_capacity_kg,
                   COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg
            FROM warehouses w
            LEFT JOIN warehouse_capacity c ON c.warehouse_id = w.id AND c.zone_id IS NULL
            WHERE w.owner_user_id = ?
            ORDER BY w.id DESC
            """,
            (user_id,),
        ).fetchall()
        warehouses = [dict(r) for r in wh_rows]

        lot_rows = conn.execute(
            """
            SELECT l.id, l.lot_code, l.lot_qr_token, l.warehouse_id, l.status, l.intake_at, l.released_at,
                   l.original_quantity_kg, l.remaining_quantity_kg, l.agreed_rate_per_kg_day,
                   w.name AS warehouse_name, COALESCE(w.rate_per_kg_day, 0.05) AS rate_per_kg_day,
                   i.commodity, i.variety, i.quantity_kg, i.unit, i.quality_grade
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            LEFT JOIN storage_items i ON i.lot_id = l.id
            WHERE l.farmer_user_id = ?
            ORDER BY l.id DESC
            """,
            (user_id,),
        ).fetchall()
        lots = []
        for r in lot_rows:
            d = dict(r)
            d["intake_at_iso"] = _iso_utc(d.get("intake_at"))
            d["released_at_iso"] = _iso_utc(d.get("released_at"))
            d["timer_stopped"] = d.get("status") == "released"
            bill = _get_lot_billing_summary(conn, d["id"])
            if bill:
                d["original_quantity_kg"] = bill["original_quantity_kg"]
                d["remaining_quantity_kg"] = bill["remaining_quantity_kg"]
                d["released_quantity_kg"] = bill["released_quantity_kg"]
                d["agreed_rate_per_kg_day"] = bill["agreed_rate_per_kg_day"]
                d["live_price_inr"] = bill["total_charges_inr"]
                d["paid_total_inr"] = bill["paid_total_inr"]
                d["outstanding_inr"] = bill["outstanding_inr"]
                d["payment_status"] = bill["payment_status"]
                d["elapsed_days"] = bill["elapsed_days"]
            else:
                d["live_price_inr"] = 0.0
                d["outstanding_inr"] = 0.0
                d["payment_status"] = "pending"
            lots.append(d)

        dir_rows = conn.execute(
            """
            SELECT w.id, w.code, w.name, w.district, w.address, w.storage_type, w.status,
                   COALESCE(w.rate_per_kg_day, 0.05) AS rate_per_kg_day,
                   COALESCE(c.total_capacity_kg, 0) AS total_capacity_kg,
                   COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg,
                   COALESCE(c.reserved_capacity_kg, 0) AS reserved_capacity_kg
            FROM warehouses w
            LEFT JOIN warehouse_capacity c ON c.warehouse_id = w.id AND c.zone_id IS NULL
            WHERE w.status = 'active'
            ORDER BY w.id DESC
            """
        ).fetchall()
        directory_warehouses = []
        for r in dir_rows:
            d = dict(r)
            tot = float(d.get("total_capacity_kg") or 0.0)
            used = float(d.get("used_capacity_kg") or 0.0)
            resv = float(d.get("reserved_capacity_kg") or 0.0)
            d["available_capacity_kg"] = round(max(0.0, tot - used - resv), 2)
            directory_warehouses.append(d)

        bk_rows = conn.execute(
            """
            SELECT b.*, w.name AS warehouse_name, COALESCE(w.rate_per_kg_day, 0.05) AS rate_per_kg_day,
                   z.name AS zone_name, l.id AS lot_id, l.lot_code, l.intake_at, i.quantity_kg AS actual_kg
            FROM warehouse_bookings b
            JOIN warehouses w ON w.id = b.warehouse_id
            LEFT JOIN warehouse_zones z ON z.id = b.zone_id
            LEFT JOIN storage_lots l ON l.booking_id = b.id
            LEFT JOIN storage_items i ON i.lot_id = l.id
            WHERE b.farmer_user_id = ?
            ORDER BY b.id DESC
            """,
            (user_id,),
        ).fetchall()
        bookings = []
        for r in bk_rows:
            d = dict(r)
            d["intake_at_iso"] = _iso_utc(d.get("intake_at"))
            d["live_price_inr"] = _compute_live_storage_price(
                d.get("intake_at"), d.get("actual_kg") or d.get("requested_kg"), d.get("rate_per_kg_day")
            ) if d.get("intake_at") else 0.0
            bookings.append(d)

        is_operator = _is_warehouse_operator(user_id)
        operator_bookings = []
        if is_operator:
            if session.get("is_admin"):
                op_rows = conn.execute(
                    """
                    SELECT b.*, w.name AS warehouse_name, z.name AS zone_name, u.username AS farmer_username
                    FROM warehouse_bookings b
                    JOIN warehouses w ON w.id = b.warehouse_id
                    LEFT JOIN warehouse_zones z ON z.id = b.zone_id
                    JOIN users u ON u.id = b.farmer_user_id
                    ORDER BY b.id DESC
                    """
                ).fetchall()
            else:
                op_rows = conn.execute(
                    """
                    SELECT b.*, w.name AS warehouse_name, z.name AS zone_name, u.username AS farmer_username
                    FROM warehouse_bookings b
                    JOIN warehouses w ON w.id = b.warehouse_id
                    LEFT JOIN warehouse_zones z ON z.id = b.zone_id
                    JOIN users u ON u.id = b.farmer_user_id
                    JOIN warehouse_staff s ON s.warehouse_id = b.warehouse_id
                    WHERE s.user_id = ? AND s.status = 'active'
                    ORDER BY b.id DESC
                    """,
                    (user_id,),
                ).fetchall()
            operator_bookings = [dict(r) for r in op_rows]

        wd_rows = conn.execute(
            """
            SELECT wd.*, l.lot_code, w.name AS warehouse_name, i.commodity
            FROM storage_withdrawals wd
            JOIN storage_lots l ON l.id = wd.lot_id
            JOIN warehouses w ON w.id = wd.warehouse_id
            LEFT JOIN storage_items i ON i.lot_id = l.id
            WHERE wd.farmer_user_id = ?
            ORDER BY wd.id DESC
            """,
            (user_id,),
        ).fetchall()
        withdrawals = [dict(r) for r in wd_rows]

        pay_rows = conn.execute(
            """
            SELECT p.*, l.lot_code, w.name AS warehouse_name
            FROM storage_payments p
            LEFT JOIN storage_lots l ON l.id = p.lot_id
            LEFT JOIN warehouses w ON w.id = l.warehouse_id
            WHERE p.farmer_user_id = ?
            ORDER BY p.id DESC
            """,
            (user_id,),
        ).fetchall()
        payments = [dict(r) for r in pay_rows]

        rcp_rows = conn.execute(
            """
            SELECT r.*, l.lot_code, w.name AS warehouse_name
            FROM storage_receipts r
            JOIN storage_lots l ON l.id = r.lot_id
            JOIN warehouses w ON w.id = l.warehouse_id
            WHERE r.farmer_user_id = ?
            ORDER BY r.id DESC
            """,
            (user_id,),
        ).fetchall()
        receipts = [dict(r) for r in rcp_rows]

        operator_withdrawals = []
        if is_operator:
            if session.get("is_admin"):
                op_wd_rows = conn.execute(
                    """
                    SELECT wd.*, l.lot_code, w.name AS warehouse_name, u.username AS farmer_username, i.commodity
                    FROM storage_withdrawals wd
                    JOIN storage_lots l ON l.id = wd.lot_id
                    JOIN warehouses w ON w.id = wd.warehouse_id
                    JOIN users u ON u.id = wd.farmer_user_id
                    LEFT JOIN storage_items i ON i.lot_id = l.id
                    ORDER BY wd.id DESC
                    """
                ).fetchall()
            else:
                op_wd_rows = conn.execute(
                    """
                    SELECT wd.*, l.lot_code, w.name AS warehouse_name, u.username AS farmer_username, i.commodity
                    FROM storage_withdrawals wd
                    JOIN storage_lots l ON l.id = wd.lot_id
                    JOIN warehouses w ON w.id = wd.warehouse_id
                    JOIN users u ON u.id = wd.farmer_user_id
                    LEFT JOIN storage_items i ON i.lot_id = l.id
                    JOIN warehouse_staff s ON s.warehouse_id = wd.warehouse_id
                    WHERE s.user_id = ? AND s.status = 'active'
                    ORDER BY wd.id DESC
                    """,
                    (user_id,),
                ).fetchall()
            operator_withdrawals = [dict(r) for r in op_wd_rows]
    finally:
        conn.close()

    total_stock_kg = round(sum(float(l.get("remaining_quantity_kg") if l.get("remaining_quantity_kg") is not None else (l.get("quantity_kg") or 0)) for l in lots), 2)
    return render_template(
        "agristore.html",
        username=username,
        user_id=user_id,
        qr_info=qr_info,
        warehouses=warehouses,
        directory_warehouses=directory_warehouses,
        bookings=bookings,
        is_operator=is_operator,
        is_admin=bool(session.get("is_admin")),
        operator_bookings=operator_bookings,
        operator_withdrawals=operator_withdrawals,
        lots=lots,
        withdrawals=withdrawals,
        payments=payments,
        receipts=receipts,
        total_stock_kg=total_stock_kg,
    )


@warehouse_bp.route("/agristore/operator", methods=["GET"])
def agristore_operator_console():
    """Dedicated Warehouse Operator Console (separate from Client/Farmer dashboard)."""
    if "user_id" not in session:
        return redirect(url_for("login"))

    init_warehouse_db()
    user_id = _resolve_user_id(session.get("user_id"))
    if user_id is None:
        return redirect(url_for("login"))
    if not _is_warehouse_operator(user_id):
        return _err("Warehouse operator authorization required", 403)

    username = session.get("username", "Operator")
    is_admin = bool(session.get("is_admin"))
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        if is_admin:
            wh_rows = conn.execute(
                """
                SELECT w.*, COALESCE(c.total_capacity_kg, 0) AS total_capacity_kg,
                       COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg,
                       COALESCE(c.reserved_capacity_kg, 0) AS reserved_capacity_kg
                FROM warehouses w
                LEFT JOIN warehouse_capacity c ON c.warehouse_id = w.id AND c.zone_id IS NULL
                ORDER BY w.id DESC
                """
            ).fetchall()
            bk_rows = conn.execute(
                """
                SELECT b.*, w.name AS warehouse_name, u.username AS farmer_username
                FROM warehouse_bookings b
                JOIN warehouses w ON w.id = b.warehouse_id
                JOIN users u ON u.id = b.farmer_user_id
                WHERE b.status IN ('approved', 'completed')
                ORDER BY b.id DESC
                """
            ).fetchall()
            wd_rows = conn.execute(
                """
                SELECT wd.*, l.lot_code, l.remaining_quantity_kg, w.name AS warehouse_name,
                       u.username AS farmer_username, i.commodity
                FROM storage_withdrawals wd
                JOIN storage_lots l ON l.id = wd.lot_id
                JOIN warehouses w ON w.id = wd.warehouse_id
                JOIN users u ON u.id = wd.farmer_user_id
                LEFT JOIN storage_items i ON i.lot_id = l.id
                ORDER BY wd.id DESC
                """
            ).fetchall()
            lot_rows = conn.execute("SELECT id FROM storage_lots ORDER BY id DESC").fetchall()
            rcp_rows = conn.execute(
                "SELECT r.*, l.lot_code FROM storage_receipts r JOIN storage_lots l ON l.id = r.lot_id ORDER BY r.id DESC"
            ).fetchall()
        else:
            wh_rows = conn.execute(
                """
                SELECT w.*, COALESCE(c.total_capacity_kg, 0) AS total_capacity_kg,
                       COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg,
                       COALESCE(c.reserved_capacity_kg, 0) AS reserved_capacity_kg
                FROM warehouses w
                JOIN warehouse_staff s ON s.warehouse_id = w.id
                LEFT JOIN warehouse_capacity c ON c.warehouse_id = w.id AND c.zone_id IS NULL
                WHERE s.user_id = ? AND s.status = 'active'
                ORDER BY w.id DESC
                """,
                (user_id,),
            ).fetchall()
            bk_rows = conn.execute(
                """
                SELECT b.*, w.name AS warehouse_name, u.username AS farmer_username
                FROM warehouse_bookings b
                JOIN warehouses w ON w.id = b.warehouse_id
                JOIN users u ON u.id = b.farmer_user_id
                JOIN warehouse_staff s ON s.warehouse_id = b.warehouse_id
                WHERE s.user_id = ? AND s.status = 'active' AND b.status IN ('approved', 'completed')
                ORDER BY b.id DESC
                """,
                (user_id,),
            ).fetchall()
            wd_rows = conn.execute(
                """
                SELECT wd.*, l.lot_code, l.remaining_quantity_kg, w.name AS warehouse_name,
                       u.username AS farmer_username, i.commodity
                FROM storage_withdrawals wd
                JOIN storage_lots l ON l.id = wd.lot_id
                JOIN warehouses w ON w.id = wd.warehouse_id
                JOIN users u ON u.id = wd.farmer_user_id
                LEFT JOIN storage_items i ON i.lot_id = l.id
                JOIN warehouse_staff s ON s.warehouse_id = wd.warehouse_id
                WHERE s.user_id = ? AND s.status = 'active'
                ORDER BY wd.id DESC
                """,
                (user_id,),
            ).fetchall()
            lot_rows = conn.execute(
                """
                SELECT l.id FROM storage_lots l
                JOIN warehouse_staff s ON s.warehouse_id = l.warehouse_id
                WHERE s.user_id = ? AND s.status = 'active'
                ORDER BY l.id DESC
                """,
                (user_id,),
            ).fetchall()
            rcp_rows = conn.execute(
                """
                SELECT r.*, l.lot_code FROM storage_receipts r
                JOIN storage_lots l ON l.id = r.lot_id
                JOIN warehouse_staff s ON s.warehouse_id = l.warehouse_id
                WHERE s.user_id = ? AND s.status = 'active'
                ORDER BY r.id DESC
                """,
                (user_id,),
            ).fetchall()

        lots_billing = []
        for lr in lot_rows:
            s = _get_lot_billing_summary(conn, lr["id"])
            if s:
                lots_billing.append(s)
        receipts_by_lot = {}
        for r in rcp_rows:
            rd = dict(r)
            receipts_by_lot.setdefault(rd["lot_id"], []).append(rd)
    finally:
        conn.close()

    return render_template(
        "agristore_operator.html",
        username=username,
        is_admin=is_admin,
        assigned_warehouses=[dict(r) for r in wh_rows],
        approved_bookings=[dict(r) for r in bk_rows],
        withdrawals=[dict(r) for r in wd_rows],
        lots_billing=lots_billing,
        receipts_by_lot=receipts_by_lot,
    )


@warehouse_bp.route("/api/agristore/health", methods=["GET"])
def api_agristore_health():
    """Authenticated AgriStore health and user summary endpoint."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM warehouses WHERE owner_user_id = ?", (user_id,)
        ).fetchone()["cnt"]
        lot_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM storage_lots WHERE farmer_user_id = ?", (user_id,)
        ).fetchone()["cnt"]
    finally:
        conn.close()

    return _ok({
        "module": "agristore",
        "phase": "day1_foundation",
        "tables_ready": len(AGRISTORE_TABLES),
        "user_id": user_id,
        "warehouses": int(wh_count or 0),
        "lots": int(lot_count or 0),
    })


@warehouse_bp.route("/api/agristore/warehouses", methods=["GET", "POST"])
def api_agristore_warehouses():
    """List active warehouses for farmers or create a warehouse (Admin-only)."""
    init_warehouse_db()

    if request.method == "GET":
        user_id, err = _require_farmer()
        if err:
            return err
        scope = (request.args.get("scope") or "owned").strip().lower()
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            if scope == "directory":
                rows = conn.execute(
                    """
                    SELECT w.*, COALESCE(c.total_capacity_kg, 0) AS capacity_kg,
                           COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg,
                           COALESCE(c.reserved_capacity_kg, 0) AS reserved_capacity_kg
                    FROM warehouses w
                    LEFT JOIN warehouse_capacity c ON c.warehouse_id = w.id AND c.zone_id IS NULL
                    WHERE w.status = 'active'
                    ORDER BY w.id DESC
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT w.*, COALESCE(c.total_capacity_kg, 0) AS capacity_kg,
                           COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg,
                           COALESCE(c.reserved_capacity_kg, 0) AS reserved_capacity_kg
                    FROM warehouses w
                    LEFT JOIN warehouse_capacity c ON c.warehouse_id = w.id AND c.zone_id IS NULL
                    WHERE w.owner_user_id = ?
                    ORDER BY w.id DESC
                    """,
                    (user_id,),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                tot = float(d.get("capacity_kg") or 0.0)
                used = float(d.get("used_capacity_kg") or 0.0)
                resv = float(d.get("reserved_capacity_kg") or 0.0)
                d["available_capacity_kg"] = round(max(0.0, tot - used - resv), 2)
                out.append(d)
            return _ok({"warehouses": out})
        finally:
            conn.close()

    # POST: Admin-only warehouse creation
    user_id, err = _require_admin()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    district = (data.get("district") or "Dakshina Kannada").strip()
    address = (data.get("address") or "").strip()
    storage_type = (data.get("storage_type") or "ambient").strip().lower()
    if storage_type not in ("ambient", "cold_storage", "hermetic"):
        return _err("Invalid storage_type. Allowed: ambient, cold_storage, hermetic", 400)

    try:
        capacity_kg = float(data.get("capacity_kg") or 0)
    except (TypeError, ValueError):
        return _err("Invalid capacity_kg", 400)

    if not name or len(name) < 2 or capacity_kg < 0:
        return _err("Valid warehouse name and non-negative capacity_kg are required", 400)

    wh_code = f"WH-{user_id}-{secrets.token_hex(3).upper()}"
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        conn.execute(
            """
            INSERT INTO warehouses (owner_user_id, code, name, district, address, storage_type)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, wh_code, name, district, address, storage_type),
        )
        conn.commit()
        wh_row = dict(
            conn.execute("SELECT * FROM warehouses WHERE code = ?", (wh_code,)).fetchone()
        )
        conn.execute(
            "INSERT INTO warehouse_capacity (warehouse_id, total_capacity_kg, used_capacity_kg) VALUES (?, ?, 0)",
            (wh_row["id"], capacity_kg),
        )
        conn.execute(
            "INSERT INTO warehouse_staff (warehouse_id, user_id, staff_role) VALUES (?, ?, 'manager')",
            (wh_row["id"], user_id),
        )
        conn.commit()
        wh_row["capacity_kg"] = capacity_kg
    finally:
        conn.close()

    _log_access(user_id, "create_warehouse", warehouse_id=wh_row["id"], details=wh_code)
    return _ok({"warehouse": wh_row}, 201)


@warehouse_bp.route("/api/agristore/lots", methods=["GET", "POST"])
def api_agristore_lots():
    """List or intake a storage lot with a separate storage lot QR token."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()

    if request.method == "GET":
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            rows = conn.execute(
                """
                SELECT l.id, l.lot_code, l.lot_qr_token, l.status, l.intake_at,
                       w.name AS warehouse_name, i.commodity, i.variety, i.quantity_kg, i.quality_grade
                FROM storage_lots l
                JOIN warehouses w ON w.id = l.warehouse_id
                LEFT JOIN storage_items i ON i.lot_id = l.id
                WHERE l.farmer_user_id = ?
                ORDER BY l.id DESC
                """,
                (user_id,),
            ).fetchall()
            return _ok({"lots": [dict(r) for r in rows]})
        finally:
            conn.close()

    data = request.get_json(silent=True) or {}
    commodity = (data.get("commodity") or "").strip()
    variety = (data.get("variety") or "").strip()
    quality_grade = (data.get("quality_grade") or "Standard").strip()
    try:
        warehouse_id = int(data.get("warehouse_id"))
        quantity_kg = float(data.get("quantity_kg") or 0)
    except (TypeError, ValueError):
        return _err("Valid warehouse_id and quantity_kg are required", 400)

    if not commodity or quantity_kg <= 0:
        return _err("Commodity and positive quantity_kg are required", 400)

    # Enforce warehouse operator / admin authorization (never allow regular farmers to self-intake)
    actor_id, op_err = _require_operator(warehouse_id)
    if op_err:
        return op_err

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        _begin_tx(conn)
        wh = conn.execute(
            "SELECT id, COALESCE(rate_per_kg_day, 0.05) AS rate_per_kg_day FROM warehouses WHERE id = ? AND status = 'active'",
            (warehouse_id,),
        ).fetchone()
        if not wh:
            conn.rollback()
            return _err("Active warehouse not found", 404)

        farmer_id = user_id
        if data.get("farmer_user_id") is not None:
            try:
                req_fid = int(data.get("farmer_user_id"))
            except (TypeError, ValueError):
                conn.rollback()
                return _err("Invalid farmer_user_id", 400)
            f_row = conn.execute("SELECT id FROM users WHERE id = ?", (req_fid,)).fetchone()
            if not f_row:
                conn.rollback()
                return _err("Target farmer not found", 404)
            farmer_id = int(f_row["id"])

        cap = _get_capacity_row(conn, warehouse_id, None)
        if cap:
            cap_info = _compute_capacity_dict(cap)
            new_used = cap_info["used_capacity_kg"] + quantity_kg
            if cap_info["total_capacity_kg"] > 0 and (new_used + cap_info["reserved_capacity_kg"]) > cap_info["total_capacity_kg"]:
                conn.rollback()
                return _err("Intake exceeds available warehouse capacity", 409)
            conn.execute(
                "UPDATE warehouse_capacity SET used_capacity_kg = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_used, cap["id"]),
            )

        agreed_rate = float(wh["rate_per_kg_day"] or 0.05)
        lot_code = f"LOT-{farmer_id}-{secrets.token_hex(4).upper()}"
        lot_qr_token = f"AGLOT-{secrets.token_urlsafe(24)}"
        conn.execute(
            """
            INSERT INTO storage_lots
            (lot_code, lot_qr_token, warehouse_id, farmer_user_id, created_by, agreed_rate_per_kg_day, original_quantity_kg, remaining_quantity_kg, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'stored')
            """,
            (lot_code, lot_qr_token, warehouse_id, farmer_id, actor_id, agreed_rate, quantity_kg, quantity_kg),
        )
        lot_row = dict(
            conn.execute("SELECT * FROM storage_lots WHERE lot_code = ?", (lot_code,)).fetchone()
        )
        conn.execute(
            """
            INSERT INTO storage_items (lot_id, commodity, variety, quantity_kg, original_quantity_kg, quality_grade)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (lot_row["id"], commodity, variety, quantity_kg, quantity_kg, quality_grade),
        )
        conn.execute(
            """
            INSERT INTO storage_movements (lot_id, actor_user_id, movement_type, quantity_kg, notes)
            VALUES (?, ?, 'IN', ?, 'Direct operator lot intake')
            """,
            (lot_row["id"], actor_id, quantity_kg),
        )
        intake_receipt = _issue_receipt(conn, lot_row["id"], "intake", actor_id)
        conn.commit()
        lot_row["commodity"] = commodity
        lot_row["quantity_kg"] = quantity_kg
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    _log_access(actor_id, "intake_lot", warehouse_id=warehouse_id, details=lot_code)
    return _ok({"lot": lot_row, "receipt": intake_receipt}, 201)


@warehouse_bp.route("/api/agristore/operator/overview", methods=["GET"])
def api_agristore_operator_overview():
    """Warehouse operator / admin overview (RBAC-protected)."""
    user_id, err = _require_operator()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        rows = conn.execute(
            """
            SELECT w.id, w.code, w.name, w.district, w.storage_type, w.status
            FROM warehouses w
            JOIN warehouse_staff s ON s.warehouse_id = w.id
            WHERE s.user_id = ? AND s.status = 'active'
            ORDER BY w.id DESC
            """,
            (user_id,),
        ).fetchall()
        return _ok({"operator_user_id": user_id, "assigned_warehouses": [dict(r) for r in rows]})
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/warehouses/<int:warehouse_id>", methods=["PUT"])
def api_agristore_warehouse_update(warehouse_id):
    """Admin-only endpoint to update warehouse details and capacity."""
    actor_id, err = _require_admin()
    if err:
        return err

    init_warehouse_db()
    data = request.get_json(silent=True) or {}
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh = conn.execute("SELECT * FROM warehouses WHERE id = ?", (warehouse_id,)).fetchone()
        if not wh:
            return _err("Warehouse not found", 404)

        name = (data.get("name") or wh["name"]).strip()
        district = (data.get("district") or wh["district"]).strip()
        address = (data.get("address") if data.get("address") is not None else (wh["address"] or "")).strip()
        storage_type = (data.get("storage_type") or wh["storage_type"]).strip().lower()
        status = (data.get("status") or wh["status"]).strip().lower()
        if not name or len(name) < 2:
            return _err("Valid warehouse name is required", 400)
        if storage_type not in VALID_STORAGE_TYPES:
            return _err("Invalid storage_type", 400)
        if status not in ("active", "inactive"):
            return _err("Invalid status. Allowed: active, inactive", 400)

        cap_row = _get_capacity_row(conn, warehouse_id, None)
        cap_info = _compute_capacity_dict(cap_row)
        new_cap = cap_info["total_capacity_kg"]
        if data.get("capacity_kg") is not None:
            try:
                new_cap = float(data.get("capacity_kg"))
            except (TypeError, ValueError):
                return _err("Invalid capacity_kg", 400)
            if new_cap < 0:
                return _err("capacity_kg cannot be negative", 400)
            if new_cap < (cap_info["used_capacity_kg"] + cap_info["reserved_capacity_kg"]):
                return _err("capacity_kg cannot be less than used + reserved capacity", 409)

        conn.execute(
            """
            UPDATE warehouses
            SET name = ?, district = ?, address = ?, storage_type = ?, status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (name, district, address, storage_type, status, warehouse_id),
        )
        if cap_row:
            conn.execute(
                "UPDATE warehouse_capacity SET total_capacity_kg = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_cap, cap_row["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO warehouse_capacity (warehouse_id, total_capacity_kg, used_capacity_kg, reserved_capacity_kg) VALUES (?, ?, 0, 0)",
                (warehouse_id, new_cap),
            )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM warehouses WHERE id = ?", (warehouse_id,)).fetchone())
        updated.update(_compute_capacity_dict(_get_capacity_row(conn, warehouse_id, None)))
    finally:
        conn.close()

    _log_access(actor_id, "admin_update_warehouse", warehouse_id=warehouse_id, details=f"cap={new_cap}")
    return _ok({"warehouse": updated})


@warehouse_bp.route("/api/agristore/admin/overview", methods=["GET"])
def api_agristore_admin_overview():
    """Admin-only AgriStore system overview with per-warehouse capacity & activity accuracy."""
    user_id, err = _require_admin()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh_rows = conn.execute(
            """
            SELECT w.*,
                   COALESCE(c.total_capacity_kg, 0) AS total_capacity_kg,
                   COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg,
                   COALESCE(c.reserved_capacity_kg, 0) AS reserved_capacity_kg,
                   (SELECT COUNT(*) FROM warehouse_zones z WHERE z.warehouse_id = w.id AND z.status = 'active') AS zones_count,
                   (SELECT COUNT(*) FROM storage_lots l WHERE l.warehouse_id = w.id AND l.status = 'stored') AS lots_count,
                   (SELECT COUNT(*) FROM warehouse_bookings b WHERE b.warehouse_id = w.id AND b.status = 'pending') AS pending_bookings_count,
                   (SELECT COUNT(*) FROM warehouse_bookings b WHERE b.warehouse_id = w.id AND b.status = 'approved') AS approved_bookings_count
            FROM warehouses w
            LEFT JOIN warehouse_capacity c ON c.warehouse_id = w.id AND c.zone_id IS NULL
            ORDER BY w.id DESC
            """
        ).fetchall()

        warehouses = []
        tot_cap = tot_used = tot_resv = 0.0
        for r in wh_rows:
            d = dict(r)
            t = float(d.get("total_capacity_kg") or 0.0)
            u = float(d.get("used_capacity_kg") or 0.0)
            resv = float(d.get("reserved_capacity_kg") or 0.0)
            avail = round(max(0.0, t - u - resv), 2)
            d["available_capacity_kg"] = avail
            warehouses.append(d)
            tot_cap += t
            tot_used += u
            tot_resv += resv

        bk_rows = conn.execute(
            """
            SELECT b.*, w.name AS warehouse_name, COALESCE(w.rate_per_kg_day, 0.05) AS rate_per_kg_day,
                   u.username AS farmer_username, l.id AS lot_id, l.lot_code, l.intake_at, i.quantity_kg AS actual_kg
            FROM warehouse_bookings b
            JOIN warehouses w ON w.id = b.warehouse_id
            JOIN users u ON u.id = b.farmer_user_id
            LEFT JOIN storage_lots l ON l.booking_id = b.id
            LEFT JOIN storage_items i ON i.lot_id = l.id
            ORDER BY b.id DESC
            """
        ).fetchall()
        bookings_out = []
        for r in bk_rows:
            d = dict(r)
            d["intake_at_iso"] = _iso_utc(d.get("intake_at"))
            d["live_price_inr"] = _compute_live_storage_price(
                d.get("intake_at"), d.get("actual_kg") or d.get("requested_kg"), d.get("rate_per_kg_day")
            ) if d.get("intake_at") else 0.0
            bookings_out.append(d)
        lot_total = conn.execute("SELECT COUNT(*) AS cnt FROM storage_lots").fetchone()["cnt"]
        wd_rows = conn.execute(
            """
            SELECT wd.*, l.lot_code, l.remaining_quantity_kg, w.name AS warehouse_name, u.username AS farmer_username, i.commodity
            FROM storage_withdrawals wd
            JOIN storage_lots l ON l.id = wd.lot_id
            JOIN warehouses w ON w.id = wd.warehouse_id
            JOIN users u ON u.id = wd.farmer_user_id
            LEFT JOIN storage_items i ON i.lot_id = l.id
            ORDER BY wd.id DESC
            """
        ).fetchall()
        lot_rows = conn.execute("SELECT id FROM storage_lots ORDER BY id DESC").fetchall()
        lots_billing = []
        for lr in lot_rows:
            s = _get_lot_billing_summary(conn, lr["id"])
            if s:
                lots_billing.append(s)
        pay_rows = conn.execute(
            """
            SELECT p.*, l.lot_code, w.name AS warehouse_name, u.username AS farmer_username
            FROM storage_payments p
            LEFT JOIN storage_lots l ON l.id = p.lot_id
            LEFT JOIN warehouses w ON w.id = l.warehouse_id
            JOIN users u ON u.id = p.farmer_user_id
            ORDER BY p.id DESC
            """
        ).fetchall()
        rcp_rows = conn.execute(
            """
            SELECT r.*, l.lot_code, w.name AS warehouse_name
            FROM storage_receipts r
            JOIN storage_lots l ON l.id = r.lot_id
            JOIN warehouses w ON w.id = l.warehouse_id
            ORDER BY r.id DESC
            """
        ).fetchall()
        return _ok({
            "admin_user_id": user_id,
            "total_warehouses": len(warehouses),
            "total_lots": int(lot_total or 0),
            "total_capacity_kg": round(tot_cap, 2),
            "total_used_kg": round(tot_used, 2),
            "total_reserved_kg": round(tot_resv, 2),
            "total_available_kg": round(max(0.0, tot_cap - tot_used - tot_resv), 2),
            "warehouses": warehouses,
            "bookings": bookings_out,
            "withdrawals": [dict(r) for r in wd_rows],
            "lots": lots_billing,
            "payments": [dict(r) for r in pay_rows],
            "receipts": [dict(r) for r in rcp_rows],
        })
    finally:
        conn.close()


# ------------------------------------------------------------------
# TASK 1: Warehouse Zones & Capacity CRUD
# ------------------------------------------------------------------

@warehouse_bp.route("/api/agristore/warehouses/<int:warehouse_id>/zones", methods=["GET", "POST"])
def api_warehouse_zones(warehouse_id):
    """List or create storage zones for a warehouse."""
    init_warehouse_db()

    if request.method == "GET":
        user_id, err = _require_farmer()
        if err:
            return err
        include_inactive = request.args.get("include_inactive") == "1"
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            wh = conn.execute("SELECT id FROM warehouses WHERE id = ?", (warehouse_id,)).fetchone()
            if not wh:
                return _err("Warehouse not found", 404)
            sql = """
                SELECT z.*, COALESCE(c.total_capacity_kg, 0) AS total_capacity_kg,
                       COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg,
                       COALESCE(c.reserved_capacity_kg, 0) AS reserved_capacity_kg
                FROM warehouse_zones z
                LEFT JOIN warehouse_capacity c ON c.warehouse_id = z.warehouse_id AND c.zone_id = z.id
                WHERE z.warehouse_id = ?
            """
            if not include_inactive:
                sql += " AND z.status = 'active'"
            sql += " ORDER BY z.id ASC"
            rows = conn.execute(sql, (warehouse_id,)).fetchall()
            zones = []
            for r in rows:
                d = dict(r)
                total = float(d.get("total_capacity_kg") or 0.0)
                used = float(d.get("used_capacity_kg") or 0.0)
                reserved = float(d.get("reserved_capacity_kg") or 0.0)
                d["available_capacity_kg"] = max(0.0, total - used - reserved)
                zones.append(d)
            return _ok({"zones": zones})
        finally:
            conn.close()

    # POST: operator/admin only
    user_id, err = _require_operator(warehouse_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    zone_code = (data.get("zone_code") or "").strip().upper()
    zone_type = (data.get("zone_type") or "ambient").strip().lower()
    if zone_type not in VALID_STORAGE_TYPES:
        return _err("Invalid zone_type. Allowed: ambient, cold_storage, hermetic", 400)
    if not name or len(name) < 2:
        return _err("Valid zone name is required", 400)

    try:
        total_capacity_kg = float(data.get("total_capacity_kg") if data.get("total_capacity_kg") is not None else 0)
    except (TypeError, ValueError):
        return _err("Invalid total_capacity_kg", 400)
    if total_capacity_kg < 0:
        return _err("Capacity cannot be negative", 400)

    target_temp_c = data.get("target_temp_c")
    target_humidity_pct = data.get("target_humidity_pct")
    try:
        if target_temp_c is not None and target_temp_c != "":
            target_temp_c = float(target_temp_c)
        else:
            target_temp_c = None
        if target_humidity_pct is not None and target_humidity_pct != "":
            target_humidity_pct = float(target_humidity_pct)
            if target_humidity_pct < 0 or target_humidity_pct > 100:
                return _err("target_humidity_pct must be between 0 and 100", 400)
        else:
            target_humidity_pct = None
    except (TypeError, ValueError):
        return _err("Invalid temperature or humidity target", 400)

    if not zone_code:
        zone_code = f"ZN-{warehouse_id}-{secrets.token_hex(2).upper()}"

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh = conn.execute("SELECT id FROM warehouses WHERE id = ?", (warehouse_id,)).fetchone()
        if not wh:
            return _err("Warehouse not found", 404)
        dup = conn.execute(
            "SELECT id FROM warehouse_zones WHERE warehouse_id = ? AND zone_code = ?",
            (warehouse_id, zone_code),
        ).fetchone()
        if dup:
            return _err("Zone code already exists in this warehouse", 409)

        conn.execute(
            """
            INSERT INTO warehouse_zones (warehouse_id, zone_code, name, zone_type, target_temp_c, target_humidity_pct, status)
            VALUES (?, ?, ?, ?, ?, ?, 'active')
            """,
            (warehouse_id, zone_code, name, zone_type, target_temp_c, target_humidity_pct),
        )
        zone_row = dict(
            conn.execute(
                "SELECT * FROM warehouse_zones WHERE warehouse_id = ? AND zone_code = ?",
                (warehouse_id, zone_code),
            ).fetchone()
        )
        conn.execute(
            """
            INSERT INTO warehouse_capacity (warehouse_id, zone_id, total_capacity_kg, used_capacity_kg, reserved_capacity_kg)
            VALUES (?, ?, ?, 0, 0)
            """,
            (warehouse_id, zone_row["id"], total_capacity_kg),
        )
        conn.commit()
        zone_row["total_capacity_kg"] = total_capacity_kg
        zone_row["used_capacity_kg"] = 0.0
        zone_row["reserved_capacity_kg"] = 0.0
        zone_row["available_capacity_kg"] = total_capacity_kg
    finally:
        conn.close()

    _log_access(user_id, "create_zone", warehouse_id=warehouse_id, details=zone_code)
    return _ok({"zone": zone_row}, 201)


@warehouse_bp.route("/api/agristore/zones/<int:zone_id>", methods=["GET", "PUT", "DELETE"])
def api_warehouse_zone_detail(zone_id):
    """Retrieve, update, or safely deactivate a warehouse zone."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        z_row = conn.execute("SELECT * FROM warehouse_zones WHERE id = ?", (zone_id,)).fetchone()
        if not z_row:
            return _err("Zone not found", 404)
        warehouse_id = int(z_row["warehouse_id"])
    finally:
        conn.close()

    if request.method == "GET":
        user_id, err = _require_farmer()
        if err:
            return err
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            row = conn.execute("SELECT * FROM warehouse_zones WHERE id = ?", (zone_id,)).fetchone()
            cap = _get_capacity_row(conn, warehouse_id, zone_id)
            zone_dict = dict(row)
            zone_dict.update(_compute_capacity_dict(cap))
            return _ok({"zone": zone_dict})
        finally:
            conn.close()

    user_id, err = _require_operator(warehouse_id)
    if err:
        return err

    if request.method == "PUT":
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or z_row["name"]).strip()
        zone_type = (data.get("zone_type") or z_row["zone_type"]).strip().lower()
        status = (data.get("status") or z_row["status"]).strip().lower()
        if not name or len(name) < 2:
            return _err("Valid zone name is required", 400)
        if zone_type not in VALID_STORAGE_TYPES:
            return _err("Invalid zone_type", 400)
        if status not in ("active", "inactive"):
            return _err("Invalid status. Allowed: active, inactive", 400)

        target_temp_c = data.get("target_temp_c", z_row["target_temp_c"])
        target_humidity_pct = data.get("target_humidity_pct", z_row["target_humidity_pct"])
        try:
            if target_temp_c is not None and target_temp_c != "":
                target_temp_c = float(target_temp_c)
            else:
                target_temp_c = None
            if target_humidity_pct is not None and target_humidity_pct != "":
                target_humidity_pct = float(target_humidity_pct)
                if target_humidity_pct < 0 or target_humidity_pct > 100:
                    return _err("target_humidity_pct must be between 0 and 100", 400)
            else:
                target_humidity_pct = None
        except (TypeError, ValueError):
            return _err("Invalid temperature or humidity target", 400)

        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            conn.execute(
                """
                UPDATE warehouse_zones
                SET name = ?, zone_type = ?, target_temp_c = ?, target_humidity_pct = ?,
                    status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (name, zone_type, target_temp_c, target_humidity_pct, status, zone_id),
            )
            conn.commit()
            updated = dict(conn.execute("SELECT * FROM warehouse_zones WHERE id = ?", (zone_id,)).fetchone())
            cap = _get_capacity_row(conn, warehouse_id, zone_id)
            updated.update(_compute_capacity_dict(cap))
        finally:
            conn.close()

        _log_access(user_id, "update_zone", warehouse_id=warehouse_id, details=f"zone:{zone_id}")
        return _ok({"zone": updated})

    # DELETE -> safe deactivation
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        cap = _get_capacity_row(conn, warehouse_id, zone_id)
        cap_info = _compute_capacity_dict(cap)
        if cap_info["used_capacity_kg"] > 0:
            return _err("Cannot deactivate zone with active stored inventory", 409)
        conn.execute(
            "UPDATE warehouse_zones SET status = 'inactive', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (zone_id,),
        )
        conn.commit()
    finally:
        conn.close()

    _log_access(user_id, "deactivate_zone", warehouse_id=warehouse_id, details=f"zone:{zone_id}")
    return _ok({"zone_id": zone_id, "status": "inactive"})


@warehouse_bp.route("/api/agristore/zones/<int:zone_id>/capacity", methods=["GET", "POST"])
def api_zone_capacity(zone_id):
    """Retrieve or configure capacity for a warehouse zone."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        z_row = conn.execute("SELECT * FROM warehouse_zones WHERE id = ?", (zone_id,)).fetchone()
        if not z_row:
            return _err("Zone not found", 404)
        warehouse_id = int(z_row["warehouse_id"])
    finally:
        conn.close()

    if request.method == "GET":
        user_id, err = _require_farmer()
        if err:
            return err
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            cap = _get_capacity_row(conn, warehouse_id, zone_id)
            out = {"warehouse_id": warehouse_id, "zone_id": zone_id}
            out.update(_compute_capacity_dict(cap))
            return _ok({"capacity": out})
        finally:
            conn.close()

    user_id, err = _require_operator(warehouse_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    if data.get("total_capacity_kg") is None:
        return _err("total_capacity_kg is required", 400)
    try:
        total_cap = float(data.get("total_capacity_kg"))
    except (TypeError, ValueError):
        return _err("Invalid total_capacity_kg", 400)
    if total_cap < 0:
        return _err("Capacity cannot be negative", 400)

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        cap = _get_capacity_row(conn, warehouse_id, zone_id)
        cur = _compute_capacity_dict(cap)
        used_cap = cur["used_capacity_kg"]
        reserved_cap = cur["reserved_capacity_kg"]
        if data.get("used_capacity_kg") is not None:
            try:
                used_cap = float(data.get("used_capacity_kg"))
            except (TypeError, ValueError):
                return _err("Invalid used_capacity_kg", 400)
            if used_cap < 0:
                return _err("used_capacity_kg cannot be negative", 400)
        if total_cap < (used_cap + reserved_cap):
            return _err("total_capacity_kg cannot be less than used + reserved capacity", 409)

        if cap:
            conn.execute(
                """
                UPDATE warehouse_capacity
                SET total_capacity_kg = ?, used_capacity_kg = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (total_cap, used_cap, cap["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO warehouse_capacity (warehouse_id, zone_id, total_capacity_kg, used_capacity_kg, reserved_capacity_kg)
                VALUES (?, ?, ?, ?, 0)
                """,
                (warehouse_id, zone_id, total_cap, used_cap),
            )
        conn.commit()
        updated = _compute_capacity_dict(_get_capacity_row(conn, warehouse_id, zone_id))
        updated["warehouse_id"] = warehouse_id
        updated["zone_id"] = zone_id
    finally:
        conn.close()

    _log_access(user_id, "update_zone_capacity", warehouse_id=warehouse_id, details=f"zone:{zone_id}={total_cap}")
    return _ok({"capacity": updated})


# ------------------------------------------------------------------
# TASK 2: Warehouse Staff Assignment APIs
# ------------------------------------------------------------------

@warehouse_bp.route("/api/agristore/warehouses/<int:warehouse_id>/staff", methods=["GET", "POST"])
def api_warehouse_staff(warehouse_id):
    """List or assign warehouse staff using existing KrishiSense user accounts."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh = conn.execute("SELECT id FROM warehouses WHERE id = ?", (warehouse_id,)).fetchone()
        if not wh:
            return _err("Warehouse not found", 404)
    finally:
        conn.close()

    if request.method == "GET":
        user_id, err = _require_operator(warehouse_id)
        if err:
            return err
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            rows = conn.execute(
                """
                SELECT s.id, s.warehouse_id, s.user_id, s.staff_role, s.status,
                       s.assigned_at, s.assigned_by, s.updated_by, s.updated_at,
                       u.username
                FROM warehouse_staff s
                JOIN users u ON u.id = s.user_id
                WHERE s.warehouse_id = ?
                ORDER BY s.id ASC
                """,
                (warehouse_id,),
            ).fetchall()
            return _ok({"staff": [dict(r) for r in rows]})
        finally:
            conn.close()

    actor_id, err = _require_warehouse_admin(warehouse_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    staff_role = (data.get("staff_role") or "operator").strip().lower()
    if staff_role not in VALID_STAFF_ROLES:
        return _err(f"Invalid staff_role. Allowed: {', '.join(VALID_STAFF_ROLES)}", 400)

    target_user_id = data.get("user_id")
    target_username = (data.get("username") or "").strip()

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        if target_user_id is not None:
            try:
                target_user_id = int(target_user_id)
            except (TypeError, ValueError):
                return _err("Invalid user_id", 400)
            u_row = conn.execute("SELECT id, username FROM users WHERE id = ?", (target_user_id,)).fetchone()
        elif target_username:
            u_row = conn.execute("SELECT id, username FROM users WHERE username = ?", (target_username,)).fetchone()
        else:
            return _err("user_id or username is required", 400)

        if not u_row:
            return _err("Target user not found", 404)
        uid_val = int(u_row["id"])

        dup = conn.execute(
            "SELECT id FROM warehouse_staff WHERE warehouse_id = ? AND user_id = ? AND status = 'active'",
            (warehouse_id, uid_val),
        ).fetchone()
        if dup:
            return _err("User already has an active staff assignment in this warehouse", 409)

        conn.execute(
            """
            INSERT INTO warehouse_staff (warehouse_id, user_id, staff_role, status, assigned_by, updated_by, updated_at)
            VALUES (?, ?, ?, 'active', ?, ?, CURRENT_TIMESTAMP)
            """,
            (warehouse_id, uid_val, staff_role, actor_id, actor_id),
        )
        conn.commit()
        staff_row = dict(
            conn.execute(
                """
                SELECT s.id, s.warehouse_id, s.user_id, s.staff_role, s.status,
                       s.assigned_at, s.assigned_by, s.updated_by, u.username
                FROM warehouse_staff s
                JOIN users u ON u.id = s.user_id
                WHERE s.warehouse_id = ? AND s.user_id = ? AND s.status = 'active'
                ORDER BY s.id DESC LIMIT 1
                """,
                (warehouse_id, uid_val),
            ).fetchone()
        )
    finally:
        conn.close()

    _log_access(actor_id, "assign_staff", warehouse_id=warehouse_id, details=f"user:{uid_val}:{staff_role}")
    return _ok({"staff": staff_row}, 201)


@warehouse_bp.route("/api/agristore/staff/<int:staff_id>", methods=["PUT", "DELETE"])
def api_warehouse_staff_detail(staff_id):
    """Update staff role or deactivate a warehouse staff assignment."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        s_row = conn.execute("SELECT * FROM warehouse_staff WHERE id = ?", (staff_id,)).fetchone()
        if not s_row:
            return _err("Staff assignment not found", 404)
        warehouse_id = int(s_row["warehouse_id"])
    finally:
        conn.close()

    actor_id, err = _require_warehouse_admin(warehouse_id)
    if err:
        return err

    if request.method == "PUT":
        data = request.get_json(silent=True) or {}
        staff_role = (data.get("staff_role") or s_row["staff_role"]).strip().lower()
        status = (data.get("status") or s_row["status"]).strip().lower()
        if staff_role not in VALID_STAFF_ROLES:
            return _err(f"Invalid staff_role. Allowed: {', '.join(VALID_STAFF_ROLES)}", 400)
        if status not in ("active", "inactive"):
            return _err("Invalid status. Allowed: active, inactive", 400)

        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            conn.execute(
                """
                UPDATE warehouse_staff
                SET staff_role = ?, status = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (staff_role, status, actor_id, staff_id),
            )
            conn.commit()
            updated = dict(conn.execute("SELECT * FROM warehouse_staff WHERE id = ?", (staff_id,)).fetchone())
        finally:
            conn.close()

        _log_access(actor_id, "update_staff", warehouse_id=warehouse_id, details=f"staff:{staff_id}:{staff_role}")
        return _ok({"staff": updated})

    # DELETE -> deactivate
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        conn.execute(
            """
            UPDATE warehouse_staff
            SET status = 'inactive', updated_by = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (actor_id, staff_id),
        )
        conn.commit()
    finally:
        conn.close()

    _log_access(actor_id, "deactivate_staff", warehouse_id=warehouse_id, details=f"staff:{staff_id}")
    return _ok({"staff_id": staff_id, "status": "inactive"})


# ------------------------------------------------------------------
# TASK 3: Booking & Reservation Workflow
# ------------------------------------------------------------------

def _normalize_to_kg(quantity, unit):
    """Convert unit quantity to kg for capacity checks."""
    u = (unit or "kg").strip().lower()
    if u == "kg":
        return float(quantity)
    if u == "quintal":
        return float(quantity) * 100.0
    if u == "ton":
        return float(quantity) * 1000.0
    # bags: assume 50kg standard bag if unit is bags
    if u == "bags":
        return float(quantity) * 50.0
    return float(quantity)


@warehouse_bp.route("/api/agristore/bookings", methods=["GET", "POST"])
def api_agristore_bookings():
    """Create a farmer booking or list farmer/operator bookings."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()

    if request.method == "GET":
        scope = (request.args.get("scope") or "farmer").strip().lower()
        wh_filter = request.args.get("warehouse_id")
        status_filter = (request.args.get("status") or "").strip().lower()

        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            if scope == "operator":
                if wh_filter:
                    try:
                        wh_id_int = int(wh_filter)
                    except (TypeError, ValueError):
                        return _err("Invalid warehouse_id", 400)
                    if not _is_warehouse_operator(user_id, wh_id_int):
                        return _err("Warehouse operator authorization required", 403)
                    sql = """
                        SELECT b.*, w.name AS warehouse_name, z.name AS zone_name, u.username AS farmer_username
                        FROM warehouse_bookings b
                        JOIN warehouses w ON w.id = b.warehouse_id
                        LEFT JOIN warehouse_zones z ON z.id = b.zone_id
                        JOIN users u ON u.id = b.farmer_user_id
                        WHERE b.warehouse_id = ?
                    """
                    params = [wh_id_int]
                else:
                    if session.get("is_admin"):
                        sql = """
                            SELECT b.*, w.name AS warehouse_name, z.name AS zone_name, u.username AS farmer_username
                            FROM warehouse_bookings b
                            JOIN warehouses w ON w.id = b.warehouse_id
                            LEFT JOIN warehouse_zones z ON z.id = b.zone_id
                            JOIN users u ON u.id = b.farmer_user_id
                            WHERE 1=1
                        """
                        params = []
                    else:
                        if not _is_warehouse_operator(user_id):
                            return _err("Warehouse operator authorization required", 403)
                        sql = """
                            SELECT b.*, w.name AS warehouse_name, z.name AS zone_name, u.username AS farmer_username
                            FROM warehouse_bookings b
                            JOIN warehouses w ON w.id = b.warehouse_id
                            LEFT JOIN warehouse_zones z ON z.id = b.zone_id
                            JOIN users u ON u.id = b.farmer_user_id
                            JOIN warehouse_staff s ON s.warehouse_id = b.warehouse_id
                            WHERE s.user_id = ? AND s.status = 'active'
                        """
                        params = [user_id]
                if status_filter:
                    sql += " AND b.status = ?"
                    params.append(status_filter)
                sql += " ORDER BY b.id DESC"
                rows = conn.execute(sql, tuple(params)).fetchall()
                return _ok({"bookings": [dict(r) for r in rows]})

            sql = """
                SELECT b.*, w.name AS warehouse_name, z.name AS zone_name
                FROM warehouse_bookings b
                JOIN warehouses w ON w.id = b.warehouse_id
                LEFT JOIN warehouse_zones z ON z.id = b.zone_id
                WHERE b.farmer_user_id = ?
            """
            params = [user_id]
            if status_filter:
                sql += " AND b.status = ?"
                params.append(status_filter)
            sql += " ORDER BY b.id DESC"
            rows = conn.execute(sql, tuple(params)).fetchall()
            return _ok({"bookings": [dict(r) for r in rows]})
        finally:
            conn.close()

    # POST: Farmer creates a booking
    data = request.get_json(silent=True) or {}
    try:
        warehouse_id = int(data.get("warehouse_id"))
    except (TypeError, ValueError):
        return _err("Valid warehouse_id is required", 400)

    zone_id = data.get("zone_id")
    if zone_id is not None and zone_id != "":
        try:
            zone_id = int(zone_id)
        except (TypeError, ValueError):
            return _err("Invalid zone_id", 400)
    else:
        zone_id = None

    commodity = (data.get("commodity") or "").strip()
    unit = (data.get("unit") or "kg").strip().lower()
    if unit not in VALID_BOOKING_UNITS:
        return _err(f"Invalid unit. Allowed: {', '.join(VALID_BOOKING_UNITS)}", 400)

    try:
        raw_qty = float(data.get("requested_kg") if data.get("requested_kg") is not None else data.get("quantity") or 0)
    except (TypeError, ValueError):
        return _err("Invalid requested quantity", 400)

    if not commodity or raw_qty <= 0:
        return _err("Commodity and positive requested quantity are required", 400)

    requested_kg = _normalize_to_kg(raw_qty, unit)
    start_date = (data.get("start_date") or "").strip()
    end_date = (data.get("end_date") or "").strip() or None
    storage_type = (data.get("storage_type") or "ambient").strip().lower()
    if storage_type not in VALID_STORAGE_TYPES:
        return _err("Invalid storage_type", 400)
    if not start_date:
        return _err("Expected deposit start_date is required", 400)

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh = conn.execute(
            "SELECT * FROM warehouses WHERE id = ? AND status = 'active'",
            (warehouse_id,),
        ).fetchone()
        if not wh:
            return _err("Active warehouse not found", 404)

        if zone_id is not None:
            z = conn.execute(
                "SELECT * FROM warehouse_zones WHERE id = ? AND warehouse_id = ? AND status = 'active'",
                (zone_id, warehouse_id),
            ).fetchone()
            if not z:
                return _err("Active storage zone not found in this warehouse", 404)
            storage_type = z["zone_type"]

        cap = _get_capacity_row(conn, warehouse_id, zone_id)
        cap_info = _compute_capacity_dict(cap)
        if cap_info["total_capacity_kg"] > 0 and requested_kg > cap_info["available_capacity_kg"]:
            return _err("Insufficient available capacity for requested booking", 409)

        booking_code = f"BK-{user_id}-{secrets.token_hex(4).upper()}"
        conn.execute(
            """
            INSERT INTO warehouse_bookings
            (booking_code, warehouse_id, zone_id, farmer_user_id, commodity, requested_kg, unit, storage_type, start_date, end_date, status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', CURRENT_TIMESTAMP)
            """,
            (booking_code, warehouse_id, zone_id, user_id, commodity, requested_kg, unit, storage_type, start_date, end_date),
        )
        conn.commit()
        booking_row = dict(
            conn.execute("SELECT * FROM warehouse_bookings WHERE booking_code = ?", (booking_code,)).fetchone()
        )
    finally:
        conn.close()

    _log_access(user_id, "create_booking", warehouse_id=warehouse_id, details=booking_code)
    return _ok({"booking": booking_row}, 201)


@warehouse_bp.route("/api/agristore/bookings/<int:booking_id>", methods=["GET"])
def api_agristore_booking_detail(booking_id):
    """Retrieve a single booking if owned by the farmer or managed by an authorized operator."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        row = conn.execute(
            """
            SELECT b.*, w.name AS warehouse_name, z.name AS zone_name
            FROM warehouse_bookings b
            JOIN warehouses w ON w.id = b.warehouse_id
            LEFT JOIN warehouse_zones z ON z.id = b.zone_id
            WHERE b.id = ?
            """,
            (booking_id,),
        ).fetchone()
        if not row:
            return _err("Booking not found", 404)
        is_owner = int(row["farmer_user_id"]) == user_id
        is_op = _is_warehouse_operator(user_id, int(row["warehouse_id"]))
        if not is_owner and not is_op:
            return _err("Access denied to this booking", 403)
        return _ok({"booking": dict(row)})
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/bookings/<int:booking_id>/approve", methods=["POST"])
def api_agristore_booking_approve(booking_id):
    """Approve a pending booking transactionally, reserving capacity without increasing physical occupancy."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        b_row = conn.execute("SELECT * FROM warehouse_bookings WHERE id = ?", (booking_id,)).fetchone()
        if not b_row:
            return _err("Booking not found", 404)
        warehouse_id = int(b_row["warehouse_id"])
    finally:
        conn.close()

    actor_id, err = _require_operator(warehouse_id)
    if err:
        return err

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        _begin_tx(conn)
        b_row = conn.execute("SELECT * FROM warehouse_bookings WHERE id = ?", (booking_id,)).fetchone()
        if not b_row:
            conn.rollback()
            return _err("Booking not found", 404)
        if b_row["status"] != "pending":
            conn.rollback()
            return _err(f"Invalid status transition from '{b_row['status']}' to 'approved'", 409)

        zone_id = b_row["zone_id"]
        requested_kg = float(b_row["requested_kg"] or 0.0)
        cap = _get_capacity_row(conn, warehouse_id, zone_id)
        cap_info = _compute_capacity_dict(cap)
        if cap_info["total_capacity_kg"] > 0 and requested_kg > cap_info["available_capacity_kg"]:
            conn.rollback()
            return _err("Insufficient capacity to approve booking", 409)

        if cap:
            conn.execute(
                """
                UPDATE warehouse_capacity
                SET reserved_capacity_kg = COALESCE(reserved_capacity_kg, 0) + ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (requested_kg, cap["id"]),
            )
        conn.execute(
            """
            UPDATE warehouse_bookings
            SET status = 'approved', reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (actor_id, booking_id),
        )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM warehouse_bookings WHERE id = ?", (booking_id,)).fetchone())
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    _log_access(actor_id, "approve_booking", warehouse_id=warehouse_id, details=updated["booking_code"])
    return _ok({"booking": updated})


@warehouse_bp.route("/api/agristore/bookings/<int:booking_id>/reject", methods=["POST"])
def api_agristore_booking_reject(booking_id):
    """Reject a pending booking with a mandatory reason."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        b_row = conn.execute("SELECT * FROM warehouse_bookings WHERE id = ?", (booking_id,)).fetchone()
        if not b_row:
            return _err("Booking not found", 404)
        warehouse_id = int(b_row["warehouse_id"])
    finally:
        conn.close()

    actor_id, err = _require_operator(warehouse_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or data.get("rejection_reason") or "").strip()
    if not reason or len(reason) < 3:
        return _err("Rejection reason is required (at least 3 characters)", 400)

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        _begin_tx(conn)
        b_row = conn.execute("SELECT * FROM warehouse_bookings WHERE id = ?", (booking_id,)).fetchone()
        if b_row["status"] != "pending":
            conn.rollback()
            return _err(f"Invalid status transition from '{b_row['status']}' to 'rejected'", 409)

        conn.execute(
            """
            UPDATE warehouse_bookings
            SET status = 'rejected', rejection_reason = ?, reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (reason, actor_id, booking_id),
        )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM warehouse_bookings WHERE id = ?", (booking_id,)).fetchone())
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    _log_access(actor_id, "reject_booking", warehouse_id=warehouse_id, details=f"{updated['booking_code']}:{reason}")
    return _ok({"booking": updated})


# ------------------------------------------------------------------
# TASK 4: Product Intake, Weighing, Inspection & Storage Lot QR
# ------------------------------------------------------------------

@warehouse_bp.route("/api/agristore/bookings/<int:booking_id>/intake", methods=["POST"])
def api_agristore_booking_intake(booking_id):
    """Perform transactional product intake from an approved booking, creating lot, item, inspection, movement, and QR."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        b_row = conn.execute("SELECT * FROM warehouse_bookings WHERE id = ?", (booking_id,)).fetchone()
        if not b_row:
            return _err("Booking not found", 404)
        warehouse_id = int(b_row["warehouse_id"])
    finally:
        conn.close()

    actor_id, err = _require_operator(warehouse_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    commodity = (data.get("commodity") or b_row["commodity"] or "").strip()
    variety = (data.get("variety") or "").strip()
    unit = (data.get("unit") or b_row["unit"] or "kg").strip().lower()
    if unit not in VALID_BOOKING_UNITS:
        return _err(f"Invalid unit. Allowed: {', '.join(VALID_BOOKING_UNITS)}", 400)

    quality_grade = (data.get("quality_grade") or "Standard").strip()
    condition = (data.get("condition") or "good").strip()
    storage_location = (data.get("storage_location") or "").strip()
    remarks = (data.get("remarks") or "").strip()

    try:
        unit_bags = int(data.get("unit_bags") or 0)
    except (TypeError, ValueError):
        return _err("Invalid unit_bags", 400)
    if unit_bags < 0:
        return _err("unit_bags cannot be negative", 400)

    gross_weight = data.get("gross_weight_kg")
    tare_weight = data.get("tare_weight_kg")
    net_weight = data.get("net_weight_kg")
    quantity_raw = data.get("quantity_kg")

    try:
        gross_val = float(gross_weight) if gross_weight is not None and gross_weight != "" else None
        tare_val = float(tare_weight) if tare_weight is not None and tare_weight != "" else None
        net_val = float(net_weight) if net_weight is not None and net_weight != "" else None
        qty_val = float(quantity_raw) if quantity_raw is not None and quantity_raw != "" else None
    except (TypeError, ValueError):
        return _err("Invalid numeric weight or quantity", 400)

    if gross_val is not None or tare_val is not None:
        if gross_val is None or tare_val is None or gross_val <= 0 or tare_val < 0 or tare_val > gross_val:
            return _err("Valid gross_weight_kg and tare_weight_kg (0 <= tare <= gross) are required", 400)
        computed_net = round(gross_val - tare_val, 3)
        if net_val is None:
            net_val = computed_net
        elif abs(net_val - computed_net) > 0.05:
            return _err("net_weight_kg must equal gross_weight_kg - tare_weight_kg", 400)

    actual_kg = net_val if net_val is not None else qty_val
    if actual_kg is None or actual_kg <= 0 or not commodity:
        return _err("Commodity and positive quantity_kg or net_weight_kg are required", 400)

    moisture_val = data.get("moisture_pct")
    if moisture_val is not None and moisture_val != "":
        try:
            moisture_val = float(moisture_val)
        except (TypeError, ValueError):
            return _err("Invalid moisture_pct", 400)
        if moisture_val < 0 or moisture_val > 100:
            return _err("moisture_pct must be between 0 and 100", 400)
    else:
        moisture_val = None

    target_zone_id = data.get("zone_id", b_row["zone_id"])
    if target_zone_id is not None and target_zone_id != "":
        try:
            target_zone_id = int(target_zone_id)
        except (TypeError, ValueError):
            return _err("Invalid zone_id", 400)
    else:
        target_zone_id = None

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        _begin_tx(conn)
        b_row = conn.execute("SELECT * FROM warehouse_bookings WHERE id = ?", (booking_id,)).fetchone()
        if b_row["status"] != "approved":
            conn.rollback()
            return _err(f"Intake requires an 'approved' booking (current status: '{b_row['status']}')", 409)

        existing_lot = conn.execute("SELECT id FROM storage_lots WHERE booking_id = ?", (booking_id,)).fetchone()
        if existing_lot:
            conn.rollback()
            return _err("Intake already completed for this booking", 409)

        if target_zone_id is not None:
            z = conn.execute(
                "SELECT id FROM warehouse_zones WHERE id = ? AND warehouse_id = ? AND status = 'active'",
                (target_zone_id, warehouse_id),
            ).fetchone()
            if not z:
                conn.rollback()
                return _err("Active target zone not found in this warehouse", 404)

        # Simulate rollback hook for atomic testing if explicitly requested in test env? No, natural DB constraints handle rollback.
        cap = _get_capacity_row(conn, warehouse_id, target_zone_id)
        if cap:
            cap_info = _compute_capacity_dict(cap)
            # Release booking's reserved amount on the booking's original zone/warehouse cap
            orig_cap = _get_capacity_row(conn, warehouse_id, b_row["zone_id"])
            if orig_cap and orig_cap["id"] == cap["id"]:
                new_reserved = max(0.0, cap_info["reserved_capacity_kg"] - float(b_row["requested_kg"] or 0.0))
                new_used = cap_info["used_capacity_kg"] + actual_kg
                if cap_info["total_capacity_kg"] > 0 and (new_used + new_reserved) > cap_info["total_capacity_kg"]:
                    conn.rollback()
                    return _err("Intake exceeds total zone/warehouse capacity", 409)
                conn.execute(
                    """
                    UPDATE warehouse_capacity
                    SET used_capacity_kg = ?, reserved_capacity_kg = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (new_used, new_reserved, cap["id"]),
                )
            else:
                new_used = cap_info["used_capacity_kg"] + actual_kg
                if cap_info["total_capacity_kg"] > 0 and (new_used + cap_info["reserved_capacity_kg"]) > cap_info["total_capacity_kg"]:
                    conn.rollback()
                    return _err("Intake exceeds total target zone/warehouse capacity", 409)
                conn.execute(
                    "UPDATE warehouse_capacity SET used_capacity_kg = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (new_used, cap["id"]),
                )
                if orig_cap:
                    orig_res = float(orig_cap["reserved_capacity_kg"] or 0.0)
                    conn.execute(
                        "UPDATE warehouse_capacity SET reserved_capacity_kg = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (max(0.0, orig_res - float(b_row["requested_kg"] or 0.0)), orig_cap["id"]),
                    )

        farmer_id = int(b_row["farmer_user_id"])
        lot_code = f"LOT-{farmer_id}-{secrets.token_hex(4).upper()}"
        lot_qr_token = f"AGLOT-{secrets.token_urlsafe(24)}"
        wh_info = conn.execute("SELECT COALESCE(rate_per_kg_day, 0.05) AS rate_per_kg_day FROM warehouses WHERE id = ?", (warehouse_id,)).fetchone()
        agreed_rate = float(wh_info["rate_per_kg_day"] if wh_info else 0.05)

        conn.execute(
            """
            INSERT INTO storage_lots
            (lot_code, lot_qr_token, warehouse_id, zone_id, farmer_user_id, booking_id, storage_location, created_by, agreed_rate_per_kg_day, original_quantity_kg, remaining_quantity_kg, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'stored')
            """,
            (lot_code, lot_qr_token, warehouse_id, target_zone_id, farmer_id, booking_id, storage_location, actor_id, agreed_rate, actual_kg, actual_kg),
        )
        lot_row = dict(conn.execute("SELECT * FROM storage_lots WHERE lot_code = ?", (lot_code,)).fetchone())

        conn.execute(
            """
            INSERT INTO storage_items
            (lot_id, commodity, variety, quantity_kg, original_quantity_kg, unit, unit_bags, quality_grade, gross_weight_kg, tare_weight_kg, net_weight_kg)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (lot_row["id"], commodity, variety, actual_kg, actual_kg, unit, unit_bags, quality_grade, gross_val, tare_val, net_val),
        )
        conn.execute(
            """
            INSERT INTO storage_inspections
            (lot_id, inspector_user_id, moisture_pct, measured_weight_kg, grade_assigned, condition, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (lot_row["id"], actor_id, moisture_val, actual_kg, quality_grade, condition, remarks or "Initial intake inspection"),
        )
        conn.execute(
            """
            INSERT INTO storage_movements (lot_id, actor_user_id, movement_type, quantity_kg, notes)
            VALUES (?, ?, 'IN', ?, ?)
            """,
            (lot_row["id"], actor_id, actual_kg, f"Intake from booking {b_row['booking_code']}"),
        )
        conn.execute(
            "UPDATE warehouse_bookings SET status = 'completed', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (booking_id,),
        )
        intake_receipt = _issue_receipt(conn, lot_row["id"], "intake", actor_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    _log_access(actor_id, "booking_intake", warehouse_id=warehouse_id, details=f"{b_row['booking_code']}->{lot_code}")
    return _ok({"lot": lot_row, "booking_status": "completed", "receipt": intake_receipt}, 201)


def _get_authorized_lot(conn, lot_id, user_id):
    row = conn.execute(
        """
        SELECT l.*, w.name AS warehouse_name, w.district AS warehouse_district,
               z.name AS zone_name, z.zone_code,
               i.commodity, i.variety, i.quantity_kg, i.unit, i.unit_bags,
               i.quality_grade, i.gross_weight_kg, i.tare_weight_kg, i.net_weight_kg
        FROM storage_lots l
        JOIN warehouses w ON w.id = l.warehouse_id
        LEFT JOIN warehouse_zones z ON z.id = l.zone_id
        LEFT JOIN storage_items i ON i.lot_id = l.id
        WHERE l.id = ?
        """,
        (lot_id,),
    ).fetchone()
    if not row:
        return None, _err("Storage lot not found", 404)
    is_owner = int(row["farmer_user_id"]) == int(user_id)
    is_op = _is_warehouse_operator(user_id, int(row["warehouse_id"]))
    if not is_owner and not is_op:
        return None, _err("Access denied to this storage lot", 403)
    return dict(row), None


@warehouse_bp.route("/api/agristore/lots/<int:lot_id>", methods=["GET"])
def api_agristore_lot_detail(lot_id):
    """Retrieve storage lot details, inspections, and movements with RBAC."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        lot_dict, access_err = _get_authorized_lot(conn, lot_id, user_id)
        if access_err:
            return access_err
        inspections = conn.execute(
            "SELECT * FROM storage_inspections WHERE lot_id = ? ORDER BY id DESC",
            (lot_id,),
        ).fetchall()
        movements = conn.execute(
            "SELECT * FROM storage_movements WHERE lot_id = ? ORDER BY id DESC",
            (lot_id,),
        ).fetchall()
        return _ok({
            "lot": lot_dict,
            "inspections": [dict(r) for r in inspections],
            "movements": [dict(r) for r in movements],
        })
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/lots/<int:lot_id>/qr", methods=["GET"])
def api_agristore_lot_qr(lot_id):
    """Return non-sensitive Storage Lot QR metadata and verification URL."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        lot_dict, access_err = _get_authorized_lot(conn, lot_id, user_id)
        if access_err:
            return access_err
        token = lot_dict["lot_qr_token"]
        verify_url = f"{request.url_root.rstrip('/')}/api/agristore/lots/verify/{token}"
        return _ok({
            "lot_id": lot_dict["id"],
            "lot_code": lot_dict["lot_code"],
            "lot_qr_token": token,
            "verification_url": verify_url,
            "status": lot_dict["status"],
        })
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/lots/<int:lot_id>/qr/download", methods=["GET"])
def api_agristore_lot_qr_download(lot_id):
    """Download a scannable PNG QR code for the storage lot (contains no farmer PII)."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        lot_dict, access_err = _get_authorized_lot(conn, lot_id, user_id)
        if access_err:
            return access_err
        token = lot_dict["lot_qr_token"]
        verify_url = f"{request.url_root.rstrip('/')}/api/agristore/lots/verify/{token}"
        png_buf = _generate_lot_qr_png_bytes(verify_url)
        filename = f"agristore_lot_{lot_dict['lot_code']}.png"
        return send_file(
            png_buf,
            mimetype="image/png",
            as_attachment=True,
            download_name=filename,
        )
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/lots/verify/<path:lot_qr_token>", methods=["GET"])
def api_agristore_lot_verify(lot_qr_token):
    """Server-side Storage Lot QR verification without exposing farmer personal information."""
    user_id, err = _require_farmer()
    if err:
        return err

    token = (lot_qr_token or "").strip()
    if not token or not token.startswith("AGLOT-"):
        return _err("Invalid storage lot QR token", 400)

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        row = conn.execute(
            """
            SELECT l.id, l.lot_code, l.lot_qr_token, l.warehouse_id, l.zone_id, l.farmer_user_id,
                   l.status, l.intake_at, l.storage_location,
                   w.name AS warehouse_name, z.name AS zone_name,
                   i.commodity, i.variety, i.quantity_kg, i.unit, i.quality_grade
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            LEFT JOIN warehouse_zones z ON z.id = l.zone_id
            LEFT JOIN storage_items i ON i.lot_id = l.id
            WHERE l.lot_qr_token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            return _err("Storage lot QR not found", 404)

        is_owner = int(row["farmer_user_id"]) == user_id
        is_op = _is_warehouse_operator(user_id, int(row["warehouse_id"]))
        if not is_owner and not is_op:
            return _err("Access denied for this storage lot QR", 403)

        # Return strictly non-sensitive lot information (no phone, password, email, or payment info)
        safe_lot = {
            "lot_id": row["id"],
            "lot_code": row["lot_code"],
            "warehouse_id": row["warehouse_id"],
            "warehouse_name": row["warehouse_name"],
            "zone_name": row["zone_name"],
            "storage_location": row["storage_location"],
            "commodity": row["commodity"],
            "variety": row["variety"],
            "quantity_kg": row["quantity_kg"],
            "unit": row["unit"],
            "quality_grade": row["quality_grade"],
            "status": row["status"],
            "intake_at": row["intake_at"],
            "verified": True,
        }
        return _ok({"lot": safe_lot})
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/lots/<int:lot_id>/inspections", methods=["GET", "POST"])
def api_agristore_lot_inspections(lot_id):
    """List or record quality/moisture inspections for a storage lot."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        lot_row = conn.execute("SELECT * FROM storage_lots WHERE id = ?", (lot_id,)).fetchone()
        if not lot_row:
            return _err("Storage lot not found", 404)
        warehouse_id = int(lot_row["warehouse_id"])
    finally:
        conn.close()

    if request.method == "GET":
        user_id, err = _require_farmer()
        if err:
            return err
        if int(lot_row["farmer_user_id"]) != user_id and not _is_warehouse_operator(user_id, warehouse_id):
            return _err("Access denied", 403)
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            rows = conn.execute(
                "SELECT * FROM storage_inspections WHERE lot_id = ? ORDER BY id DESC",
                (lot_id,),
            ).fetchall()
            return _ok({"inspections": [dict(r) for r in rows]})
        finally:
            conn.close()

    actor_id, err = _require_operator(warehouse_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    moisture_val = data.get("moisture_pct")
    if moisture_val is not None and moisture_val != "":
        try:
            moisture_val = float(moisture_val)
        except (TypeError, ValueError):
            return _err("Invalid moisture_pct", 400)
        if moisture_val < 0 or moisture_val > 100:
            return _err("moisture_pct must be between 0 and 100", 400)
    else:
        moisture_val = None

    measured_weight = data.get("measured_weight_kg")
    if measured_weight is not None and measured_weight != "":
        try:
            measured_weight = float(measured_weight)
        except (TypeError, ValueError):
            return _err("Invalid measured_weight_kg", 400)
        if measured_weight <= 0:
            return _err("measured_weight_kg must be positive", 400)
    else:
        measured_weight = None

    grade_assigned = (data.get("grade_assigned") or "Standard").strip()
    condition = (data.get("condition") or "good").strip()
    remarks = (data.get("remarks") or "").strip()

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        conn.execute(
            """
            INSERT INTO storage_inspections
            (lot_id, inspector_user_id, moisture_pct, measured_weight_kg, grade_assigned, condition, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (lot_id, actor_id, moisture_val, measured_weight, grade_assigned, condition, remarks),
        )
        conn.commit()
        insp = dict(
            conn.execute("SELECT * FROM storage_inspections WHERE lot_id = ? ORDER BY id DESC LIMIT 1", (lot_id,)).fetchone()
        )
    finally:
        conn.close()

    _log_access(actor_id, "record_inspection", warehouse_id=warehouse_id, details=f"lot:{lot_id}")
    return _ok({"inspection": insp}, 201)


@warehouse_bp.route("/api/agristore/lots/<int:lot_id>/movements", methods=["GET"])
def api_agristore_lot_movements(lot_id):
    """List movement history for a storage lot."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        lot_dict, access_err = _get_authorized_lot(conn, lot_id, user_id)
        if access_err:
            return access_err
        rows = conn.execute(
            "SELECT * FROM storage_movements WHERE lot_id = ? ORDER BY id DESC",
            (lot_id,),
        ).fetchall()
        return _ok({"movements": [dict(r) for r in rows]})
    finally:
        conn.close()


# ------------------------------------------------------------------
# DAY 3 TASK 1: Product Withdrawal & Release Workflow
# ------------------------------------------------------------------

def _lot_remaining_kg(conn, lot_row):
    if lot_row.get("remaining_quantity_kg") is not None:
        return float(lot_row["remaining_quantity_kg"])
    if lot_row.get("status") == "released":
        return 0.0
    item = conn.execute("SELECT quantity_kg FROM storage_items WHERE lot_id = ? LIMIT 1", (lot_row["id"],)).fetchone()
    return float(item["quantity_kg"] if item else 0.0)


@warehouse_bp.route("/api/agristore/lots/<int:lot_id>/withdrawals", methods=["POST"])
def api_agristore_lot_withdrawal_request(lot_id):
    """Farmer requests partial or full withdrawal of their own stored lot."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    data = request.get_json(silent=True) or {}
    try:
        requested_kg = float(data.get("requested_kg") or 0)
    except (TypeError, ValueError):
        return _err("Valid positive requested_kg is required", 400)
    if requested_kg <= 0:
        return _err("requested_kg must be positive", 400)
    notes = (data.get("notes") or "").strip()

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        lot_row = conn.execute("SELECT * FROM storage_lots WHERE id = ?", (lot_id,)).fetchone()
        if not lot_row:
            return _err("Storage lot not found", 404)
        lot_d = dict(lot_row)
        if int(lot_d["farmer_user_id"]) != user_id:
            return _err("Access denied: you can only withdraw your own storage lots", 403)
        if lot_d["status"] == "released":
            return _err("Storage lot is already fully released", 409)

        rem_kg = _lot_remaining_kg(conn, lot_d)
        if rem_kg <= 0:
            return _err("No remaining quantity available for withdrawal", 409)

        pending_sum = conn.execute(
            "SELECT COALESCE(SUM(requested_kg), 0) AS s FROM storage_withdrawals WHERE lot_id = ? AND status = 'pending'",
            (lot_id,),
        ).fetchone()["s"]
        if (float(pending_sum or 0.0) + requested_kg) > (rem_kg + 1e-6):
            return _err(f"Requested quantity exceeds available remaining quantity ({rem_kg} kg)", 409)

        wd_type = "full" if abs(requested_kg - rem_kg) <= 1e-6 else "partial"
        wd_code = f"WD-{user_id}-{secrets.token_hex(4).upper()}"
        conn.execute(
            """
            INSERT INTO storage_withdrawals
            (withdrawal_code, lot_id, warehouse_id, farmer_user_id, requested_kg, withdrawal_type, status, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, CURRENT_TIMESTAMP)
            """,
            (wd_code, lot_id, int(lot_d["warehouse_id"]), user_id, requested_kg, wd_type, notes),
        )
        conn.commit()
        wd_row = dict(conn.execute("SELECT * FROM storage_withdrawals WHERE withdrawal_code = ?", (wd_code,)).fetchone())
    finally:
        conn.close()

    _log_access(user_id, "request_withdrawal", warehouse_id=int(lot_d["warehouse_id"]), details=f"{wd_code}:{requested_kg}kg")
    return _ok({"withdrawal": wd_row}, 201)


@warehouse_bp.route("/api/agristore/withdrawals", methods=["GET"])
def api_agristore_withdrawals_list():
    """List withdrawal requests for farmer or authorized warehouse operator."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    scope = (request.args.get("scope") or "farmer").strip().lower()
    status_filter = (request.args.get("status") or "").strip().lower()

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        if scope == "operator":
            if session.get("is_admin"):
                sql = """
                    SELECT wd.*, l.lot_code, w.name AS warehouse_name, u.username AS farmer_username, i.commodity
                    FROM storage_withdrawals wd
                    JOIN storage_lots l ON l.id = wd.lot_id
                    JOIN warehouses w ON w.id = wd.warehouse_id
                    JOIN users u ON u.id = wd.farmer_user_id
                    LEFT JOIN storage_items i ON i.lot_id = l.id
                    WHERE 1=1
                """
                params = []
            else:
                if not _is_warehouse_operator(user_id):
                    return _err("Warehouse operator authorization required", 403)
                sql = """
                    SELECT wd.*, l.lot_code, w.name AS warehouse_name, u.username AS farmer_username, i.commodity
                    FROM storage_withdrawals wd
                    JOIN storage_lots l ON l.id = wd.lot_id
                    JOIN warehouses w ON w.id = wd.warehouse_id
                    JOIN users u ON u.id = wd.farmer_user_id
                    LEFT JOIN storage_items i ON i.lot_id = l.id
                    JOIN warehouse_staff s ON s.warehouse_id = wd.warehouse_id
                    WHERE s.user_id = ? AND s.status = 'active'
                """
                params = [user_id]
        else:
            sql = """
                SELECT wd.*, l.lot_code, w.name AS warehouse_name, i.commodity
                FROM storage_withdrawals wd
                JOIN storage_lots l ON l.id = wd.lot_id
                JOIN warehouses w ON w.id = wd.warehouse_id
                LEFT JOIN storage_items i ON i.lot_id = l.id
                WHERE wd.farmer_user_id = ?
            """
            params = [user_id]

        if status_filter:
            sql += " AND wd.status = ?"
            params.append(status_filter)
        sql += " ORDER BY wd.id DESC"
        rows = conn.execute(sql, tuple(params)).fetchall()
        return _ok({"withdrawals": [dict(r) for r in rows]})
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/withdrawals/<int:withdrawal_id>", methods=["GET"])
def api_agristore_withdrawal_detail(withdrawal_id):
    """Retrieve a single withdrawal request with RBAC."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        row = conn.execute(
            """
            SELECT wd.*, l.lot_code, w.name AS warehouse_name, i.commodity
            FROM storage_withdrawals wd
            JOIN storage_lots l ON l.id = wd.lot_id
            JOIN warehouses w ON w.id = wd.warehouse_id
            LEFT JOIN storage_items i ON i.lot_id = l.id
            WHERE wd.id = ?
            """,
            (withdrawal_id,),
        ).fetchone()
        if not row:
            return _err("Withdrawal request not found", 404)
        if int(row["farmer_user_id"]) != user_id and not _is_warehouse_operator(user_id, int(row["warehouse_id"])):
            return _err("Access denied to this withdrawal request", 403)
        return _ok({"withdrawal": dict(row)})
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/withdrawals/<int:withdrawal_id>/approve", methods=["POST"])
def api_agristore_withdrawal_approve(withdrawal_id):
    """Approve & release a withdrawal transactionally: update lot, item, capacity, OUT movement, finalized charge & PDF receipt."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wd = conn.execute("SELECT * FROM storage_withdrawals WHERE id = ?", (withdrawal_id,)).fetchone()
        if not wd:
            return _err("Withdrawal request not found", 404)
        warehouse_id = int(wd["warehouse_id"])
    finally:
        conn.close()

    actor_id, err = _require_operator(warehouse_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    released_raw = data.get("released_kg")
    if released_raw is not None and released_raw != "":
        try:
            released_kg = float(released_raw)
        except (TypeError, ValueError):
            return _err("Invalid released_kg", 400)
    else:
        released_kg = float(wd["requested_kg"] or 0.0)
    if released_kg <= 0:
        return _err("released_kg must be positive", 400)

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        _begin_tx(conn)
        wd_row = conn.execute("SELECT * FROM storage_withdrawals WHERE id = ?", (withdrawal_id,)).fetchone()
        if wd_row["status"] != "pending":
            conn.rollback()
            return _err(f"Invalid status transition from '{wd_row['status']}' to 'completed'", 409)

        lot_id = int(wd_row["lot_id"])
        lot_row = dict(conn.execute("SELECT * FROM storage_lots WHERE id = ?", (lot_id,)).fetchone())
        if lot_row["status"] == "released":
            conn.rollback()
            return _err("Lot is already fully released", 409)

        rem_kg = _lot_remaining_kg(conn, lot_row)
        if released_kg > (rem_kg + 1e-6):
            conn.rollback()
            return _err(f"Cannot release {released_kg} kg; only {rem_kg} kg remaining", 409)

        new_remaining = round(max(0.0, rem_kg - released_kg), 3)
        is_full = new_remaining <= 0.001
        if is_full:
            new_remaining = 0.0
            new_lot_status = "released"
            actual_wd_type = "full"
            receipt_type = "final_withdrawal"
        else:
            new_lot_status = "partially_released"
            actual_wd_type = "partial"
            receipt_type = "partial_withdrawal"

        orig_qty = float(
            lot_row.get("original_quantity_kg")
            if lot_row.get("original_quantity_kg") is not None
            else rem_kg
        )

        # Preserve original_quantity_kg, update remaining_quantity_kg & status; stop timer ONLY on full release
        if is_full:
            conn.execute(
                """
                UPDATE storage_lots
                SET original_quantity_kg = ?, remaining_quantity_kg = 0, status = 'released', released_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (orig_qty, lot_id),
            )
        else:
            conn.execute(
                """
                UPDATE storage_lots
                SET original_quantity_kg = ?, remaining_quantity_kg = ?, status = 'partially_released'
                WHERE id = ?
                """,
                (orig_qty, new_remaining, lot_id),
            )

        conn.execute(
            """
            UPDATE storage_items
            SET quantity_kg = ?, original_quantity_kg = COALESCE(original_quantity_kg, ?)
            WHERE lot_id = ?
            """,
            (new_remaining, orig_qty, lot_id),
        )

        # Record OUT movement
        conn.execute(
            """
            INSERT INTO storage_movements (lot_id, actor_user_id, movement_type, quantity_kg, notes)
            VALUES (?, ?, 'OUT', ?, ?)
            """,
            (lot_id, actor_id, released_kg, f"{actual_wd_type.title()} release via {wd_row['withdrawal_code']}"),
        )

        # Decrease used_capacity_kg safely without going negative
        cap = _get_capacity_row(conn, warehouse_id, lot_row.get("zone_id"))
        if cap:
            cur_used = float(cap["used_capacity_kg"] or 0.0)
            conn.execute(
                "UPDATE warehouse_capacity SET used_capacity_kg = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (round(max(0.0, cur_used - released_kg), 3), cap["id"]),
            )

        # Finalize storage charge ONLY for released_kg (prevents double billing)
        wh_row = conn.execute(
            "SELECT COALESCE(rate_per_kg_day, 0.05) AS rate_per_kg_day, COALESCE(tax_rate_pct, 0) AS tax_rate_pct FROM warehouses WHERE id = ?",
            (warehouse_id,),
        ).fetchone()
        agreed_rate = float(lot_row.get("agreed_rate_per_kg_day") or (wh_row["rate_per_kg_day"] if wh_row else 0.05))
        tax_rate = float(wh_row["tax_rate_pct"] if wh_row else 0.0)
        bill_days = _compute_billable_days(lot_row.get("intake_at"))
        base_amt = round(released_kg * agreed_rate * bill_days, 2)
        tax_amt = round(base_amt * (tax_rate / 100.0), 2) if tax_rate > 0 else 0.0
        tot_amt = round(base_amt + tax_amt, 2)

        conn.execute(
            """
            INSERT INTO storage_charges
            (lot_id, farmer_user_id, withdrawal_id, charge_type, billable_quantity_kg, rate_per_kg_day, days_billed, amount_inr, tax_rate_pct, tax_amount_inr, total_amount_inr, period_start, period_end, status)
            VALUES (?, ?, ?, 'finalized', ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, 'unpaid')
            """,
            (
                lot_id,
                int(wd_row["farmer_user_id"]),
                withdrawal_id,
                released_kg,
                agreed_rate,
                bill_days,
                base_amt,
                tax_rate,
                tax_amt,
                tot_amt,
                lot_row.get("intake_at"),
            ),
        )
        charge_row = dict(
            conn.execute("SELECT * FROM storage_charges WHERE withdrawal_id = ? ORDER BY id DESC LIMIT 1", (withdrawal_id,)).fetchone()
        )

        conn.execute(
            """
            UPDATE storage_withdrawals
            SET status = 'completed', released_kg = ?, withdrawal_type = ?, reviewed_by = ?,
                reviewed_at = CURRENT_TIMESTAMP, released_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (released_kg, actual_wd_type, actor_id, withdrawal_id),
        )

        receipt_row = _issue_receipt(
            conn,
            lot_id,
            receipt_type,
            actor_id,
            withdrawal_id=withdrawal_id,
            charge_id=charge_row["id"],
            extra={"this_release_kg": released_kg, "this_charge_inr": tot_amt},
        )
        conn.commit()
        updated_wd = dict(conn.execute("SELECT * FROM storage_withdrawals WHERE id = ?", (withdrawal_id,)).fetchone())
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    _log_access(actor_id, "approve_withdrawal", warehouse_id=warehouse_id, details=f"{updated_wd['withdrawal_code']}:{released_kg}kg")
    return _ok({
        "withdrawal": updated_wd,
        "lot_status": new_lot_status,
        "remaining_quantity_kg": new_remaining,
        "charge": charge_row,
        "receipt": receipt_row,
    })


@warehouse_bp.route("/api/agristore/withdrawals/<int:withdrawal_id>/reject", methods=["POST"])
def api_agristore_withdrawal_reject(withdrawal_id):
    """Reject a pending withdrawal request with a mandatory reason."""
    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wd = conn.execute("SELECT * FROM storage_withdrawals WHERE id = ?", (withdrawal_id,)).fetchone()
        if not wd:
            return _err("Withdrawal request not found", 404)
        warehouse_id = int(wd["warehouse_id"])
    finally:
        conn.close()

    actor_id, err = _require_operator(warehouse_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or data.get("rejection_reason") or "").strip()
    if not reason or len(reason) < 3:
        return _err("Rejection reason is required (at least 3 characters)", 400)

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        _begin_tx(conn)
        wd = conn.execute("SELECT * FROM storage_withdrawals WHERE id = ?", (withdrawal_id,)).fetchone()
        if wd["status"] != "pending":
            conn.rollback()
            return _err(f"Invalid status transition from '{wd['status']}' to 'rejected'", 409)
        conn.execute(
            """
            UPDATE storage_withdrawals
            SET status = 'rejected', rejection_reason = ?, reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (reason, actor_id, withdrawal_id),
        )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM storage_withdrawals WHERE id = ?", (withdrawal_id,)).fetchone())
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    _log_access(actor_id, "reject_withdrawal", warehouse_id=warehouse_id, details=f"{updated['withdrawal_code']}:{reason}")
    return _ok({"withdrawal": updated})


# ------------------------------------------------------------------
# DAY 3 TASK 2 & 3: Billing & Payments
# ------------------------------------------------------------------

@warehouse_bp.route("/api/agristore/lots/<int:lot_id>/billing", methods=["GET"])
def api_agristore_lot_billing(lot_id):
    """Return itemized finalized + accrued charges, payments, and outstanding balance for a lot."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        summary = _get_lot_billing_summary(conn, lot_id)
        if not summary:
            return _err("Storage lot not found", 404)
        if summary["farmer_user_id"] != user_id and not _is_warehouse_operator(user_id, summary["warehouse_id"]):
            return _err("Access denied to this lot's billing", 403)
        return _ok({"billing": summary})
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/payments", methods=["GET", "POST"])
def api_agristore_payments():
    """List payments (farmer/operator) or record a verified manual payment (operator/admin only)."""
    init_warehouse_db()

    if request.method == "GET":
        user_id, err = _require_farmer()
        if err:
            return err
        scope = (request.args.get("scope") or "farmer").strip().lower()
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            if scope == "operator":
                if session.get("is_admin"):
                    rows = conn.execute(
                        """
                        SELECT p.*, l.lot_code, w.name AS warehouse_name, u.username AS farmer_username
                        FROM storage_payments p
                        LEFT JOIN storage_lots l ON l.id = p.lot_id
                        LEFT JOIN warehouses w ON w.id = l.warehouse_id
                        JOIN users u ON u.id = p.farmer_user_id
                        ORDER BY p.id DESC
                        """
                    ).fetchall()
                else:
                    if not _is_warehouse_operator(user_id):
                        return _err("Warehouse operator authorization required", 403)
                    rows = conn.execute(
                        """
                        SELECT p.*, l.lot_code, w.name AS warehouse_name, u.username AS farmer_username
                        FROM storage_payments p
                        JOIN storage_lots l ON l.id = p.lot_id
                        JOIN warehouses w ON w.id = l.warehouse_id
                        JOIN users u ON u.id = p.farmer_user_id
                        JOIN warehouse_staff s ON s.warehouse_id = l.warehouse_id
                        WHERE s.user_id = ? AND s.status = 'active'
                        ORDER BY p.id DESC
                        """,
                        (user_id,),
                    ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT p.*, l.lot_code, w.name AS warehouse_name
                    FROM storage_payments p
                    LEFT JOIN storage_lots l ON l.id = p.lot_id
                    LEFT JOIN warehouses w ON w.id = l.warehouse_id
                    WHERE p.farmer_user_id = ?
                    ORDER BY p.id DESC
                    """,
                    (user_id,),
                ).fetchall()
            return _ok({"payments": [dict(r) for r in rows]})
        finally:
            conn.close()

    # POST: Operator / Admin records a verified payment
    data = request.get_json(silent=True) or {}
    try:
        lot_id = int(data.get("lot_id"))
        amount_inr = float(data.get("amount_inr") or 0)
    except (TypeError, ValueError):
        return _err("Valid lot_id and positive amount_inr are required", 400)
    if amount_inr <= 0:
        return _err("amount_inr must be positive", 400)

    payment_mode = (data.get("payment_mode") or "upi").strip().lower()
    if payment_mode not in VALID_PAYMENT_MODES:
        return _err(f"Invalid payment_mode. Allowed: {', '.join(VALID_PAYMENT_MODES)}", 400)
    status = (data.get("status") or "successful").strip().lower()
    if status not in VALID_PAYMENT_STATUSES:
        return _err(f"Invalid status. Allowed: {', '.join(VALID_PAYMENT_STATUSES)}", 400)
    payment_ref = (data.get("payment_ref") or "").strip()
    if not payment_ref or len(payment_ref) < 3:
        return _err("Unique payment_ref transaction reference is required", 400)
    notes = (data.get("notes") or "").strip()
    charge_id = data.get("charge_id")

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        lot_row = conn.execute("SELECT * FROM storage_lots WHERE id = ?", (lot_id,)).fetchone()
        if not lot_row:
            return _err("Storage lot not found", 404)
        warehouse_id = int(lot_row["warehouse_id"])
    finally:
        conn.close()

    actor_id, err = _require_operator(warehouse_id)
    if err:
        return err

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        _begin_tx(conn)
        dup = conn.execute("SELECT id FROM storage_payments WHERE payment_ref = ?", (payment_ref,)).fetchone()
        if dup:
            conn.rollback()
            return _err("Duplicate payment_ref detected", 409)

        summary = _get_lot_billing_summary(conn, lot_id)
        if status == "successful" and amount_inr > (summary["outstanding_inr"] + 0.01):
            conn.rollback()
            return _err(f"Payment amount (INR {amount_inr}) exceeds outstanding balance (INR {summary['outstanding_inr']})", 409)

        if charge_id is None:
            unpaid_c = conn.execute(
                "SELECT id FROM storage_charges WHERE lot_id = ? AND status != 'paid' ORDER BY id ASC LIMIT 1",
                (lot_id,),
            ).fetchone()
            if unpaid_c:
                charge_id = int(unpaid_c["id"])
            else:
                # Create an accrued-settlement charge snapshot if paying before release
                conn.execute(
                    """
                    INSERT INTO storage_charges
                    (lot_id, farmer_user_id, charge_type, billable_quantity_kg, rate_per_kg_day, days_billed, amount_inr, total_amount_inr, period_start, period_end, status)
                    VALUES (?, ?, 'billing_snapshot', ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, 'unpaid')
                    """,
                    (
                        lot_id,
                        summary["farmer_user_id"],
                        summary["remaining_quantity_kg"],
                        summary["agreed_rate_per_kg_day"],
                        summary["elapsed_days"],
                        summary["accrued_remaining_inr"],
                        summary["accrued_remaining_inr"],
                        lot_row["intake_at"],
                    ),
                )
                charge_id = int(
                    conn.execute("SELECT id FROM storage_charges WHERE lot_id = ? ORDER BY id DESC LIMIT 1", (lot_id,)).fetchone()["id"]
                )

        conn.execute(
            """
            INSERT INTO storage_payments
            (charge_id, lot_id, farmer_user_id, amount_inr, payment_ref, payment_mode, status, recorded_by, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (int(charge_id), lot_id, summary["farmer_user_id"], round(amount_inr, 2), payment_ref, payment_mode, status, actor_id, notes),
        )
        pay_row = dict(conn.execute("SELECT * FROM storage_payments WHERE payment_ref = ?", (payment_ref,)).fetchone())

        receipt_row = None
        if status == "successful":
            updated_summary = _get_lot_billing_summary(conn, lot_id)
            if updated_summary["outstanding_inr"] <= 0.009:
                conn.execute("UPDATE storage_charges SET status = 'paid' WHERE lot_id = ?", (lot_id,))
            receipt_row = _issue_receipt(
                conn,
                lot_id,
                "payment",
                actor_id,
                payment_id=pay_row["id"],
                charge_id=int(charge_id),
                extra={"payment_ref": payment_ref, "payment_amount_inr": round(amount_inr, 2), "payment_mode": payment_mode},
            )
        conn.commit()
        updated_summary = _get_lot_billing_summary(conn, lot_id)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    _log_access(actor_id, "record_payment", warehouse_id=warehouse_id, details=f"{payment_ref}:INR{amount_inr}")
    return _ok({"payment": pay_row, "billing": updated_summary, "receipt": receipt_row}, 201)


@warehouse_bp.route("/api/agristore/payments/<int:payment_id>", methods=["GET"])
def api_agristore_payment_detail(payment_id):
    """Retrieve a single payment record with RBAC."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        row = conn.execute(
            """
            SELECT p.*, l.warehouse_id, l.lot_code
            FROM storage_payments p
            JOIN storage_lots l ON l.id = p.lot_id
            WHERE p.id = ?
            """,
            (payment_id,),
        ).fetchone()
        if not row:
            return _err("Payment not found", 404)
        if int(row["farmer_user_id"]) != user_id and not _is_warehouse_operator(user_id, int(row["warehouse_id"])):
            return _err("Access denied to this payment record", 403)
        return _ok({"payment": dict(row)})
    finally:
        conn.close()


# ------------------------------------------------------------------
# DAY 3 TASK 4: Digital PDF Receipts
# ------------------------------------------------------------------

@warehouse_bp.route("/api/agristore/receipts", methods=["GET"])
def api_agristore_receipts_list():
    """List immutable receipts for the authenticated farmer or authorized operator."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    scope = (request.args.get("scope") or "farmer").strip().lower()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        if scope == "operator":
            if session.get("is_admin"):
                rows = conn.execute(
                    """
                    SELECT r.*, l.lot_code, w.name AS warehouse_name
                    FROM storage_receipts r
                    JOIN storage_lots l ON l.id = r.lot_id
                    JOIN warehouses w ON w.id = l.warehouse_id
                    ORDER BY r.id DESC
                    """
                ).fetchall()
            else:
                if not _is_warehouse_operator(user_id):
                    return _err("Warehouse operator authorization required", 403)
                rows = conn.execute(
                    """
                    SELECT r.*, l.lot_code, w.name AS warehouse_name
                    FROM storage_receipts r
                    JOIN storage_lots l ON l.id = r.lot_id
                    JOIN warehouses w ON w.id = l.warehouse_id
                    JOIN warehouse_staff s ON s.warehouse_id = l.warehouse_id
                    WHERE s.user_id = ? AND s.status = 'active'
                    ORDER BY r.id DESC
                    """,
                    (user_id,),
                ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT r.*, l.lot_code, w.name AS warehouse_name
                FROM storage_receipts r
                JOIN storage_lots l ON l.id = r.lot_id
                JOIN warehouses w ON w.id = l.warehouse_id
                WHERE r.farmer_user_id = ?
                ORDER BY r.id DESC
                """,
                (user_id,),
            ).fetchall()
        return _ok({"receipts": [dict(r) for r in rows]})
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/receipts/<int:receipt_id>/download", methods=["GET"])
def api_agristore_receipt_download(receipt_id):
    """Download an immutable PDF receipt with strict farmer/operator RBAC."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        row = conn.execute(
            """
            SELECT r.*, l.warehouse_id
            FROM storage_receipts r
            JOIN storage_lots l ON l.id = r.lot_id
            WHERE r.id = ?
            """,
            (receipt_id,),
        ).fetchone()
        if not row:
            return _err("Receipt not found", 404)
        if int(row["farmer_user_id"]) != user_id and not _is_warehouse_operator(user_id, int(row["warehouse_id"])):
            return _err("Access denied to this receipt", 403)
        pdf_buf = _build_receipt_pdf_bytes(dict(row))
        filename = f"agristore_receipt_{row['receipt_no']}.pdf"
        return send_file(
            pdf_buf,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=filename,
        )
    finally:
        conn.close()
