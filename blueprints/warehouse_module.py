"""
KrishiSense - AgriStore & Warehouse Management Blueprint (Foundation)
====================================================================
Provides:
- Non-destructive SQLite3 / PostgreSQL schema migration (`agristore_warehouses`,
  `agristore_lots`, `agristore_stock_movements`)
- Authenticated AgriStore landing page (`/agristore`) for farmers
- Foundation APIs (`/api/agristore/health`, `/api/agristore/warehouses`, `/api/agristore/lots`)
"""

import secrets
from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from db import get_connection

warehouse_bp = Blueprint("warehouse_bp", __name__)

USER_DB_PATH = "users.db"


def init_warehouse_db():
    """Safely create AgriStore foundation tables without altering existing tables or records."""
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS agristore_warehouses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                district TEXT NOT NULL DEFAULT 'Dakshina Kannada',
                capacity_kg REAL NOT NULL DEFAULT 0,
                storage_type TEXT NOT NULL DEFAULT 'ambient',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (owner_user_id) REFERENCES users(id)
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS agristore_lots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                warehouse_id INTEGER NOT NULL,
                owner_user_id INTEGER NOT NULL,
                commodity TEXT NOT NULL,
                variety TEXT,
                lot_code TEXT UNIQUE NOT NULL,
                quantity_kg REAL NOT NULL DEFAULT 0,
                quality_grade TEXT NOT NULL DEFAULT 'Standard',
                qr_token_ref TEXT,
                status TEXT NOT NULL DEFAULT 'stored',
                stored_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (warehouse_id) REFERENCES agristore_warehouses(id),
                FOREIGN KEY (owner_user_id) REFERENCES users(id)
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS agristore_stock_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lot_id INTEGER NOT NULL,
                actor_user_id INTEGER NOT NULL,
                movement_type TEXT NOT NULL,
                quantity_kg REAL NOT NULL,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (lot_id) REFERENCES agristore_lots(id),
                FOREIGN KEY (actor_user_id) REFERENCES users(id)
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_agristore_wh_owner ON agristore_warehouses(owner_user_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_agristore_lot_owner ON agristore_lots(owner_user_id)"
        )
        conn.commit()
    finally:
        conn.close()


@warehouse_bp.route("/agristore", methods=["GET"])
def agristore_landing():
    """AgriStore landing page for authenticated farmers."""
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

    warehouses = []
    lots = []
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh_rows = conn.execute(
            "SELECT * FROM agristore_warehouses WHERE owner_user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
        warehouses = [dict(r) for r in wh_rows]

        lot_rows = conn.execute(
            """
            SELECT l.*, w.name AS warehouse_name
            FROM agristore_lots l
            JOIN agristore_warehouses w ON w.id = l.warehouse_id
            WHERE l.owner_user_id = ?
            ORDER BY l.id DESC
            """,
            (user_id,),
        ).fetchall()
        lots = [dict(r) for r in lot_rows]
    finally:
        conn.close()

    total_stock_kg = sum(float(l.get("quantity_kg") or 0) for l in lots)

    return render_template(
        "agristore.html",
        username=username,
        user_id=user_id,
        qr_info=qr_info,
        warehouses=warehouses,
        lots=lots,
        total_stock_kg=round(total_stock_kg, 2),
    )


@warehouse_bp.route("/api/agristore/health", methods=["GET"])
def api_agristore_health():
    """Health & summary endpoint for authenticated AgriStore users."""
    if "user_id" not in session:
        return jsonify({"error": "Authentication required"}), 401

    init_warehouse_db()
    user_id = int(session["user_id"])
    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM agristore_warehouses WHERE owner_user_id = ?",
            (user_id,),
        ).fetchone()["cnt"]
        lot_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM agristore_lots WHERE owner_user_id = ?",
            (user_id,),
        ).fetchone()["cnt"]
    finally:
        conn.close()

    return jsonify({
        "status": "ok",
        "module": "agristore_foundation",
        "user_id": user_id,
        "warehouses": int(wh_count or 0),
        "lots": int(lot_count or 0),
    })


@warehouse_bp.route("/api/agristore/warehouses", methods=["GET", "POST"])
def api_agristore_warehouses():
    """List or register a farmer's AgriStore warehouse."""
    if "user_id" not in session:
        return jsonify({"error": "Authentication required"}), 401

    init_warehouse_db()
    user_id = int(session["user_id"])

    if request.method == "GET":
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            rows = conn.execute(
                "SELECT * FROM agristore_warehouses WHERE owner_user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
            return jsonify({"success": True, "warehouses": [dict(r) for r in rows]})
        finally:
            conn.close()

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    district = (data.get("district") or "Dakshina Kannada").strip()
    storage_type = (data.get("storage_type") or "ambient").strip().lower()
    try:
        capacity_kg = float(data.get("capacity_kg") or 0)
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Invalid capacity_kg"}), 400

    if not name:
        return jsonify({"success": False, "error": "Warehouse name is required"}), 400

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        conn.execute(
            """
            INSERT INTO agristore_warehouses (owner_user_id, name, district, capacity_kg, storage_type)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, name, district, capacity_kg, storage_type),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM agristore_warehouses WHERE owner_user_id = ? ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        return jsonify({"success": True, "warehouse": dict(row)}), 201
    finally:
        conn.close()


@warehouse_bp.route("/api/agristore/lots", methods=["GET", "POST"])
def api_agristore_lots():
    """List or record stored commodity lots for the authenticated farmer."""
    if "user_id" not in session:
        return jsonify({"error": "Authentication required"}), 401

    init_warehouse_db()
    user_id = int(session["user_id"])

    if request.method == "GET":
        conn = get_connection(USER_DB_PATH, timeout=30.0)
        try:
            rows = conn.execute(
                """
                SELECT l.*, w.name AS warehouse_name
                FROM agristore_lots l
                JOIN agristore_warehouses w ON w.id = l.warehouse_id
                WHERE l.owner_user_id = ?
                ORDER BY l.id DESC
                """,
                (user_id,),
            ).fetchall()
            return jsonify({"success": True, "lots": [dict(r) for r in rows]})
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
        return jsonify({"success": False, "error": "Valid warehouse_id and quantity_kg are required"}), 400

    if not commodity or quantity_kg <= 0:
        return jsonify({"success": False, "error": "Commodity and positive quantity_kg are required"}), 400

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        wh = conn.execute(
            "SELECT id FROM agristore_warehouses WHERE id = ? AND owner_user_id = ?",
            (warehouse_id, user_id),
        ).fetchone()
        if not wh:
            return jsonify({"success": False, "error": "Warehouse not found"}), 404

        lot_code = f"LOT-{user_id}-{secrets.token_hex(4).upper()}"
        conn.execute(
            """
            INSERT INTO agristore_lots (warehouse_id, owner_user_id, commodity, variety, lot_code, quantity_kg, quality_grade)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (warehouse_id, user_id, commodity, variety, lot_code, quantity_kg, quality_grade),
        )
        conn.commit()
        lot_row = conn.execute(
            "SELECT * FROM agristore_lots WHERE lot_code = ?", (lot_code,)
        ).fetchone()
        lot_dict = dict(lot_row)
        conn.execute(
            """
            INSERT INTO agristore_stock_movements (lot_id, actor_user_id, movement_type, quantity_kg, notes)
            VALUES (?, ?, 'IN', ?, 'Initial lot intake')
            """,
            (lot_dict["id"], user_id, quantity_kg),
        )
        conn.commit()
        return jsonify({"success": True, "lot": lot_dict}), 201
    finally:
        conn.close()
