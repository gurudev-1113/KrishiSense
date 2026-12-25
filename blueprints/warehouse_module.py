"""
KrishiSense - AgriStore Agricultural Warehouse Management Blueprint (Day 1 Foundation)
====================================================================================
Independent modular Blueprint integrated with KrishiSense's existing `db.py`
connection pool and session-based authentication / RBAC.

Supports:
- Safe non-destructive 16-table schema initialization (`init_warehouse_db`)
- Farmer, Warehouse Operator, and Admin authorization helpers
- Consistent JSON API response format (`{success, data, error}`)
- Strict input validation and audit logging (`warehouse_access_logs`)
- Separate storage lot QR tokens (completely isolated from farmer identity QR)
"""

import secrets
from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from db import get_connection

warehouse_bp = Blueprint("warehouse_bp", __name__)

USER_DB_PATH = "users.db"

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
            "CREATE INDEX IF NOT EXISTS idx_lots_farmer ON storage_lots(farmer_user_id)",
            "CREATE INDEX IF NOT EXISTS idx_lots_qr ON storage_lots(lot_qr_token)",
            "CREATE INDEX IF NOT EXISTS idx_charges_farmer ON storage_charges(farmer_user_id)",
            "CREATE INDEX IF NOT EXISTS idx_access_user ON warehouse_access_logs(user_id)",
        ]
        for stmt in statements:
            cursor.execute(stmt)
        conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------------------
# Authorization & Audit Helpers
# ------------------------------------------------------------------

def _require_farmer():
    uid = session.get("user_id")
    if not uid:
        return None, _err("Authentication required", 401)
    return int(uid), None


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
    user_id = int(session["user_id"])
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
            SELECT l.id, l.lot_code, l.status, l.intake_at, w.name AS warehouse_name,
                   i.commodity, i.variety, i.quantity_kg, i.quality_grade
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            LEFT JOIN storage_items i ON i.lot_id = l.id
            WHERE l.farmer_user_id = ?
            ORDER BY l.id DESC
            """,
            (user_id,),
        ).fetchall()
        lots = [dict(r) for r in lot_rows]
    finally:
        conn.close()

    total_stock_kg = round(sum(float(l.get("quantity_kg") or 0) for l in lots), 2)
    return render_template(
        "agristore.html",
        username=username,
        user_id=user_id,
        qr_info=qr_info,
        warehouses=warehouses,
        lots=lots,
        total_stock_kg=total_stock_kg,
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
    """List or register a warehouse for the authenticated user."""
    user_id, err = _require_farmer()
    if err:
        return err

    init_warehouse_db()

    if request.method == "GET":
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            rows = conn.execute(
                """
                SELECT w.*, COALESCE(c.total_capacity_kg, 0) AS capacity_kg,
                       COALESCE(c.used_capacity_kg, 0) AS used_capacity_kg
                FROM warehouses w
                LEFT JOIN warehouse_capacity c ON c.warehouse_id = w.id AND c.zone_id IS NULL
                WHERE w.owner_user_id = ?
                ORDER BY w.id DESC
                """,
                (user_id,),
            ).fetchall()
            return _ok({"warehouses": [dict(r) for r in rows]})
        finally:
            conn.close()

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

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh = conn.execute(
            "SELECT id FROM warehouses WHERE id = ? AND owner_user_id = ?",
            (warehouse_id, user_id),
        ).fetchone()
        if not wh:
            return _err("Warehouse not found", 404)

        lot_code = f"LOT-{user_id}-{secrets.token_hex(4).upper()}"
        lot_qr_token = f"AGLOT-{secrets.token_urlsafe(24)}"
        conn.execute(
            """
            INSERT INTO storage_lots (lot_code, lot_qr_token, warehouse_id, farmer_user_id, status)
            VALUES (?, ?, ?, ?, 'stored')
            """,
            (lot_code, lot_qr_token, warehouse_id, user_id),
        )
        conn.commit()
        lot_row = dict(
            conn.execute("SELECT * FROM storage_lots WHERE lot_code = ?", (lot_code,)).fetchone()
        )
        conn.execute(
            """
            INSERT INTO storage_items (lot_id, commodity, variety, quantity_kg, quality_grade)
            VALUES (?, ?, ?, ?, ?)
            """,
            (lot_row["id"], commodity, variety, quantity_kg, quality_grade),
        )
        conn.execute(
            """
            INSERT INTO storage_movements (lot_id, actor_user_id, movement_type, quantity_kg, notes)
            VALUES (?, ?, 'IN', ?, 'Initial lot intake')
            """,
            (lot_row["id"], user_id, quantity_kg),
        )
        conn.execute(
            "UPDATE warehouse_capacity SET used_capacity_kg = used_capacity_kg + ? WHERE warehouse_id = ? AND zone_id IS NULL",
            (quantity_kg, warehouse_id),
        )
        conn.commit()
        lot_row["commodity"] = commodity
        lot_row["quantity_kg"] = quantity_kg
    finally:
        conn.close()

    _log_access(user_id, "intake_lot", warehouse_id=warehouse_id, details=lot_code)
    return _ok({"lot": lot_row}, 201)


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


@warehouse_bp.route("/api/agristore/admin/overview", methods=["GET"])
def api_agristore_admin_overview():
    """Admin-only AgriStore system overview (RBAC-protected)."""
    user_id, err = _require_admin()
    if err:
        return err

    init_warehouse_db()
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh_total = conn.execute("SELECT COUNT(*) AS cnt FROM warehouses").fetchone()["cnt"]
        lot_total = conn.execute("SELECT COUNT(*) AS cnt FROM storage_lots").fetchone()["cnt"]
        return _ok({"admin_user_id": user_id, "total_warehouses": int(wh_total or 0), "total_lots": int(lot_total or 0)})
    finally:
        conn.close()
