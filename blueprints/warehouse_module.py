"""
KrishiSense AgriStore Blueprint (Day 1 Foundation)
-------------------------------------------------
- Reuses existing Flask session authentication and CSRF protection.
- Uses dedicated AgriStore database connection (agristore_db.py).
- Enforces server-side RBAC for Farmer, Warehouse Operator, and Platform Admin.
- Day 1 exposes the independent Under Processing landing page and role placeholders
  without fake warehouse data or incomplete operational features.
"""

import io
import secrets
import sqlite3
from datetime import date, datetime
from flask import Blueprint, Response, jsonify, redirect, render_template, request, send_file, session, url_for

try:
    import qrcode
    HAS_QRCODE = True
except ImportError:
    qrcode = None
    HAS_QRCODE = False

from agristore_db import (
    AGRISTORE_TABLES,
    AgriStoreConfigError,
    get_agristore_connection,
    is_agristore_db_configured,
    new_uuid,
    release_agristore_connection,
    verify_agristore_connection,
)
from agristore_billing import (
    apply_extension_approval,
    apply_withdrawal_billing,
    create_billing_agreement_on_intake,
    to_decimal,
)
from agristore_payments import (
    PaymentGatewayAdapter,
    confirm_cash_collection,
    create_online_payment_order,
    decide_refund,
    initiate_cash_payment,
    record_webhook_event,
    render_receipt_pdf,
    request_refund,
    verify_online_payment,
)

warehouse_bp = Blueprint("warehouse_bp", __name__)


def generate_storage_lot_qr_token() -> str:
    """Opaque Storage Lot QR token (independent of Farmer Identity QR, contains zero PII)."""
    return f"lot_{secrets.token_urlsafe(24)}"


def get_assigned_warehouses(user_id) -> list:
    """Return list of warehouse IDs actively assigned to this operator in AgriStore DB."""
    if not user_id or str(user_id) == "admin":
        return []
    if not is_agristore_db_configured():
        return []
    try:
        uid_int = int(user_id)
    except (TypeError, ValueError):
        return []

    conn = None
    try:
        conn = get_agristore_connection()
        if isinstance(conn, sqlite3.Connection):
            rows = conn.execute(
                "SELECT warehouse_id, role FROM warehouse_staff WHERE krishisense_user_id = ? AND status = 'active'",
                (uid_int,),
            ).fetchall()
            return [{"warehouse_id": r["warehouse_id"], "role": r["role"]} for r in rows]
        with conn.cursor() as cur:
            cur.execute(
                "SELECT warehouse_id::text, role FROM warehouse_staff WHERE krishisense_user_id = %s AND status = 'active'",
                (uid_int,),
            )
            return [{"warehouse_id": r[0], "role": r[1]} for r in cur.fetchall()]
    except (AgriStoreConfigError, Exception):
        return []
    finally:
        release_agristore_connection(conn)


def is_warehouse_operator(user_id) -> bool:
    return len(get_assigned_warehouses(user_id)) > 0


@warehouse_bp.route("/agristore")
def agristore_landing():
    """
    AgriStore entry point:
    - Platform Admin (not in farmer preview): opens Admin Developer Dashboard.
    - Ordinary users / Farmer preview: displays the Under Processing landing page.
    """
    if "user_id" not in session:
        return redirect(url_for("login"))

    is_admin = bool(session.get("is_admin"))
    preview_role = session.get("agristore_preview_role") or "admin"

    if is_admin and preview_role != "farmer":
        return render_template(
            "agristore_admin_dev.html",
            username=session.get("username", "Admin"),
            preview_role=preview_role,
            preview_warehouse_id=session.get("agristore_preview_warehouse_id") or "",
            db_configured=is_agristore_db_configured(),
            planned_tables_count=len(AGRISTORE_TABLES),
        )

    can_open_inventory = bool(
        (is_admin and preview_role != "farmer")
        or (not is_admin and is_warehouse_operator(session.get("user_id")))
    )
    return render_template(
        "agristore.html",
        db_configured=is_agristore_db_configured(),
        planned_tables_count=len(AGRISTORE_TABLES),
        can_open_inventory=can_open_inventory,
        is_farmer_preview=bool(is_admin and preview_role == "farmer"),
    )


@warehouse_bp.route("/api/agristore/status")
def api_agristore_status():
    """Authenticated Day 1 status endpoint for AgriStore (never exposes secrets)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    db_status = verify_agristore_connection()
    return jsonify({
        "product": "KrishiSense AgriStore",
        "stage": "UNDER_PROCESSING",
        "day": 1,
        "db_configured": bool(db_status.get("configured")),
        "db_isolated": bool(db_status.get("isolated", True)),
        "planned_tables": len(AGRISTORE_TABLES),
    })


@warehouse_bp.route("/agristore/farmer/overview")
def agristore_farmer_overview():
    """Day 1 Farmer role placeholder (scoped to authenticated user)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    return jsonify({
        "role": "farmer",
        "status": "under_processing",
        "farmer_user_id": session.get("user_id"),
        "placeholders": [
            "warehouse_discovery",
            "storage_bookings",
            "stored_products",
            "storage_lot_qr",
        ],
        "message": "KrishiSense AgriStore is currently under development.",
    })


@warehouse_bp.route("/agristore/operator")
def agristore_operator_console():
    """Day 1 Warehouse Operator console (server-side RBAC + assigned-warehouse check)."""
    if "user_id" not in session:
        return redirect(url_for("login"))

    uid = session.get("user_id")
    is_admin = bool(session.get("is_admin"))
    assignments = get_assigned_warehouses(uid)

    if not is_admin and not assignments:
        return jsonify({
            "error": "Forbidden: active warehouse operator assignment required."
        }), 403

    if "text/html" in request.headers.get("Accept", ""):
        if is_admin and (session.get("agristore_preview_role") or "admin") == "admin":
            return redirect(url_for("warehouse_bp.agristore_landing"))
        return redirect(url_for("warehouse_bp.agristore_operator_inventory"))

    return jsonify({
        "role": "operator",
        "status": "under_processing",
        "assigned_warehouses": assignments,
        "is_admin": is_admin,
        "message": "Warehouse Operator console foundation ready for Day 2+.",
    })


@warehouse_bp.route("/agristore/admin")
def agristore_admin_portal():
    """Day 1 Platform Admin entry point for AgriStore management."""
    if "user_id" not in session:
        return redirect(url_for("login"))

    if not session.get("is_admin"):
        return jsonify({
            "error": "Forbidden: Platform Admin privileges required."
        }), 403

    if "text/html" in request.headers.get("Accept", ""):
        return redirect(url_for("warehouse_bp.agristore_landing"))

    return jsonify({
        "role": "platform_admin",
        "status": "under_processing",
        "db_status": verify_agristore_connection(),
        "placeholders": [
            "warehouse_registration",
            "warehouse_management",
            "capacity_overview",
            "operator_management",
        ],
    })


def _db_fetchall(conn, sql_pg: str, sql_sqlite: str, params: tuple = ()) -> list:
    """Execute a parameterized SELECT returning a list of dicts across PostgreSQL/SQLite."""
    if isinstance(conn, sqlite3.Connection):
        rows = conn.execute(sql_sqlite, params).fetchall()
        return [dict(r) for r in rows]
    with conn.cursor() as cur:
        cur.execute(sql_pg, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def _log_access(conn, warehouse_id, user_id, role: str, action: str, resource_type: str, resource_id: str, outcome: str):
    """Best-effort audit log entry in warehouse_access_logs."""
    try:
        uid_int = int(user_id) if str(user_id).isdigit() else None
        ip = (request.remote_addr or "")[:64]
        if isinstance(conn, sqlite3.Connection):
            from agristore_db import new_uuid
            conn.execute(
                "INSERT INTO warehouse_access_logs (id, warehouse_id, actor_user_id, actor_role, action, resource_type, resource_id, outcome, ip_address) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (new_uuid(), warehouse_id, uid_int, role, action, resource_type, resource_id, outcome, ip),
            )
            conn.commit()
        else:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO warehouse_access_logs (warehouse_id, actor_user_id, actor_role, action, resource_type, resource_id, outcome, ip_address) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (warehouse_id, uid_int, role, action, resource_type, resource_id, outcome, ip),
                )
            conn.commit()
    except Exception:
        pass


def _get_inventory_auth_context():
    """Return (is_authorized, is_admin, assigned_warehouse_ids, role_name) respecting Admin role preview."""
    uid = session.get("user_id")
    is_real_admin = bool(session.get("is_admin"))
    if is_real_admin:
        preview = session.get("agristore_preview_role") or "admin"
        if preview == "farmer":
            return False, False, set(), "farmer"
        if preview == "operator":
            pw_id = str(session.get("agristore_preview_warehouse_id") or "").strip()
            assigned = {pw_id} if pw_id else set()
            return bool(assigned), False, assigned, "operator"
        return True, True, set(), "platform_admin"
    assignments = get_assigned_warehouses(uid)
    assigned_ids = {str(a["warehouse_id"]) for a in assignments}
    if assigned_ids:
        return True, False, assigned_ids, "operator"
    return False, False, set(), "farmer"


def _compute_rack_status(db_status: str, occupied_kg: float, capacity_kg: float) -> str:
    if db_status == "maintenance":
        return "maintenance"
    if capacity_kg > 0 and occupied_kg >= capacity_kg:
        return "full"
    if occupied_kg > 0:
        return "partial"
    return "available"


def _anonymized_farmer_ref(farmer_user_id) -> str:
    try:
        return f"FRM-{int(farmer_user_id):04d}"
    except (TypeError, ValueError):
        return "FRM-0000"


@warehouse_bp.route("/agristore/operator/inventory")
def agristore_operator_inventory():
    """Warehouse Inventory Management Dashboard for Operators & Platform Admins."""
    if "user_id" not in session:
        return redirect(url_for("login"))

    authorized, is_admin, _, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({
            "error": "Forbidden: active warehouse operator assignment or Platform Admin required."
        }), 403

    return render_template(
        "agristore_inventory.html",
        username=session.get("username", "User"),
        is_admin=is_admin,
        role_name=role_name,
        db_configured=is_agristore_db_configured(),
    )


@warehouse_bp.route("/api/agristore/inventory/warehouses")
def api_inventory_warehouses():
    """List warehouses authorized for the current operator or Platform Admin."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    if not is_agristore_db_configured():
        return jsonify({"warehouses": [], "db_configured": False})

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            "SELECT id::text AS id, code, name, location, district, state, status FROM warehouses ORDER BY name",
            "SELECT id, code, name, location, district, state, status FROM warehouses ORDER BY name",
        )
        if not is_admin:
            rows = [r for r in rows if str(r["id"]) in assigned_ids]
        return jsonify({"warehouses": rows, "db_configured": True})
    except AgriStoreConfigError as e:
        return jsonify({"error": str(e), "warehouses": []}), 503
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/inventory/warehouses/<warehouse_id>")
def api_inventory_warehouse_detail(warehouse_id):
    """Return dynamic zones, racks, and capacity metrics for one authorized warehouse."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    if not is_admin and str(warehouse_id) not in assigned_ids:
        if is_agristore_db_configured():
            c_log = None
            try:
                c_log = get_agristore_connection()
                _log_access(c_log, None, session.get("user_id"), role_name, "view_warehouse_inventory", "warehouse", str(warehouse_id), "denied")
            finally:
                release_agristore_connection(c_log)
        return jsonify({"error": "Forbidden: warehouse not assigned to this operator."}), 403

    zone_filter = (request.args.get("zone_id") or "").strip()
    status_filter = (request.args.get("status") or "").strip().lower()
    search_q = (request.args.get("q") or "").strip().lower()

    conn = None
    try:
        conn = get_agristore_connection()
        wh_rows = _db_fetchall(
            conn,
            "SELECT id::text AS id, code, name, location, district, state, status FROM warehouses WHERE id::text = %s",
            "SELECT id, code, name, location, district, state, status FROM warehouses WHERE id = ?",
            (str(warehouse_id),),
        )
        if not wh_rows:
            return jsonify({"error": "Warehouse not found"}), 404
        warehouse = wh_rows[0]

        zones = _db_fetchall(
            conn,
            """
            SELECT z.id::text AS id, z.zone_code, z.name, z.storage_type, z.max_capacity_kg, z.status,
                   COALESCE(c.total_capacity_kg, z.max_capacity_kg) AS cap_total_kg,
                   COALESCE(c.reserved_kg, 0) AS reserved_kg
            FROM warehouse_zones z
            LEFT JOIN warehouse_capacity c ON c.zone_id = z.id AND c.warehouse_id = z.warehouse_id
            WHERE z.warehouse_id::text = %s
            ORDER BY z.zone_code
            """,
            """
            SELECT z.id, z.zone_code, z.name, z.storage_type, z.max_capacity_kg, z.status,
                   COALESCE(c.total_capacity_kg, z.max_capacity_kg) AS cap_total_kg,
                   COALESCE(c.reserved_kg, 0) AS reserved_kg
            FROM warehouse_zones z
            LEFT JOIN warehouse_capacity c ON c.zone_id = z.id AND c.warehouse_id = z.warehouse_id
            WHERE z.warehouse_id = ?
            ORDER BY z.zone_code
            """,
            (str(warehouse_id),),
        )

        racks = _db_fetchall(
            conn,
            """
            SELECT id::text AS id, warehouse_id::text AS warehouse_id, zone_id::text AS zone_id,
                   rack_code, row_label, col_index, capacity_kg, status
            FROM warehouse_racks
            WHERE warehouse_id::text = %s
            ORDER BY row_label, col_index, rack_code
            """,
            """
            SELECT id, warehouse_id, zone_id, rack_code, row_label, col_index, capacity_kg, status
            FROM warehouse_racks
            WHERE warehouse_id = ?
            ORDER BY row_label, col_index, rack_code
            """,
            (str(warehouse_id),),
        )

        # Only completed/confirmed active inventory (never pending/confirmed bookings)
        stored_items = _db_fetchall(
            conn,
            """
            SELECT si.id::text AS item_id, si.item_name, si.quantity_kg,
                   COALESCE(si.rack_id::text, sl.rack_id::text) AS rack_id,
                   sl.zone_id::text AS zone_id, sl.lot_code, sl.commodity
            FROM storage_items si
            JOIN storage_lots sl ON sl.id = si.lot_id
            WHERE sl.warehouse_id::text = %s
              AND sl.status IN ('active', 'partial_withdrawn')
            """,
            """
            SELECT si.id AS item_id, si.item_name, si.quantity_kg,
                   COALESCE(si.rack_id, sl.rack_id) AS rack_id,
                   sl.zone_id, sl.lot_code, sl.commodity
            FROM storage_items si
            JOIN storage_lots sl ON sl.id = si.lot_id
            WHERE sl.warehouse_id = ?
              AND sl.status IN ('active', 'partial_withdrawn')
            """,
            (str(warehouse_id),),
        )

        rack_occupied = {}
        zone_occupied = {}
        rack_match_search = set()
        for it in stored_items:
            qty = float(it.get("quantity_kg") or 0)
            rid = it.get("rack_id")
            zid = it.get("zone_id")
            if rid:
                rack_occupied[str(rid)] = rack_occupied.get(str(rid), 0.0) + qty
            if zid:
                zone_occupied[str(zid)] = zone_occupied.get(str(zid), 0.0) + qty
            if search_q and rid:
                haystack = f"{it.get('item_name', '')} {it.get('commodity', '')} {it.get('lot_code', '')}".lower()
                if search_q in haystack:
                    rack_match_search.add(str(rid))

        racks_by_zone = {}
        for rk in racks:
            rid = str(rk["id"])
            zid = str(rk["zone_id"])
            cap = float(rk.get("capacity_kg") or 0)
            occ = round(rack_occupied.get(rid, 0.0), 2)
            avail = round(max(0.0, cap - occ), 2)
            pct = round((occ / cap) * 100, 1) if cap > 0 else 0.0
            comp_status = _compute_rack_status(rk.get("status", "available"), occ, cap)

            if status_filter and comp_status != status_filter:
                continue
            if search_q:
                code_match = search_q in str(rk.get("rack_code", "")).lower()
                if not code_match and rid not in rack_match_search:
                    continue

            racks_by_zone.setdefault(zid, []).append({
                "id": rid,
                "warehouse_id": str(rk["warehouse_id"]),
                "zone_id": zid,
                "rack_code": rk["rack_code"],
                "row_label": rk["row_label"],
                "col_index": int(rk["col_index"]),
                "capacity_kg": cap,
                "occupied_kg": occ,
                "available_kg": avail,
                "occupancy_pct": pct,
                "status": comp_status,
            })

        zone_cards = []
        wh_total_cap = 0.0
        wh_total_occ = 0.0
        wh_total_res = 0.0

        for z in zones:
            zid = str(z["id"])
            z_total = float(z.get("cap_total_kg") or z.get("max_capacity_kg") or 0)
            z_res = float(z.get("reserved_kg") or 0)
            z_occ = round(zone_occupied.get(zid, 0.0), 2)
            z_avail = round(max(0.0, z_total - z_occ - z_res), 2)
            z_pct = round((z_occ / z_total) * 100, 1) if z_total > 0 else 0.0

            wh_total_cap += z_total
            wh_total_occ += z_occ
            wh_total_res += z_res

            if zone_filter and zid != zone_filter:
                continue

            z_racks = racks_by_zone.get(zid, [])
            if (status_filter or search_q) and not z_racks:
                continue

            zone_cards.append({
                "id": zid,
                "zone_code": z["zone_code"],
                "name": z["name"],
                "storage_type": z["storage_type"],
                "total_capacity_kg": round(z_total, 2),
                "reserved_kg": round(z_res, 2),
                "occupied_kg": z_occ,
                "available_kg": z_avail,
                "occupancy_pct": z_pct,
                "racks": z_racks,
            })

        wh_avail = round(max(0.0, wh_total_cap - wh_total_occ - wh_total_res), 2)
        wh_pct = round((wh_total_occ / wh_total_cap) * 100, 1) if wh_total_cap > 0 else 0.0

        return jsonify({
            "warehouse": warehouse,
            "summary": {
                "total_capacity_kg": round(wh_total_cap, 2),
                "reserved_kg": round(wh_total_res, 2),
                "occupied_kg": round(wh_total_occ, 2),
                "available_kg": wh_avail,
                "occupancy_pct": wh_pct,
            },
            "zones": zone_cards,
        })
    except AgriStoreConfigError as e:
        return jsonify({"error": str(e)}), 503
    finally:
        release_agristore_connection(conn)



@warehouse_bp.route("/api/agristore/inventory/racks/<rack_id>")
def api_inventory_rack_detail(rack_id):
    """Return rack capacity metrics and active agricultural produce stored in that rack."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    conn = None
    try:
        conn = get_agristore_connection()
        rack_rows = _db_fetchall(
            conn,
            """
            SELECT r.id::text AS id, r.warehouse_id::text AS warehouse_id, r.zone_id::text AS zone_id,
                   r.rack_code, r.capacity_kg, r.status,
                   w.name AS warehouse_name, w.code AS warehouse_code,
                   z.name AS zone_name, z.zone_code AS zone_code
            FROM warehouse_racks r
            JOIN warehouses w ON w.id = r.warehouse_id
            JOIN warehouse_zones z ON z.id = r.zone_id
            WHERE r.id::text = %s
            """,
            """
            SELECT r.id, r.warehouse_id, r.zone_id, r.rack_code, r.capacity_kg, r.status,
                   w.name AS warehouse_name, w.code AS warehouse_code,
                   z.name AS zone_name, z.zone_code AS zone_code
            FROM warehouse_racks r
            JOIN warehouses w ON w.id = r.warehouse_id
            JOIN warehouse_zones z ON z.id = r.zone_id
            WHERE r.id = ?
            """,
            (str(rack_id),),
        )
        if not rack_rows:
            return jsonify({"error": "Rack not found"}), 404

        rk = rack_rows[0]
        if not is_admin and str(rk["warehouse_id"]) not in assigned_ids:
            _log_access(conn, None, session.get("user_id"), role_name, "view_rack_inventory", "rack", str(rack_id), "denied")
            return jsonify({"error": "Forbidden: cross-warehouse rack access denied."}), 403

        items_rows = _db_fetchall(
            conn,
            """
            SELECT si.id::text AS item_id, si.item_name, si.quantity_kg, si.bag_count, si.moisture_pct,
                   sl.id::text AS lot_id, sl.lot_code, sl.commodity, sl.variety, sl.grade,
                   sl.farmer_user_id, sl.status AS storage_status, sl.intake_at::text AS intake_at
            FROM storage_items si
            JOIN storage_lots sl ON sl.id = si.lot_id
            WHERE COALESCE(si.rack_id::text, sl.rack_id::text) = %s
              AND sl.status IN ('active', 'partial_withdrawn')
            ORDER BY sl.intake_at DESC, si.item_name
            """,
            """
            SELECT si.id AS item_id, si.item_name, si.quantity_kg, si.bag_count, si.moisture_pct,
                   sl.id AS lot_id, sl.lot_code, sl.commodity, sl.variety, sl.grade,
                   sl.farmer_user_id, sl.status AS storage_status, sl.intake_at
            FROM storage_items si
            JOIN storage_lots sl ON sl.id = si.lot_id
            WHERE COALESCE(si.rack_id, sl.rack_id) = ?
              AND sl.status IN ('active', 'partial_withdrawn')
            ORDER BY sl.intake_at DESC, si.item_name
            """,
            (str(rack_id),),
        )

        occupied = round(sum(float(i.get("quantity_kg") or 0) for i in items_rows), 2)
        cap = float(rk.get("capacity_kg") or 0)
        avail = round(max(0.0, cap - occupied), 2)
        pct = round((occupied / cap) * 100, 1) if cap > 0 else 0.0
        comp_status = _compute_rack_status(rk.get("status", "available"), occupied, cap)

        items = [
            {
                "item_id": i["item_id"],
                "product_name": i["item_name"],
                "commodity": i["commodity"],
                "variety": i.get("variety") or "",
                "grade": i.get("grade") or "",
                "lot_id": i["lot_id"],
                "lot_code": i["lot_code"],
                "quantity_kg": float(i.get("quantity_kg") or 0),
                "bag_count": int(i.get("bag_count") or 0),
                "moisture_pct": float(i["moisture_pct"]) if i.get("moisture_pct") is not None else None,
                "farmer_ref": _anonymized_farmer_ref(i.get("farmer_user_id")),
                "intake_date": str(i.get("intake_at") or "")[:10],
                "storage_status": i["storage_status"],
            }
            for i in items_rows
        ]

        return jsonify({
            "rack": {
                "id": rk["id"],
                "rack_code": rk["rack_code"],
                "warehouse_id": rk["warehouse_id"],
                "warehouse_name": rk["warehouse_name"],
                "warehouse_code": rk["warehouse_code"],
                "zone_id": rk["zone_id"],
                "zone_name": rk["zone_name"],
                "zone_code": rk["zone_code"],
                "status": comp_status,
                "capacity_kg": cap,
                "occupied_kg": occupied,
                "available_kg": avail,
                "occupancy_pct": pct,
            },
            "items": items,
            "empty_message": "No stock currently stored in this rack." if not items else "",
        })
    except AgriStoreConfigError as e:
        return jsonify({"error": str(e)}), 503
    finally:
        release_agristore_connection(conn)


# ============================================================
# PLATFORM ADMIN DEVELOPER MODE & SAFE TESTING WORKBENCH APIs
# ============================================================

AGRISTORE_MODULES = [
    {"key": "overview", "name": "Application Overview", "status": "Testing", "route": "/agristore", "implemented": True},
    {"key": "warehouses", "name": "Warehouse Management", "status": "In Development", "route": "#warehouses", "implemented": True},
    {"key": "inventory", "name": "Warehouse Inventory", "status": "Testing", "route": "/agristore/operator/inventory", "implemented": True},
    {"key": "zones", "name": "Warehouse Zones & Racks", "status": "In Development", "route": "#zones", "implemented": True},
    {"key": "capacity", "name": "Capacity Management", "status": "In Development", "route": "#capacity", "implemented": True},
    {"key": "operators", "name": "Operator Management", "status": "In Development", "route": "#operators", "implemented": True},
    {"key": "farmers", "name": "Farmer Management", "status": "Not Started", "route": None, "implemented": False},
    {"key": "bookings", "name": "Booking Management", "status": "Testing", "route": "#bookings", "implemented": True},
    {"key": "lots", "name": "Storage Lots", "status": "Testing", "route": "/agristore/operator/intake", "implemented": True},
    {"key": "intake", "name": "Product Intake", "status": "Testing", "route": "/agristore/operator/intake", "implemented": True},
    {"key": "inspections", "name": "Quality Inspection", "status": "Testing", "route": "/agristore/operator/intake", "implemented": True},
    {"key": "movements", "name": "Inventory Movements", "status": "Not Started", "route": None, "implemented": False},
    {"key": "withdrawals", "name": "Withdrawals", "status": "Testing", "route": "/agristore/operator/withdrawals", "implemented": True},
    {"key": "charges", "name": "Storage Charges", "status": "Testing", "route": "/agristore/operator/billing", "implemented": True},
    {"key": "payments", "name": "Payments and Receipts", "status": "Not Started", "route": None, "implemented": False},
    {"key": "iot", "name": "Warehouse IoT Monitoring", "status": "Not Started", "route": None, "implemented": False},
    {"key": "incidents", "name": "Incidents and Complaints", "status": "Not Started", "route": None, "implemented": False},
    {"key": "reports", "name": "Reports", "status": "Not Started", "route": None, "implemented": False},
    {"key": "audit_logs", "name": "Audit Logs", "status": "Testing", "route": "#audit", "implemented": True},
    {"key": "settings", "name": "System Settings", "status": "Not Started", "route": None, "implemented": False},
]


def _require_real_admin_json():
    """Enforce real server-side Platform Admin authentication (independent of preview state)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if not session.get("is_admin"):
        return jsonify({"error": "Forbidden: Platform Admin privileges required."}), 403
    return None


def _db_exec(conn, sql_pg: str, sql_sqlite: str, params: tuple = ()):
    if isinstance(conn, sqlite3.Connection):
        conn.execute(sql_sqlite, params)
    else:
        with conn.cursor() as cur:
            cur.execute(sql_pg, params)


@warehouse_bp.route("/api/agristore/admin/preview-role", methods=["POST"])
def api_admin_preview_role():
    """Allow authenticated Platform Admin to securely preview Farmer/Operator or return to Admin."""
    err = _require_real_admin_json()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    role = str(data.get("role") or "admin").strip().lower()
    warehouse_id = str(data.get("warehouse_id") or "").strip()

    if role not in ("admin", "farmer", "operator"):
        return jsonify({"error": "Invalid preview role. Choose admin, farmer, or operator."}), 400
    if role == "operator" and not warehouse_id:
        return jsonify({"error": "Select a warehouse to preview the Warehouse Operator role."}), 400

    session["agristore_preview_role"] = role
    session["agristore_preview_warehouse_id"] = warehouse_id if role == "operator" else ""

    if is_agristore_db_configured():
        conn = None
        try:
            conn = get_agristore_connection()
            _log_access(
                conn,
                None,
                session.get("user_id"),
                "platform_admin",
                f"preview_role:{role}",
                "role_preview",
                warehouse_id or role,
                "allowed",
            )
        finally:
            release_agristore_connection(conn)

    return jsonify({
        "ok": True,
        "preview_role": role,
        "preview_warehouse_id": session.get("agristore_preview_warehouse_id") or "",
    })


@warehouse_bp.route("/api/agristore/admin/overview")
def api_admin_dev_overview():
    """Return full AgriStore Admin Developer Mode state from the isolated AgriStore DB."""
    err = _require_real_admin_json()
    if err:
        return err

    db_status = verify_agristore_connection()
    payload = {
        "developer_mode": True,
        "preview_role": session.get("agristore_preview_role") or "admin",
        "preview_warehouse_id": session.get("agristore_preview_warehouse_id") or "",
        "db_status": db_status,
        "modules": AGRISTORE_MODULES,
        "warehouses": [],
        "zones": [],
        "racks_count": 0,
        "staff": [],
        "bookings": [],
        "audit_logs": [],
    }
    if not db_status.get("configured") or not db_status.get("connected"):
        return jsonify(payload)

    conn = None
    try:
        conn = get_agristore_connection()
        payload["warehouses"] = _db_fetchall(
            conn,
            "SELECT id::text AS id, code, name, location, district, state, status FROM warehouses ORDER BY created_at DESC",
            "SELECT id, code, name, location, district, state, status FROM warehouses ORDER BY created_at DESC",
        )
        payload["zones"] = _db_fetchall(
            conn,
            """
            SELECT z.id::text AS id, z.warehouse_id::text AS warehouse_id, z.zone_code, z.name, z.storage_type,
                   z.max_capacity_kg, z.status,
                   COALESCE(c.total_capacity_kg, z.max_capacity_kg) AS total_capacity_kg,
                   COALESCE(c.reserved_kg, 0) AS reserved_kg,
                   COALESCE(c.occupied_kg, 0) AS occupied_kg,
                   (SELECT COUNT(*) FROM warehouse_racks r WHERE r.zone_id = z.id) AS rack_count
            FROM warehouse_zones z
            LEFT JOIN warehouse_capacity c ON c.zone_id = z.id AND c.warehouse_id = z.warehouse_id
            ORDER BY z.zone_code
            """,
            """
            SELECT z.id, z.warehouse_id, z.zone_code, z.name, z.storage_type,
                   z.max_capacity_kg, z.status,
                   COALESCE(c.total_capacity_kg, z.max_capacity_kg) AS total_capacity_kg,
                   COALESCE(c.reserved_kg, 0) AS reserved_kg,
                   COALESCE(c.occupied_kg, 0) AS occupied_kg,
                   (SELECT COUNT(*) FROM warehouse_racks r WHERE r.zone_id = z.id) AS rack_count
            FROM warehouse_zones z
            LEFT JOIN warehouse_capacity c ON c.zone_id = z.id AND c.warehouse_id = z.warehouse_id
            ORDER BY z.zone_code
            """,
        )
        payload["racks_count"] = sum(int(z.get("rack_count") or 0) for z in payload["zones"])
        payload["staff"] = _db_fetchall(
            conn,
            "SELECT id::text AS id, warehouse_id::text AS warehouse_id, krishisense_user_id, username, role, status FROM warehouse_staff ORDER BY assigned_at DESC",
            "SELECT id, warehouse_id, krishisense_user_id, username, role, status FROM warehouse_staff ORDER BY assigned_at DESC",
        )
        payload["bookings"] = _db_fetchall(
            conn,
            "SELECT id::text AS id, booking_ref, warehouse_id::text AS warehouse_id, zone_id::text AS zone_id, farmer_user_id, commodity, requested_kg, start_date::text AS start_date, status FROM warehouse_bookings ORDER BY created_at DESC LIMIT 30",
            "SELECT id, booking_ref, warehouse_id, zone_id, farmer_user_id, commodity, requested_kg, start_date, status FROM warehouse_bookings ORDER BY created_at DESC LIMIT 30",
        )
        payload["audit_logs"] = _db_fetchall(
            conn,
            "SELECT id::text AS id, actor_role, action, resource_type, resource_id, outcome, created_at::text AS created_at FROM warehouse_access_logs ORDER BY created_at DESC LIMIT 25",
            "SELECT id, actor_role, action, resource_type, resource_id, outcome, created_at FROM warehouse_access_logs ORDER BY created_at DESC LIMIT 25",
        )
        return jsonify(payload)
    except AgriStoreConfigError as e:
        return jsonify({"error": str(e)}), 503
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/warehouses", methods=["POST"])
def api_admin_create_warehouse():
    err = _require_real_admin_json()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    code = str(data.get("code") or "").strip().upper()
    name = str(data.get("name") or "").strip()
    location = str(data.get("location") or "").strip()
    district = str(data.get("district") or "").strip()
    state = str(data.get("state") or "Karnataka").strip() or "Karnataka"
    if not (code and name and location and district):
        return jsonify({"error": "code, name, location, and district are required."}), 400

    wh_id = new_uuid()
    conn = None
    try:
        conn = get_agristore_connection()
        _db_exec(
            conn,
            "INSERT INTO warehouses (id, code, name, location, district, state, status) VALUES (%s, %s, %s, %s, %s, %s, 'active')",
            "INSERT INTO warehouses (id, code, name, location, district, state, status) VALUES (?, ?, ?, ?, ?, ?, 'active')",
            (wh_id, code, name, location, district, state),
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), "platform_admin", "create_warehouse", "warehouse", wh_id, "allowed")
        return jsonify({"ok": True, "warehouse": {"id": wh_id, "code": code, "name": name}}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": f"Failed to create warehouse: {e}"}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/zones", methods=["POST"])
def api_admin_create_zone():
    err = _require_real_admin_json()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    warehouse_id = str(data.get("warehouse_id") or "").strip()
    zone_code = str(data.get("zone_code") or "").strip().upper()
    name = str(data.get("name") or "").strip()
    storage_type = str(data.get("storage_type") or "ambient").strip().lower()
    try:
        max_cap = float(data.get("max_capacity_kg") or 0)
    except (TypeError, ValueError):
        max_cap = 0.0

    if not (warehouse_id and zone_code and name) or max_cap <= 0:
        return jsonify({"error": "warehouse_id, zone_code, name, and positive max_capacity_kg are required."}), 400
    if storage_type not in ("ambient", "cold", "dry", "controlled"):
        return jsonify({"error": "storage_type must be ambient, cold, dry, or controlled."}), 400

    zone_id = new_uuid()
    cap_id = new_uuid()
    conn = None
    try:
        conn = get_agristore_connection()
        _db_exec(
            conn,
            "INSERT INTO warehouse_zones (id, warehouse_id, zone_code, name, storage_type, max_capacity_kg, status) VALUES (%s, %s, %s, %s, %s, %s, 'active')",
            "INSERT INTO warehouse_zones (id, warehouse_id, zone_code, name, storage_type, max_capacity_kg, status) VALUES (?, ?, ?, ?, ?, ?, 'active')",
            (zone_id, warehouse_id, zone_code, name, storage_type, max_cap),
        )
        _db_exec(
            conn,
            "INSERT INTO warehouse_capacity (id, warehouse_id, zone_id, total_capacity_kg, reserved_kg, occupied_kg) VALUES (%s, %s, %s, %s, 0, 0)",
            "INSERT INTO warehouse_capacity (id, warehouse_id, zone_id, total_capacity_kg, reserved_kg, occupied_kg) VALUES (?, ?, ?, ?, 0, 0)",
            (cap_id, warehouse_id, zone_id, max_cap),
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), "platform_admin", "create_zone", "warehouse_zone", zone_id, "allowed")
        return jsonify({"ok": True, "zone_id": zone_id, "zone_code": zone_code}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": f"Failed to create zone: {e}"}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/racks", methods=["POST"])
def api_admin_create_racks():
    err = _require_real_admin_json()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    warehouse_id = str(data.get("warehouse_id") or "").strip()
    zone_id = str(data.get("zone_id") or "").strip()
    row_label = str(data.get("row_label") or "A").strip().upper()[:8]
    try:
        count = int(data.get("count") or 1)
        capacity_kg = float(data.get("capacity_kg") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "count and capacity_kg must be numbers."}), 400

    if not (warehouse_id and zone_id and row_label) or count < 1 or count > 24 or capacity_kg <= 0:
        return jsonify({"error": "Provide warehouse_id, zone_id, row_label, count (1-24), and positive capacity_kg."}), 400

    created = []
    conn = None
    try:
        conn = get_agristore_connection()
        for idx in range(1, count + 1):
            rk_id = new_uuid()
            rk_code = f"{row_label}{idx}"
            _db_exec(
                conn,
                "INSERT INTO warehouse_racks (id, warehouse_id, zone_id, rack_code, row_label, col_index, capacity_kg, status) VALUES (%s, %s, %s, %s, %s, %s, %s, 'available')",
                "INSERT INTO warehouse_racks (id, warehouse_id, zone_id, rack_code, row_label, col_index, capacity_kg, status) VALUES (?, ?, ?, ?, ?, ?, ?, 'available')",
                (rk_id, warehouse_id, zone_id, rk_code, row_label, idx, capacity_kg),
            )
            created.append(rk_code)
        conn.commit()
        _log_access(conn, None, session.get("user_id"), "platform_admin", "create_racks", "warehouse_rack", zone_id, "allowed")
        return jsonify({"ok": True, "created_racks": created}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": f"Failed to create racks: {e}"}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/capacity", methods=["POST"])
def api_admin_update_capacity():
    err = _require_real_admin_json()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    warehouse_id = str(data.get("warehouse_id") or "").strip()
    zone_id = str(data.get("zone_id") or "").strip()
    try:
        total_kg = float(data.get("total_capacity_kg") or 0)
        reserved_kg = float(data.get("reserved_kg") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "Numeric capacity values required."}), 400

    if not (warehouse_id and zone_id) or total_kg < 0 or reserved_kg < 0:
        return jsonify({"error": "Invalid warehouse_id, zone_id, or negative capacity."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        _db_exec(
            conn,
            "UPDATE warehouse_capacity SET total_capacity_kg = %s, reserved_kg = %s, updated_at = NOW() WHERE warehouse_id::text = %s AND zone_id::text = %s",
            "UPDATE warehouse_capacity SET total_capacity_kg = ?, reserved_kg = ?, updated_at = datetime('now') WHERE warehouse_id = ? AND zone_id = ?",
            (total_kg, reserved_kg, warehouse_id, zone_id),
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), "platform_admin", "update_capacity", "warehouse_capacity", zone_id, "allowed")
        return jsonify({"ok": True, "total_capacity_kg": total_kg, "reserved_kg": reserved_kg})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": f"Capacity constraint error: {e}"}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/staff", methods=["POST"])
def api_admin_manage_staff():
    err = _require_real_admin_json()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    action = str(data.get("action") or "assign").strip().lower()
    conn = None
    try:
        conn = get_agristore_connection()
        if action == "toggle":
            staff_id = str(data.get("staff_id") or "").strip()
            new_status = str(data.get("status") or "inactive").strip().lower()
            if not staff_id or new_status not in ("active", "inactive", "suspended"):
                return jsonify({"error": "Valid staff_id and status required."}), 400
            _db_exec(
                conn,
                "UPDATE warehouse_staff SET status = %s, updated_at = NOW() WHERE id::text = %s",
                "UPDATE warehouse_staff SET status = ?, updated_at = datetime('now') WHERE id = ?",
                (new_status, staff_id),
            )
            conn.commit()
            _log_access(conn, None, session.get("user_id"), "platform_admin", f"staff_status:{new_status}", "warehouse_staff", staff_id, "allowed")
            return jsonify({"ok": True, "status": new_status})

        warehouse_id = str(data.get("warehouse_id") or "").strip()
        username = str(data.get("username") or "").strip()
        role = str(data.get("role") or "operator").strip().lower()
        try:
            ks_uid = int(data.get("krishisense_user_id") or 0)
        except (TypeError, ValueError):
            ks_uid = 0

        if not (warehouse_id and username) or ks_uid <= 0 or role not in ("operator", "supervisor", "inspector"):
            return jsonify({"error": "warehouse_id, positive krishisense_user_id, username, and valid role required."}), 400

        sid = new_uuid()
        _db_exec(
            conn,
            "INSERT INTO warehouse_staff (id, warehouse_id, krishisense_user_id, username, role, status) VALUES (%s, %s, %s, %s, %s, 'active')",
            "INSERT INTO warehouse_staff (id, warehouse_id, krishisense_user_id, username, role, status) VALUES (?, ?, ?, ?, ?, 'active')",
            (sid, warehouse_id, ks_uid, username, role),
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), "platform_admin", "assign_operator", "warehouse_staff", sid, "allowed")
        return jsonify({"ok": True, "staff_id": sid}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": f"Staff operation failed: {e}"}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/bookings", methods=["POST"])
def api_admin_create_booking():
    err = _require_real_admin_json()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    warehouse_id = str(data.get("warehouse_id") or "").strip()
    zone_id = str(data.get("zone_id") or "").strip() or None
    commodity = str(data.get("commodity") or "").strip()
    start_date = str(data.get("start_date") or "").strip()
    try:
        farmer_uid = int(data.get("farmer_user_id") or 0)
        requested_kg = float(data.get("requested_kg") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "Numeric farmer_user_id and requested_kg required."}), 400

    if not (warehouse_id and commodity and start_date) or farmer_uid <= 0 or requested_kg <= 0:
        return jsonify({"error": "warehouse_id, farmer_user_id, commodity, requested_kg, and start_date required."}), 400

    bk_id = new_uuid()
    bk_ref = f"BK-{secrets.token_hex(3).upper()}"
    conn = None
    try:
        conn = get_agristore_connection()
        _db_exec(
            conn,
            "INSERT INTO warehouse_bookings (id, booking_ref, warehouse_id, zone_id, farmer_user_id, commodity, requested_kg, start_date, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')",
            "INSERT INTO warehouse_bookings (id, booking_ref, warehouse_id, zone_id, farmer_user_id, commodity, requested_kg, start_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
            (bk_id, bk_ref, warehouse_id, zone_id, farmer_uid, commodity, requested_kg, start_date),
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), "platform_admin", "create_test_booking", "warehouse_booking", bk_id, "allowed")
        return jsonify({"ok": True, "booking_id": bk_id, "booking_ref": bk_ref}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": f"Booking creation failed: {e}"}), 400
    finally:
        release_agristore_connection(conn)


# ============================================================
# DAY 2 FIXES: WAREHOUSE/ZONE/RACK EDIT & FARMER BOOKING FLOW
# ============================================================

@warehouse_bp.route("/api/agristore/admin/warehouses/<warehouse_id>", methods=["POST"])
def api_admin_edit_warehouse(warehouse_id):
    err = _require_real_admin_json()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    location = str(data.get("location") or "").strip()
    district = str(data.get("district") or "").strip()
    state = str(data.get("state") or "Karnataka").strip() or "Karnataka"
    status = str(data.get("status") or "active").strip().lower()
    if not (name and location and district) or status not in ("active", "inactive", "maintenance"):
        return jsonify({"error": "Valid name, location, district, and status (active/inactive/maintenance) required."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        _db_exec(
            conn,
            "UPDATE warehouses SET name=%s, location=%s, district=%s, state=%s, status=%s, updated_at=NOW() WHERE id::text=%s",
            "UPDATE warehouses SET name=?, location=?, district=?, state=?, status=?, updated_at=datetime('now') WHERE id=?",
            (name, location, district, state, status, str(warehouse_id)),
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), "platform_admin", f"edit_warehouse:{status}", "warehouse", str(warehouse_id), "allowed")
        return jsonify({"ok": True, "warehouse_id": str(warehouse_id), "status": status})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/zones/<zone_id>", methods=["POST"])
def api_admin_edit_zone(zone_id):
    err = _require_real_admin_json()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    storage_type = str(data.get("storage_type") or "ambient").strip().lower()
    status = str(data.get("status") or "active").strip().lower()
    try:
        rate = float(data.get("rate_per_kg_day", 0.50))
    except (TypeError, ValueError):
        return jsonify({"error": "rate_per_kg_day must be numeric."}), 400
    if not name or storage_type not in ("ambient", "cold", "dry", "controlled") or status not in ("active", "inactive", "full") or rate < 0:
        return jsonify({"error": "Invalid zone fields."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        _db_exec(
            conn,
            "UPDATE warehouse_zones SET name=%s, storage_type=%s, rate_per_kg_day=%s, status=%s, updated_at=NOW() WHERE id::text=%s",
            "UPDATE warehouse_zones SET name=?, storage_type=?, rate_per_kg_day=?, status=?, updated_at=datetime('now') WHERE id=?",
            (name, storage_type, rate, status, str(zone_id)),
        )
        conn.commit()
        return jsonify({"ok": True, "zone_id": str(zone_id)})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/racks/<rack_id>/status", methods=["POST"])
def api_admin_rack_status(rack_id):
    err = _require_real_admin_json()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    status = str(data.get("status") or "").strip().lower()
    if status not in ("available", "maintenance"):
        return jsonify({"error": "status must be available or maintenance."}), 400
    conn = None
    try:
        conn = get_agristore_connection()
        _db_exec(
            conn,
            "UPDATE warehouse_racks SET status=%s, updated_at=NOW() WHERE id::text=%s",
            "UPDATE warehouse_racks SET status=?, updated_at=datetime('now') WHERE id=?",
            (status, str(rack_id)),
        )
        conn.commit()
        return jsonify({"ok": True, "rack_id": str(rack_id), "status": status})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/agristore/farmer")
def agristore_farmer_portal():
    """Authenticated Farmer Portal for Discovery, Bookings, Storage Lots & QR."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    return render_template(
        "agristore_farmer.html",
        username=session.get("username", "Farmer"),
        farmer_ref=_anonymized_farmer_ref(session.get("user_id")),
        is_farmer_preview=bool(session.get("is_admin") and session.get("agristore_preview_role") == "farmer"),
    )


@warehouse_bp.route("/api/agristore/farmer/warehouses")
def api_farmer_warehouses():
    """Discover active warehouses, storage rates, and available capacity."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if not is_agristore_db_configured():
        return jsonify({"warehouses": []})

    conn = None
    try:
        conn = get_agristore_connection()
        whs = _db_fetchall(
            conn,
            "SELECT id::text AS id, code, name, location, district, state FROM warehouses WHERE status = 'active' ORDER BY name",
            "SELECT id, code, name, location, district, state FROM warehouses WHERE status = 'active' ORDER BY name",
        )
        zones = _db_fetchall(
            conn,
            """
            SELECT z.id::text AS id, z.warehouse_id::text AS warehouse_id, z.zone_code, z.name, z.storage_type,
                   COALESCE(z.rate_per_kg_day, 0.50) AS rate_per_kg_day,
                   COALESCE(c.total_capacity_kg, z.max_capacity_kg) AS total_capacity_kg,
                   COALESCE(c.reserved_kg, 0) AS reserved_kg,
                   COALESCE(c.occupied_kg, 0) AS occupied_kg
            FROM warehouse_zones z
            LEFT JOIN warehouse_capacity c ON c.zone_id = z.id AND c.warehouse_id = z.warehouse_id
            WHERE z.status = 'active'
            ORDER BY z.zone_code
            """,
            """
            SELECT z.id, z.warehouse_id, z.zone_code, z.name, z.storage_type,
                   COALESCE(z.rate_per_kg_day, 0.50) AS rate_per_kg_day,
                   COALESCE(c.total_capacity_kg, z.max_capacity_kg) AS total_capacity_kg,
                   COALESCE(c.reserved_kg, 0) AS reserved_kg,
                   COALESCE(c.occupied_kg, 0) AS occupied_kg
            FROM warehouse_zones z
            LEFT JOIN warehouse_capacity c ON c.zone_id = z.id AND c.warehouse_id = z.warehouse_id
            WHERE z.status = 'active'
            ORDER BY z.zone_code
            """,
        )
        z_map = {}
        for z in zones:
            tot = float(z["total_capacity_kg"] or 0)
            res = float(z["reserved_kg"] or 0)
            occ = float(z["occupied_kg"] or 0)
            z["available_kg"] = round(max(0.0, tot - res - occ), 2)
            z["rate_per_kg_day"] = float(z["rate_per_kg_day"] or 0.50)
            z_map.setdefault(str(z["warehouse_id"]), []).append(z)
        for w in whs:
            w["zones"] = z_map.get(str(w["id"]), [])
        return jsonify({"warehouses": whs})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/bookings", methods=["GET", "POST"])
def api_farmer_bookings():
    """List or create bookings scoped strictly to the authenticated farmer."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid = session.get("user_id")
    if not str(uid).isdigit():
        # Admin previewing farmer uses synthetic numeric id 1 if needed, or return empty on GET
        uid_int = 1 if session.get("is_admin") else None
    else:
        uid_int = int(uid)
    if uid_int is None:
        return jsonify({"error": "Valid farmer user account required."}), 403

    conn = None
    try:
        conn = get_agristore_connection()
        if request.method == "GET":
            rows = _db_fetchall(
                conn,
                """
                SELECT b.id::text AS id, b.booking_ref, b.warehouse_id::text AS warehouse_id, b.zone_id::text AS zone_id,
                       b.commodity, b.requested_kg, b.start_date::text AS start_date, b.end_date::text AS end_date, b.status,
                       w.name AS warehouse_name, z.name AS zone_name, z.storage_type,
                       i.status AS intake_status, i.net_weight_kg
                FROM warehouse_bookings b
                JOIN warehouses w ON w.id = b.warehouse_id
                LEFT JOIN warehouse_zones z ON z.id = b.zone_id
                LEFT JOIN warehouse_intakes i ON i.booking_id = b.id
                WHERE b.farmer_user_id = %s
                ORDER BY b.created_at DESC
                """,
                """
                SELECT b.id, b.booking_ref, b.warehouse_id, b.zone_id,
                       b.commodity, b.requested_kg, b.start_date, b.end_date, b.status,
                       w.name AS warehouse_name, z.name AS zone_name, z.storage_type,
                       i.status AS intake_status, i.net_weight_kg
                FROM warehouse_bookings b
                JOIN warehouses w ON w.id = b.warehouse_id
                LEFT JOIN warehouse_zones z ON z.id = b.zone_id
                LEFT JOIN warehouse_intakes i ON i.booking_id = b.id
                WHERE b.farmer_user_id = ?
                ORDER BY b.created_at DESC
                """,
                (uid_int,),
            )
            return jsonify({"bookings": rows})

        # POST create booking
        data = request.get_json(silent=True) or {}
        warehouse_id = str(data.get("warehouse_id") or "").strip()
        zone_id = str(data.get("zone_id") or "").strip()
        commodity = str(data.get("commodity") or "").strip()
        start_date = str(data.get("start_date") or "").strip()
        end_date = str(data.get("end_date") or "").strip() or None
        try:
            requested_kg = float(data.get("requested_kg") or 0)
        except (TypeError, ValueError):
            return jsonify({"error": "requested_kg must be a number."}), 400

        if not (warehouse_id and zone_id and commodity and start_date) or requested_kg <= 0:
            return jsonify({"error": "warehouse_id, zone_id, commodity, start_date, and positive requested_kg are required."}), 400
        try:
            sd = date.fromisoformat(start_date)
            if end_date and date.fromisoformat(end_date) < sd:
                return jsonify({"error": "end_date cannot be earlier than start_date."}), 400
        except ValueError:
            return jsonify({"error": "Invalid date format (expected YYYY-MM-DD)."}), 400

        wh = _db_fetchall(
            conn,
            "SELECT status FROM warehouses WHERE id::text = %s",
            "SELECT status FROM warehouses WHERE id = ?",
            (warehouse_id,),
        )
        if not wh or wh[0]["status"] != "active":
            return jsonify({"error": "Warehouse is inactive or unavailable for bookings."}), 400

        cap = _db_fetchall(
            conn,
            """
            SELECT COALESCE(c.total_capacity_kg, z.max_capacity_kg) AS total_kg,
                   COALESCE(c.reserved_kg, 0) AS reserved_kg,
                   COALESCE(c.occupied_kg, 0) AS occupied_kg,
                   z.status AS zone_status
            FROM warehouse_zones z
            LEFT JOIN warehouse_capacity c ON c.zone_id = z.id AND c.warehouse_id = z.warehouse_id
            WHERE z.id::text = %s AND z.warehouse_id::text = %s
            """,
            """
            SELECT COALESCE(c.total_capacity_kg, z.max_capacity_kg) AS total_kg,
                   COALESCE(c.reserved_kg, 0) AS reserved_kg,
                   COALESCE(c.occupied_kg, 0) AS occupied_kg,
                   z.status AS zone_status
            FROM warehouse_zones z
            LEFT JOIN warehouse_capacity c ON c.zone_id = z.id AND c.warehouse_id = z.warehouse_id
            WHERE z.id = ? AND z.warehouse_id = ?
            """,
            (zone_id, warehouse_id),
        )
        if not cap or cap[0]["zone_status"] != "active":
            return jsonify({"error": "Selected zone is not active in this warehouse."}), 400
        avail = float(cap[0]["total_kg"]) - float(cap[0]["reserved_kg"]) - float(cap[0]["occupied_kg"])
        if requested_kg > avail:
            return jsonify({"error": f"Insufficient capacity in zone (available: {round(avail, 2)} kg)."}), 400

        bk_id = new_uuid()
        bk_ref = f"BK-{secrets.token_hex(3).upper()}"
        _db_exec(
            conn,
            "INSERT INTO warehouse_bookings (id, booking_ref, warehouse_id, zone_id, farmer_user_id, commodity, requested_kg, start_date, end_date, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')",
            "INSERT INTO warehouse_bookings (id, booking_ref, warehouse_id, zone_id, farmer_user_id, commodity, requested_kg, start_date, end_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
            (bk_id, bk_ref, warehouse_id, zone_id, uid_int, commodity, requested_kg, start_date, end_date),
        )
        conn.commit()
        return jsonify({"ok": True, "booking_id": bk_id, "booking_ref": bk_ref, "status": "pending"}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/bookings/<booking_id>/cancel", methods=["POST"])
def api_farmer_cancel_booking(booking_id):
    """Cancel own booking and transactionally release reserved capacity if confirmed."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid = session.get("user_id")
    uid_int = 1 if (not str(uid).isdigit() and session.get("is_admin")) else (int(uid) if str(uid).isdigit() else None)
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            "SELECT id::text AS id, warehouse_id::text AS warehouse_id, zone_id::text AS zone_id, farmer_user_id, requested_kg, status FROM warehouse_bookings WHERE id::text = %s",
            "SELECT id, warehouse_id, zone_id, farmer_user_id, requested_kg, status FROM warehouse_bookings WHERE id = ?",
            (str(booking_id),),
        )
        if not rows:
            return jsonify({"error": "Booking not found."}), 404
        bk = rows[0]
        if int(bk["farmer_user_id"]) != uid_int:
            return jsonify({"error": "Forbidden: cannot cancel another farmer's booking."}), 403
        if bk["status"] in ("cancelled", "completed"):
            return jsonify({"error": f"Booking is already {bk['status']}."}), 400

        if bk["status"] == "confirmed":
            data = request.get_json(silent=True) or {}
            reason = str(data.get("reason") or "").strip()
            if not reason:
                return jsonify({"error": "Confirmed bookings require a mandatory cancellation reason and Operator approval."}), 400
            existing_req = _db_fetchall(
                conn,
                "SELECT id::text AS id FROM cancellation_requests WHERE legacy_booking_id::text = %s AND status = 'pending'",
                "SELECT id FROM cancellation_requests WHERE legacy_booking_id = ? AND status = 'pending'",
                (str(booking_id),),
            )
            if existing_req:
                return jsonify({"error": "A cancellation request is already pending Operator approval."}), 409
            req_id = new_uuid()
            _db_exec(
                conn,
                "INSERT INTO cancellation_requests (id, legacy_booking_id, requested_by_farmer_id, reason, status) VALUES (%s, %s, %s, %s, 'pending')",
                "INSERT INTO cancellation_requests (id, legacy_booking_id, requested_by_farmer_id, reason, status) VALUES (?, ?, ?, ?, 'pending')",
                (req_id, str(booking_id), uid_int, reason),
            )
            conn.commit()
            _log_access(conn, None, uid_int, "farmer", "cancellation_requested", "warehouse_booking", str(booking_id), "allowed")
            return jsonify({"ok": True, "status": "cancel_requested", "cancellation_request_id": req_id}), 202

        _db_exec(
            conn,
            "UPDATE warehouse_bookings SET status = 'cancelled', updated_at = NOW() WHERE id::text = %s",
            "UPDATE warehouse_bookings SET status = 'cancelled', updated_at = datetime('now') WHERE id = ?",
            (str(booking_id),),
        )
        conn.commit()
        return jsonify({"ok": True, "status": "cancelled"})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/bookings/<booking_id>/decision", methods=["POST"])
def api_booking_decision(booking_id):
    """Approve (confirm + reserve capacity) or reject a pending booking (Admin or assigned Operator)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    decision = str(data.get("decision") or "").strip().lower()
    if decision not in ("approve", "reject"):
        return jsonify({"error": "decision must be 'approve' or 'reject'."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT b.id::text AS id, b.warehouse_id::text AS warehouse_id, b.zone_id::text AS zone_id,
                   b.requested_kg, b.status, w.status AS wh_status
            FROM warehouse_bookings b
            JOIN warehouses w ON w.id = b.warehouse_id
            WHERE b.id::text = %s
            """,
            """
            SELECT b.id, b.warehouse_id, b.zone_id, b.requested_kg, b.status, w.status AS wh_status
            FROM warehouse_bookings b
            JOIN warehouses w ON w.id = b.warehouse_id
            WHERE b.id = ?
            """,
            (str(booking_id),),
        )
        if not rows:
            return jsonify({"error": "Booking not found."}), 404
        bk = rows[0]
        if not is_admin and str(bk["warehouse_id"]) not in assigned_ids:
            return jsonify({"error": "Forbidden: warehouse not assigned to operator."}), 403
        if bk["status"] != "pending":
            return jsonify({"error": f"Booking already {bk['status']}."}), 400

        if decision == "reject":
            _db_exec(
                conn,
                "UPDATE warehouse_bookings SET status = 'cancelled', updated_at = NOW() WHERE id::text = %s",
                "UPDATE warehouse_bookings SET status = 'cancelled', updated_at = datetime('now') WHERE id = ?",
                (str(booking_id),),
            )
            conn.commit()
            _log_access(conn, None, session.get("user_id"), role_name, "booking_rejected", "warehouse_booking", str(booking_id), "allowed")
            return jsonify({"ok": True, "status": "cancelled"})

        if bk["wh_status"] != "active":
            return jsonify({"error": "Cannot approve booking for inactive warehouse."}), 400

        req_kg = float(bk["requested_kg"])
        if bk["zone_id"]:
            caps = _db_fetchall(
                conn,
                "SELECT total_capacity_kg, reserved_kg, occupied_kg FROM warehouse_capacity WHERE warehouse_id::text = %s AND zone_id::text = %s FOR UPDATE",
                "SELECT total_capacity_kg, reserved_kg, occupied_kg FROM warehouse_capacity WHERE warehouse_id = ? AND zone_id = ?",
                (bk["warehouse_id"], bk["zone_id"]),
            )
            if not caps:
                return jsonify({"error": "Zone capacity record not found."}), 400
            c = caps[0]
            avail = float(c["total_capacity_kg"]) - float(c["reserved_kg"]) - float(c["occupied_kg"])
            if req_kg > avail:
                return jsonify({"error": f"Insufficient capacity to approve (available: {round(avail, 2)} kg)."}), 400
            _db_exec(
                conn,
                "UPDATE warehouse_capacity SET reserved_kg = reserved_kg + %s, updated_at = NOW() WHERE warehouse_id::text = %s AND zone_id::text = %s",
                "UPDATE warehouse_capacity SET reserved_kg = reserved_kg + ?, updated_at = datetime('now') WHERE warehouse_id = ? AND zone_id = ?",
                (req_kg, bk["warehouse_id"], bk["zone_id"]),
            )

        _db_exec(
            conn,
            "UPDATE warehouse_bookings SET status = 'confirmed', updated_at = NOW() WHERE id::text = %s AND status = 'pending'",
            "UPDATE warehouse_bookings SET status = 'confirmed', updated_at = datetime('now') WHERE id = ? AND status = 'pending'",
            (str(booking_id),),
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), role_name, "booking_approved", "warehouse_booking", str(booking_id), "allowed")
        return jsonify({"ok": True, "status": "confirmed"})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


# ============================================================
# DAY 3: INTAKE, WEIGHING, INSPECTION, ALLOCATION, LOT & QR
# ============================================================

@warehouse_bp.route("/agristore/operator/intake")
def agristore_operator_intake():
    """Operator Intake, Weighing, Inspection & Storage Allocation Portal."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    authorized, is_admin, _, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden: active warehouse operator assignment or Platform Admin required."}), 403
    return render_template(
        "agristore_intake.html",
        username=session.get("username", "Operator"),
        is_admin=is_admin,
        role_name=role_name,
    )


@warehouse_bp.route("/api/agristore/intake/dashboard")
def api_intake_dashboard():
    """Return approved bookings awaiting intake and intake workflow queues."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403
    if not is_agristore_db_configured():
        return jsonify({"approved_bookings": [], "intakes": [], "today": date.today().isoformat()})

    conn = None
    try:
        conn = get_agristore_connection()
        bookings = _db_fetchall(
            conn,
            """
            SELECT b.id::text AS id, b.booking_ref, b.warehouse_id::text AS warehouse_id, b.zone_id::text AS zone_id,
                   b.farmer_user_id, b.commodity, b.requested_kg, b.start_date::text AS start_date, b.status,
                   w.name AS warehouse_name, w.code AS warehouse_code, z.name AS zone_name, z.storage_type
            FROM warehouse_bookings b
            JOIN warehouses w ON w.id = b.warehouse_id
            LEFT JOIN warehouse_zones z ON z.id = b.zone_id
            LEFT JOIN warehouse_intakes i ON i.booking_id = b.id
            WHERE b.status = 'confirmed' AND i.id IS NULL
            ORDER BY b.start_date ASC
            """,
            """
            SELECT b.id, b.booking_ref, b.warehouse_id, b.zone_id,
                   b.farmer_user_id, b.commodity, b.requested_kg, b.start_date, b.status,
                   w.name AS warehouse_name, w.code AS warehouse_code, z.name AS zone_name, z.storage_type
            FROM warehouse_bookings b
            JOIN warehouses w ON w.id = b.warehouse_id
            LEFT JOIN warehouse_zones z ON z.id = b.zone_id
            LEFT JOIN warehouse_intakes i ON i.booking_id = b.id
            WHERE b.status = 'confirmed' AND i.id IS NULL
            ORDER BY b.start_date ASC
            """,
        )
        intakes = _db_fetchall(
            conn,
            """
            SELECT i.id::text AS id, i.intake_ref, i.booking_id::text AS booking_id, i.warehouse_id::text AS warehouse_id,
                   i.zone_id::text AS zone_id, i.rack_id::text AS rack_id, i.farmer_user_id, i.product_name,
                   i.product_category, i.bag_count, i.gross_weight_kg, i.tare_weight_kg, i.net_weight_kg,
                   i.status, i.arrived_at::text AS arrived_at, w.name AS warehouse_name,
                   l.id::text AS lot_id, l.lot_code, r.receipt_no
            FROM warehouse_intakes i
            JOIN warehouses w ON w.id = i.warehouse_id
            LEFT JOIN storage_lots l ON l.intake_id = i.id
            LEFT JOIN storage_receipts r ON r.intake_id = i.id
            ORDER BY i.created_at DESC
            """,
            """
            SELECT i.id, i.intake_ref, i.booking_id, i.warehouse_id,
                   i.zone_id, i.rack_id, i.farmer_user_id, i.product_name,
                   i.product_category, i.bag_count, i.gross_weight_kg, i.tare_weight_kg, i.net_weight_kg,
                   i.status, i.arrived_at, w.name AS warehouse_name,
                   l.id AS lot_id, l.lot_code, r.receipt_no
            FROM warehouse_intakes i
            JOIN warehouses w ON w.id = i.warehouse_id
            LEFT JOIN storage_lots l ON l.intake_id = i.id
            LEFT JOIN storage_receipts r ON r.intake_id = i.id
            ORDER BY i.created_at DESC
            """,
        )
        if not is_admin:
            bookings = [b for b in bookings if str(b["warehouse_id"]) in assigned_ids]
            intakes = [i for i in intakes if str(i["warehouse_id"]) in assigned_ids]

        for b in bookings:
            b["farmer_ref"] = _anonymized_farmer_ref(b.get("farmer_user_id"))
        for i in intakes:
            i["farmer_ref"] = _anonymized_farmer_ref(i.get("farmer_user_id"))

        return jsonify({
            "today": date.today().isoformat(),
            "approved_bookings": bookings,
            "intakes": intakes,
        })
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/intake/start", methods=["POST"])
def api_intake_start():
    """Verify approved booking + farmer ownership, record arrival & weighing."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    booking_id = str(data.get("booking_id") or "").strip()
    product_name = str(data.get("product_name") or "").strip()
    product_category = str(data.get("product_category") or "Grain").strip()
    vehicle_ref = str(data.get("vehicle_ref") or "").strip()
    operator_notes = str(data.get("operator_notes") or "").strip()
    excess_approved = bool(data.get("excess_approved"))
    excess_reason = str(data.get("excess_reason") or "").strip()
    try:
        farmer_verify_id = int(data.get("farmer_user_id") or 0)
        bag_count = int(data.get("bag_count") or 0)
        gross_kg = float(data.get("gross_weight_kg") or 0)
        tare_kg = float(data.get("tare_weight_kg") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "Numeric farmer_user_id, bag_count, gross_weight_kg, and tare_weight_kg required."}), 400

    if not booking_id or gross_kg <= 0 or tare_kg < 0 or bag_count < 0:
        return jsonify({"error": "booking_id, positive gross_weight_kg, and non-negative tare_weight_kg/bag_count required."}), 400
    net_kg = round(gross_kg - tare_kg, 2)
    if net_kg <= 0:
        return jsonify({"error": "Net weight (Gross - Tare) must be greater than zero."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        bks = _db_fetchall(
            conn,
            "SELECT id::text AS id, warehouse_id::text AS warehouse_id, zone_id::text AS zone_id, farmer_user_id, commodity, requested_kg, status FROM warehouse_bookings WHERE id::text = %s",
            "SELECT id, warehouse_id, zone_id, farmer_user_id, commodity, requested_kg, status FROM warehouse_bookings WHERE id = ?",
            (booking_id,),
        )
        if not bks:
            return jsonify({"error": "Booking not found."}), 404
        bk = bks[0]
        if not is_admin and str(bk["warehouse_id"]) not in assigned_ids:
            _log_access(conn, None, session.get("user_id"), role_name, "intake_unauthorized_wh", "warehouse_booking", booking_id, "denied")
            return jsonify({"error": "Forbidden: booking belongs to an unassigned warehouse."}), 403
        if bk["status"] != "confirmed":
            return jsonify({"error": f"Booking status is '{bk['status']}'. Only approved ('confirmed') bookings can enter intake."}), 400
        if farmer_verify_id != int(bk["farmer_user_id"]):
            return jsonify({"error": "Farmer verification failed: farmer_user_id does not match booking owner."}), 400

        existing = _db_fetchall(
            conn,
            "SELECT id::text AS id FROM warehouse_intakes WHERE booking_id::text = %s",
            "SELECT id FROM warehouse_intakes WHERE booking_id = ?",
            (booking_id,),
        )
        if existing:
            return jsonify({"error": "Duplicate intake rejected: an intake record already exists for this booking."}), 409

        req_kg = float(bk["requested_kg"])
        is_excess = net_kg > req_kg
        if is_excess and (not excess_approved or not excess_reason):
            return jsonify({
                "error": f"Net weight ({net_kg} kg) exceeds approved booking ({req_kg} kg). Explicit excess exception approval and reason are required."
            }), 400

        intake_id = new_uuid()
        intake_ref = f"INT-{secrets.token_hex(3).upper()}"
        op_uid = int(session.get("user_id")) if str(session.get("user_id")).isdigit() else None
        prod_final = product_name or bk["commodity"]

        _db_exec(
            conn,
            """
            INSERT INTO warehouse_intakes
            (id, intake_ref, booking_id, warehouse_id, zone_id, farmer_user_id, operator_user_id, product_name,
             product_category, vehicle_ref, bag_count, gross_weight_kg, tare_weight_kg, net_weight_kg,
             excess_exception, excess_reason, status, operator_notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending_inspection', %s)
            """,
            """
            INSERT INTO warehouse_intakes
            (id, intake_ref, booking_id, warehouse_id, zone_id, farmer_user_id, operator_user_id, product_name,
             product_category, vehicle_ref, bag_count, gross_weight_kg, tare_weight_kg, net_weight_kg,
             excess_exception, excess_reason, status, operator_notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_inspection', ?)
            """,
            (intake_id, intake_ref, booking_id, bk["warehouse_id"], bk["zone_id"], int(bk["farmer_user_id"]),
             op_uid, prod_final, product_category, vehicle_ref, bag_count, gross_kg, tare_kg, net_kg,
             bool(is_excess) if not isinstance(conn, sqlite3.Connection) else (1 if is_excess else 0),
             excess_reason or None, operator_notes or None),
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), role_name, "intake_initiated_weighed", "warehouse_intake", intake_id, "allowed")
        if is_excess:
            _log_access(conn, None, session.get("user_id"), role_name, "excess_weight_exception", "warehouse_intake", intake_id, "allowed")

        return jsonify({
            "ok": True,
            "intake_id": intake_id,
            "intake_ref": intake_ref,
            "net_weight_kg": net_kg,
            "status": "pending_inspection",
        }), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/intake/<intake_id>/inspect", methods=["POST"])
def api_intake_inspect(intake_id):
    """Record Quality Inspection outcome for an arrived intake."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    outcome = str(data.get("outcome") or "").strip().lower()
    grade = str(data.get("quality_grade") or "Standard").strip()
    condition = str(data.get("quality_condition") or "Good").strip()
    pest_status = str(data.get("pest_status") or "None").strip()
    visible_damage = str(data.get("visible_damage") or "None").strip()
    contamination = str(data.get("contamination_notes") or "None").strip()
    remarks = str(data.get("remarks") or "").strip()
    try:
        moisture_pct = float(data.get("moisture_pct"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid numeric moisture_pct required."}), 400

    if moisture_pct < 0 or moisture_pct > 100:
        return jsonify({"error": "moisture_pct must be between 0 and 100."}), 400
    if outcome not in ("accepted", "accepted_with_warning", "rejected", "requires_reinspection"):
        return jsonify({"error": "Invalid inspection outcome."}), 400
    if outcome == "rejected" and not remarks:
        return jsonify({"error": "Rejection remarks/reason are required when outcome is rejected."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            "SELECT i.id::text AS id, i.warehouse_id::text AS warehouse_id, i.booking_id::text AS booking_id, i.status, b.zone_id::text AS b_zone_id, b.requested_kg FROM warehouse_intakes i JOIN warehouse_bookings b ON b.id = i.booking_id WHERE i.id::text = %s",
            "SELECT i.id, i.warehouse_id, i.booking_id, i.status, b.zone_id AS b_zone_id, b.requested_kg FROM warehouse_intakes i JOIN warehouse_bookings b ON b.id = i.booking_id WHERE i.id = ?",
            (str(intake_id),),
        )
        if not rows:
            return jsonify({"error": "Intake record not found."}), 404
        intake = rows[0]
        if not is_admin and str(intake["warehouse_id"]) not in assigned_ids:
            return jsonify({"error": "Forbidden: warehouse not assigned to operator."}), 403
        if intake["status"] not in ("pending_inspection", "reinspection"):
            return jsonify({"error": f"Cannot inspect intake in status '{intake['status']}'."}), 400

        insp_id = new_uuid()
        insp_uid = int(session.get("user_id")) if str(session.get("user_id")).isdigit() else None
        passed_val = outcome in ("accepted", "accepted_with_warning")
        next_status = "inspected" if passed_val else ("rejected" if outcome == "rejected" else "reinspection")

        _db_exec(
            conn,
            """
            INSERT INTO storage_inspections
            (id, intake_id, warehouse_id, inspector_user_id, moisture_pct, pest_status, quality_grade,
             quality_condition, visible_damage, contamination_notes, outcome, passed, remarks)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            """
            INSERT INTO storage_inspections
            (id, intake_id, warehouse_id, inspector_user_id, moisture_pct, pest_status, quality_grade,
             quality_condition, visible_damage, contamination_notes, outcome, passed, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (insp_id, str(intake_id), intake["warehouse_id"], insp_uid, moisture_pct, pest_status, grade,
             condition, visible_damage, contamination, outcome,
             passed_val if not isinstance(conn, sqlite3.Connection) else (1 if passed_val else 0),
             remarks or None),
        )
        _db_exec(
            conn,
            "UPDATE warehouse_intakes SET status = %s, updated_at = NOW() WHERE id::text = %s",
            "UPDATE warehouse_intakes SET status = ?, updated_at = datetime('now') WHERE id = ?",
            (next_status, str(intake_id)),
        )
        if outcome == "rejected":
            if intake["b_zone_id"]:
                _db_exec(
                    conn,
                    "UPDATE warehouse_capacity SET reserved_kg = GREATEST(0, reserved_kg - %s), updated_at = NOW() WHERE warehouse_id::text = %s AND zone_id::text = %s",
                    "UPDATE warehouse_capacity SET reserved_kg = MAX(0, reserved_kg - ?), updated_at = datetime('now') WHERE warehouse_id = ? AND zone_id = ?",
                    (float(intake["requested_kg"]), intake["warehouse_id"], intake["b_zone_id"]),
                )
            _db_exec(
                conn,
                "UPDATE warehouse_bookings SET status = 'cancelled', updated_at = NOW() WHERE id::text = %s",
                "UPDATE warehouse_bookings SET status = 'cancelled', updated_at = datetime('now') WHERE id = ?",
                (intake["booking_id"],),
            )

        conn.commit()
        _log_access(conn, None, session.get("user_id"), role_name, f"inspection_{outcome}", "storage_inspection", insp_id, "allowed")
        return jsonify({"ok": True, "inspection_id": insp_id, "outcome": outcome, "intake_status": next_status})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/intake/<intake_id>/allocate", methods=["POST"])
def api_intake_allocate(intake_id):
    """Transactionally allocate Zone/Rack, create Storage Lot, QR token, Receipt & update Inventory."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    zone_id = str(data.get("zone_id") or "").strip()
    rack_id = str(data.get("rack_id") or "").strip()
    if not (zone_id and rack_id):
        return jsonify({"error": "zone_id and rack_id are required."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        intakes = _db_fetchall(
            conn,
            """
            SELECT i.id::text AS id, i.intake_ref, i.booking_id::text AS booking_id, i.warehouse_id::text AS warehouse_id,
                   i.farmer_user_id, i.product_name, i.product_category, i.bag_count, i.net_weight_kg, i.status,
                   b.zone_id::text AS b_zone_id, b.requested_kg, b.start_date::text AS b_start_date, b.end_date::text AS b_end_date, w.status AS wh_status
            FROM warehouse_intakes i
            JOIN warehouse_bookings b ON b.id = i.booking_id
            JOIN warehouses w ON w.id = i.warehouse_id
            WHERE i.id::text = %s
            """,
            """
            SELECT i.id, i.intake_ref, i.booking_id, i.warehouse_id,
                   i.farmer_user_id, i.product_name, i.product_category, i.bag_count, i.net_weight_kg, i.status,
                   b.zone_id AS b_zone_id, b.requested_kg, b.start_date AS b_start_date, b.end_date AS b_end_date, w.status AS wh_status
            FROM warehouse_intakes i
            JOIN warehouse_bookings b ON b.id = i.booking_id
            JOIN warehouses w ON w.id = i.warehouse_id
            WHERE i.id = ?
            """,
            (str(intake_id),),
        )
        if not intakes:
            return jsonify({"error": "Intake record not found."}), 404
        intake = intakes[0]
        wh_id = str(intake["warehouse_id"])
        if not is_admin and wh_id not in assigned_ids:
            return jsonify({"error": "Forbidden: cross-warehouse allocation denied."}), 403
        if intake["wh_status"] != "active":
            return jsonify({"error": "Warehouse is not active."}), 400
        if intake["status"] != "inspected":
            return jsonify({"error": f"Intake must pass inspection before allocation (current status: '{intake['status']}')."}), 400

        # Verify zone & rack belong to this warehouse and are usable
        racks = _db_fetchall(
            conn,
            "SELECT r.id::text AS id, r.warehouse_id::text AS warehouse_id, r.zone_id::text AS zone_id, r.rack_code, r.capacity_kg, r.status, z.status AS z_status, z.storage_type FROM warehouse_racks r JOIN warehouse_zones z ON z.id = r.zone_id WHERE r.id::text = %s",
            "SELECT r.id, r.warehouse_id, r.zone_id, r.rack_code, r.capacity_kg, r.status, z.status AS z_status, z.storage_type FROM warehouse_racks r JOIN warehouse_zones z ON z.id = r.zone_id WHERE r.id = ?",
            (rack_id,),
        )
        if not racks:
            return jsonify({"error": "Selected rack not found."}), 404
        rk = racks[0]
        if str(rk["warehouse_id"]) != wh_id or str(rk["zone_id"]) != zone_id:
            return jsonify({"error": "Cross-warehouse or cross-zone rack allocation is forbidden."}), 400
        if rk["status"] == "maintenance" or rk["z_status"] != "active":
            return jsonify({"error": "Selected rack or zone is blocked/inactive."}), 400

        net_kg = float(intake["net_weight_kg"])
        occ_rows = _db_fetchall(
            conn,
            "SELECT COALESCE(SUM(si.quantity_kg), 0) AS occ FROM storage_items si JOIN storage_lots sl ON sl.id = si.lot_id WHERE COALESCE(si.rack_id::text, sl.rack_id::text) = %s AND sl.status IN ('active', 'partial_withdrawn')",
            "SELECT COALESCE(SUM(si.quantity_kg), 0) AS occ FROM storage_items si JOIN storage_lots sl ON sl.id = si.lot_id WHERE COALESCE(si.rack_id, sl.rack_id) = ? AND sl.status IN ('active', 'partial_withdrawn')",
            (rack_id,),
        )
        rk_occ = float(occ_rows[0]["occ"] or 0)
        rk_cap = float(rk["capacity_kg"] or 0)
        if rk_occ + net_kg > rk_cap:
            return jsonify({"error": f"Insufficient rack capacity in {rk['rack_code']} (available: {round(max(0, rk_cap - rk_occ), 2)} kg)."}), 400

        # Release booking reservation (from booking's zone if set) and check target zone capacity
        if intake["b_zone_id"]:
            _db_exec(
                conn,
                "UPDATE warehouse_capacity SET reserved_kg = GREATEST(0, reserved_kg - %s) WHERE warehouse_id::text = %s AND zone_id::text = %s",
                "UPDATE warehouse_capacity SET reserved_kg = MAX(0, reserved_kg - ?) WHERE warehouse_id = ? AND zone_id = ?",
                (float(intake["requested_kg"]), wh_id, intake["b_zone_id"]),
            )
        zcaps = _db_fetchall(
            conn,
            "SELECT total_capacity_kg, reserved_kg, occupied_kg FROM warehouse_capacity WHERE warehouse_id::text = %s AND zone_id::text = %s FOR UPDATE",
            "SELECT total_capacity_kg, reserved_kg, occupied_kg FROM warehouse_capacity WHERE warehouse_id = ? AND zone_id = ?",
            (wh_id, zone_id),
        )
        if not zcaps:
            raise ValueError("Target zone capacity row not found.")
        zc = zcaps[0]
        if float(zc["occupied_kg"]) + float(zc["reserved_kg"]) + net_kg > float(zc["total_capacity_kg"]):
            raise ValueError("Insufficient zone capacity for net weight.")
        _db_exec(
            conn,
            "UPDATE warehouse_capacity SET occupied_kg = occupied_kg + %s, updated_at = NOW() WHERE warehouse_id::text = %s AND zone_id::text = %s",
            "UPDATE warehouse_capacity SET occupied_kg = occupied_kg + ?, updated_at = datetime('now') WHERE warehouse_id = ? AND zone_id = ?",
            (net_kg, wh_id, zone_id),
        )

        # Latest inspection
        insps = _db_fetchall(
            conn,
            "SELECT id::text AS id, outcome, quality_grade FROM storage_inspections WHERE intake_id::text = %s ORDER BY inspected_at DESC LIMIT 1",
            "SELECT id, outcome, quality_grade FROM storage_inspections WHERE intake_id = ? ORDER BY inspected_at DESC LIMIT 1",
            (str(intake_id),),
        )
        insp_id = insps[0]["id"] if insps else None
        insp_outcome = insps[0]["outcome"] if insps else "accepted"
        grade = insps[0]["quality_grade"] if insps else "Standard"

        lot_id = new_uuid()
        lot_code = f"LOT-{secrets.token_hex(4).upper()}"
        lot_qr_token = generate_storage_lot_qr_token()
        op_uid = int(session.get("user_id")) if str(session.get("user_id")).isdigit() else None
        op_ref = f"OP-{op_uid:04d}" if op_uid else "ADMIN"

        _db_exec(
            conn,
            """
            INSERT INTO storage_lots
            (id, lot_code, lot_qr_token, warehouse_id, zone_id, rack_id, booking_id, intake_id, farmer_user_id,
             commodity, product_category, grade, initial_quantity_kg, remaining_quantity_kg, remaining_bags, inspection_id,
             created_by_operator_id, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'active')
            """,
            """
            INSERT INTO storage_lots
            (id, lot_code, lot_qr_token, warehouse_id, zone_id, rack_id, booking_id, intake_id, farmer_user_id,
             commodity, product_category, grade, initial_quantity_kg, remaining_quantity_kg, remaining_bags, inspection_id,
             created_by_operator_id, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
            """,
            (lot_id, lot_code, lot_qr_token, wh_id, zone_id, rack_id, intake["booking_id"], str(intake_id),
             int(intake["farmer_user_id"]), intake["product_name"], intake["product_category"], grade,
             net_kg, net_kg, int(intake["bag_count"] or 0), insp_id, op_uid),
        )
        _db_exec(
            conn,
            "INSERT INTO storage_items (id, lot_id, rack_id, item_name, quantity_kg, bag_count) VALUES (%s, %s, %s, %s, %s, %s)",
            "INSERT INTO storage_items (id, lot_id, rack_id, item_name, quantity_kg, bag_count) VALUES (?, ?, ?, ?, ?, ?)",
            (new_uuid(), lot_id, rack_id, intake["product_name"], net_kg, int(intake["bag_count"] or 0)),
        )
        _db_exec(
            conn,
            "INSERT INTO storage_movements (id, lot_id, warehouse_id, to_zone_id, movement_type, quantity_kg, operator_user_id, notes) VALUES (%s, %s, %s, %s, 'intake', %s, %s, %s)",
            "INSERT INTO storage_movements (id, lot_id, warehouse_id, to_zone_id, movement_type, quantity_kg, operator_user_id, notes) VALUES (?, ?, ?, ?, 'intake', ?, ?, ?)",
            (new_uuid(), lot_id, wh_id, zone_id, net_kg, op_uid, f"Intake {intake['intake_ref']} -> Rack {rk['rack_code']}"),
        )
        new_rk_status = "full" if (rk_occ + net_kg >= rk_cap) else "partial"
        _db_exec(
            conn,
            "UPDATE warehouse_racks SET status = %s, updated_at = NOW() WHERE id::text = %s",
            "UPDATE warehouse_racks SET status = ?, updated_at = datetime('now') WHERE id = ?",
            (new_rk_status, rack_id),
        )
        receipt_no = f"RCP-INT-{secrets.token_hex(3).upper()}"
        _db_exec(
            conn,
            "INSERT INTO storage_receipts (id, receipt_no, receipt_type, lot_id, intake_id, warehouse_id, zone_id, rack_id, farmer_user_id, net_weight_kg, inspection_status, operator_ref, amount) VALUES (%s, %s, 'intake', %s, %s, %s, %s, %s, %s, %s, %s, %s, 0)",
            "INSERT INTO storage_receipts (id, receipt_no, receipt_type, lot_id, intake_id, warehouse_id, zone_id, rack_id, farmer_user_id, net_weight_kg, inspection_status, operator_ref, amount) VALUES (?, ?, 'intake', ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
            (new_uuid(), receipt_no, lot_id, str(intake_id), wh_id, zone_id, rack_id, int(intake["farmer_user_id"]), net_kg, insp_outcome, op_ref),
        )
        _db_exec(
            conn,
            "UPDATE warehouse_intakes SET zone_id = %s, rack_id = %s, status = 'completed', updated_at = NOW() WHERE id::text = %s",
            "UPDATE warehouse_intakes SET zone_id = ?, rack_id = ?, status = 'completed', updated_at = datetime('now') WHERE id = ?",
            (zone_id, rack_id, str(intake_id)),
        )
        _db_exec(
            conn,
            "UPDATE warehouse_bookings SET status = 'completed', updated_at = NOW() WHERE id::text = %s",
            "UPDATE warehouse_bookings SET status = 'completed', updated_at = datetime('now') WHERE id = ?",
            (intake["booking_id"],),
        )
        deposit_dt = str(data.get("deposit_date") or "").strip() or date.today().isoformat()
        exp_end_dt = str(intake.get("b_end_date") or "").strip() or deposit_dt
        billing_res = create_billing_agreement_on_intake(
            conn,
            lot_id=lot_id,
            intake_id=str(intake_id),
            warehouse_id=wh_id,
            farmer_user_id=int(intake["farmer_user_id"]),
            commodity=intake["product_name"],
            storage_type=rk.get("storage_type") or "ambient",
            bag_count=int(intake["bag_count"] or 0),
            deposit_date_val=deposit_dt,
            expected_end_date_val=exp_end_dt,
        )
        conn.commit()
        _log_access(conn, None, session.get("user_id"), role_name, "storage_lot_created_and_allocated", "storage_lot", lot_id, "allowed")
        return jsonify({
            "ok": True,
            "lot_id": lot_id,
            "lot_code": lot_code,
            "lot_qr_token": lot_qr_token,
            "receipt_no": receipt_no,
            "rack_code": rk["rack_code"],
            "net_weight_kg": net_kg,
            "billing": billing_res,
        }), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/lots/<lot_id>")
def api_get_storage_lot(lot_id):
    """Return full Storage Lot + Intake Receipt details (Farmer owner, assigned Operator, or Admin)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid = session.get("user_id")
    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT l.id::text AS id, l.lot_code, l.lot_qr_token, l.warehouse_id::text AS warehouse_id,
                   l.zone_id::text AS zone_id, l.rack_id::text AS rack_id, l.booking_id::text AS booking_id,
                   l.farmer_user_id, l.commodity, l.product_category, l.grade, l.initial_quantity_kg,
                   l.remaining_quantity_kg, l.status, l.intake_at::text AS intake_at,
                   w.name AS warehouse_name, w.code AS warehouse_code, z.name AS zone_name, r.rack_code,
                   rc.receipt_no, rc.inspection_status, rc.operator_ref, rc.issued_at::text AS receipt_issued_at
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            JOIN warehouse_zones z ON z.id = l.zone_id
            LEFT JOIN warehouse_racks r ON r.id = l.rack_id
            LEFT JOIN storage_receipts rc ON rc.lot_id = l.id
            WHERE l.id::text = %s
            """,
            """
            SELECT l.id, l.lot_code, l.lot_qr_token, l.warehouse_id,
                   l.zone_id, l.rack_id, l.booking_id,
                   l.farmer_user_id, l.commodity, l.product_category, l.grade, l.initial_quantity_kg,
                   l.remaining_quantity_kg, l.status, l.intake_at,
                   w.name AS warehouse_name, w.code AS warehouse_code, z.name AS zone_name, r.rack_code,
                   rc.receipt_no, rc.inspection_status, rc.operator_ref, rc.issued_at AS receipt_issued_at
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            JOIN warehouse_zones z ON z.id = l.zone_id
            LEFT JOIN warehouse_racks r ON r.id = l.rack_id
            LEFT JOIN storage_receipts rc ON rc.lot_id = l.id
            WHERE l.id = ?
            """,
            (str(lot_id),),
        )
        if not rows:
            return jsonify({"error": "Storage lot not found."}), 404
        lot = rows[0]
        is_owner = str(uid).isdigit() and int(uid) == int(lot["farmer_user_id"])
        is_op_wh = authorized and (is_admin or str(lot["warehouse_id"]) in assigned_ids)
        if not (is_owner or is_op_wh):
            return jsonify({"error": "Forbidden"}), 403
        lot["farmer_ref"] = _anonymized_farmer_ref(lot.pop("farmer_user_id", None))
        return jsonify({"lot": lot})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/lots/<lot_id>/qr/download")
def api_download_storage_lot_qr(lot_id):
    """Download Storage Lot QR PNG (contains only non-sensitive verification URL)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if not HAS_QRCODE:
        return jsonify({"error": "qrcode library not installed."}), 503

    uid = session.get("user_id")
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            "SELECT id::text AS id, lot_code, lot_qr_token, warehouse_id::text AS warehouse_id, farmer_user_id FROM storage_lots WHERE id::text = %s",
            "SELECT id, lot_code, lot_qr_token, warehouse_id, farmer_user_id FROM storage_lots WHERE id = ?",
            (str(lot_id),),
        )
        if not rows:
            return jsonify({"error": "Storage lot not found."}), 404
        lot = rows[0]
        is_owner = str(uid).isdigit() and int(uid) == int(lot["farmer_user_id"])
        is_op_wh = authorized and (is_admin or str(lot["warehouse_id"]) in assigned_ids)
        if not (is_owner or is_op_wh):
            return jsonify({"error": "Forbidden"}), 403

        verify_url = url_for("warehouse_bp.api_verify_storage_lot_qr", token=lot["lot_qr_token"], _external=True)
        img = qrcode.make(verify_url)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        _log_access(conn, None, uid, role_name, "storage_lot_qr_downloaded", "storage_lot", str(lot_id), "allowed")
        return send_file(buf, mimetype="image/png", as_attachment=True, download_name=f"{lot['lot_code']}_qr.png")
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/lots/verify/<token>")
def api_verify_storage_lot_qr(token):
    """Public opaque Storage Lot QR verification (zero PII exposed)."""
    if not is_agristore_db_configured():
        return jsonify({"valid": False, "error": "AgriStore DB not configured."}), 503
    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT l.lot_code, l.commodity, l.status, l.intake_at::text AS intake_at, w.code AS warehouse_code
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            WHERE l.lot_qr_token = %s
            """,
            """
            SELECT l.lot_code, l.commodity, l.status, l.intake_at, w.code AS warehouse_code
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            WHERE l.lot_qr_token = ?
            """,
            (str(token),),
        )
        if not rows:
            return jsonify({"valid": False, "error": "Invalid or unknown Storage Lot QR token."}), 404
        r = rows[0]
        return jsonify({
            "valid": True,
            "lot_code": r["lot_code"],
            "commodity": r["commodity"],
            "status": r["status"],
            "warehouse_code": r["warehouse_code"],
            "intake_date": str(r.get("intake_at") or "")[:10],
        })
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/lots")
def api_farmer_lots():
    """List storage lots, inspection results & intake receipts for the authenticated farmer."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid = session.get("user_id")
    uid_int = 1 if (not str(uid).isdigit() and session.get("is_admin")) else (int(uid) if str(uid).isdigit() else None)
    if uid_int is None:
        return jsonify({"lots": []})

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT l.id::text AS id, l.lot_code, l.lot_qr_token, l.commodity, COALESCE(l.variety, '') AS variety, l.initial_quantity_kg,
                   l.remaining_quantity_kg, l.status, l.intake_at::text AS intake_at,
                   w.name AS warehouse_name, z.name AS zone_name, r.rack_code,
                   rc.receipt_no, rc.inspection_status
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            JOIN warehouse_zones z ON z.id = l.zone_id
            LEFT JOIN warehouse_racks r ON r.id = l.rack_id
            LEFT JOIN storage_receipts rc ON rc.lot_id = l.id AND rc.receipt_type = 'intake'
            WHERE l.farmer_user_id = %s
            ORDER BY l.created_at DESC
            """,
            """
            SELECT l.id, l.lot_code, l.lot_qr_token, l.commodity, COALESCE(l.variety, '') AS variety, l.initial_quantity_kg,
                   l.remaining_quantity_kg, l.status, l.intake_at,
                   w.name AS warehouse_name, z.name AS zone_name, r.rack_code,
                   rc.receipt_no, rc.inspection_status
            FROM storage_lots l
            JOIN warehouses w ON w.id = l.warehouse_id
            JOIN warehouse_zones z ON z.id = l.zone_id
            LEFT JOIN warehouse_racks r ON r.id = l.rack_id
            LEFT JOIN storage_receipts rc ON rc.lot_id = l.id AND rc.receipt_type = 'intake'
            WHERE l.farmer_user_id = ?
            ORDER BY l.created_at DESC
            """,
            (uid_int,),
        )
        return jsonify({"lots": rows})
    finally:
        release_agristore_connection(conn)


# ============================================================
# DAY 4: WAREHOUSE WITHDRAWAL, RELEASE & RECEIPT WORKFLOW
# ============================================================

def _current_farmer_uid():
    uid = session.get("user_id")
    if str(uid).isdigit():
        return int(uid)
    if session.get("is_admin"):
        return 1
    return None


@warehouse_bp.route("/api/agristore/farmer/withdrawals", methods=["GET", "POST"])
def api_farmer_withdrawals():
    """List or create withdrawal requests scoped strictly to the authenticated farmer."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Valid farmer account required."}), 403

    conn = None
    try:
        conn = get_agristore_connection()
        if request.method == "GET":
            rows = _db_fetchall(
                conn,
                """
                SELECT w.id::text AS id, w.withdrawal_ref, w.lot_id::text AS lot_id, w.requested_kg, w.released_kg,
                       w.preferred_date::text AS preferred_date, w.farmer_notes, w.status, w.rejection_reason,
                       w.created_at::text AS created_at, w.released_at::text AS released_at,
                       l.lot_code, l.commodity, COALESCE(l.variety, '') AS variety,
                       l.initial_quantity_kg, l.remaining_quantity_kg,
                       wh.name AS warehouse_name, z.name AS zone_name, r.rack_code,
                       rc.receipt_no
                FROM storage_withdrawals w
                JOIN storage_lots l ON l.id = w.lot_id
                JOIN warehouses wh ON wh.id = w.warehouse_id
                JOIN warehouse_zones z ON z.id = w.zone_id
                LEFT JOIN warehouse_racks r ON r.id = w.rack_id
                LEFT JOIN storage_receipts rc ON rc.withdrawal_id = w.id
                WHERE w.farmer_user_id = %s
                ORDER BY w.created_at DESC
                """,
                """
                SELECT w.id, w.withdrawal_ref, w.lot_id, w.requested_kg, w.released_kg,
                       w.preferred_date, w.farmer_notes, w.status, w.rejection_reason,
                       w.created_at, w.released_at,
                       l.lot_code, l.commodity, COALESCE(l.variety, '') AS variety,
                       l.initial_quantity_kg, l.remaining_quantity_kg,
                       wh.name AS warehouse_name, z.name AS zone_name, r.rack_code,
                       rc.receipt_no
                FROM storage_withdrawals w
                JOIN storage_lots l ON l.id = w.lot_id
                JOIN warehouses wh ON wh.id = w.warehouse_id
                JOIN warehouse_zones z ON z.id = w.zone_id
                LEFT JOIN warehouse_racks r ON r.id = w.rack_id
                LEFT JOIN storage_receipts rc ON rc.withdrawal_id = w.id
                WHERE w.farmer_user_id = ?
                ORDER BY w.created_at DESC
                """,
                (uid_int,),
            )
            return jsonify({"withdrawals": rows})

        data = request.get_json(silent=True) or {}
        lot_id = str(data.get("lot_id") or "").strip()
        preferred_date = str(data.get("preferred_date") or "").strip()
        notes = str(data.get("farmer_notes") or "").strip()
        try:
            req_kg = float(data.get("requested_kg") or 0)
        except (TypeError, ValueError):
            return jsonify({"error": "requested_kg must be a valid number."}), 400

        if not lot_id or not preferred_date or req_kg <= 0:
            return jsonify({"error": "lot_id, preferred_date, and positive requested_kg are required."}), 400
        try:
            date.fromisoformat(preferred_date)
        except ValueError:
            return jsonify({"error": "Invalid preferred_date format (expected YYYY-MM-DD)."}), 400

        lots = _db_fetchall(
            conn,
            "SELECT id::text AS id, warehouse_id::text AS warehouse_id, zone_id::text AS zone_id, rack_id::text AS rack_id, farmer_user_id, remaining_quantity_kg, status FROM storage_lots WHERE id::text = %s",
            "SELECT id, warehouse_id, zone_id, rack_id, farmer_user_id, remaining_quantity_kg, status FROM storage_lots WHERE id = ?",
            (lot_id,),
        )
        if not lots:
            return jsonify({"error": "Storage lot not found."}), 404
        lot = lots[0]
        if int(lot["farmer_user_id"]) != uid_int:
            return jsonify({"error": "Forbidden: you can only request withdrawal for your own storage lots."}), 403
        if lot["status"] not in ("active", "partial_withdrawn"):
            return jsonify({"error": f"Cannot withdraw from lot in status '{lot['status']}'."}), 400

        avail = float(lot.get("remaining_quantity_kg") or 0)
        if req_kg > avail:
            return jsonify({"error": f"Requested quantity ({req_kg} kg) exceeds available quantity ({avail} kg)."}), 400

        active_wds = _db_fetchall(
            conn,
            "SELECT id::text AS id FROM storage_withdrawals WHERE lot_id::text = %s AND status IN ('pending', 'approved', 'ready_for_collection')",
            "SELECT id FROM storage_withdrawals WHERE lot_id = ? AND status IN ('pending', 'approved', 'ready_for_collection')",
            (lot_id,),
        )
        if active_wds:
            return jsonify({"error": "An active withdrawal request already exists for this lot."}), 409

        wd_id = new_uuid()
        wd_ref = f"WD-{secrets.token_hex(3).upper()}"
        farmer_name = str(session.get("username") or f"Farmer {uid_int}")[:120]
        _db_exec(
            conn,
            """
            INSERT INTO storage_withdrawals
            (id, withdrawal_ref, lot_id, warehouse_id, zone_id, rack_id, farmer_user_id, farmer_name,
             requested_kg, preferred_date, farmer_notes, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            """,
            """
            INSERT INTO storage_withdrawals
            (id, withdrawal_ref, lot_id, warehouse_id, zone_id, rack_id, farmer_user_id, farmer_name,
             requested_kg, preferred_date, farmer_notes, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
            """,
            (wd_id, wd_ref, lot_id, lot["warehouse_id"], lot["zone_id"], lot["rack_id"],
             uid_int, farmer_name, req_kg, preferred_date, notes or None),
        )
        conn.commit()
        _log_access(conn, None, uid_int, "farmer", "withdrawal_requested", "storage_withdrawal", wd_id, "allowed")
        return jsonify({"ok": True, "withdrawal_id": wd_id, "withdrawal_ref": wd_ref, "status": "pending"}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/withdrawals/<withdrawal_id>/cancel", methods=["POST"])
def api_farmer_cancel_withdrawal(withdrawal_id):
    """Cancel own un-released withdrawal request."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            "SELECT id::text AS id, farmer_user_id, status FROM storage_withdrawals WHERE id::text = %s",
            "SELECT id, farmer_user_id, status FROM storage_withdrawals WHERE id = ?",
            (str(withdrawal_id),),
        )
        if not rows:
            return jsonify({"error": "Withdrawal request not found."}), 404
        wd = rows[0]
        if int(wd["farmer_user_id"]) != uid_int:
            return jsonify({"error": "Forbidden: cannot cancel another farmer's withdrawal."}), 403
        if wd["status"] not in ("pending", "approved", "ready_for_collection"):
            return jsonify({"error": f"Cannot cancel withdrawal in status '{wd['status']}'."}), 400

        _db_exec(
            conn,
            "UPDATE storage_withdrawals SET status = 'cancelled', updated_at = NOW() WHERE id::text = %s",
            "UPDATE storage_withdrawals SET status = 'cancelled', updated_at = datetime('now') WHERE id = ?",
            (str(withdrawal_id),),
        )
        conn.commit()
        _log_access(conn, None, uid_int, "farmer", "withdrawal_cancelled", "storage_withdrawal", str(withdrawal_id), "allowed")
        return jsonify({"ok": True, "status": "cancelled"})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/agristore/operator/withdrawals")
def agristore_operator_withdrawals():
    """Operator & Admin Withdrawal Management Dashboard."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    authorized, is_admin, _, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden: active warehouse operator assignment or Platform Admin required."}), 403
    return render_template(
        "agristore_withdrawals.html",
        username=session.get("username", "Operator"),
        is_admin=is_admin,
        role_name=role_name,
    )


@warehouse_bp.route("/api/agristore/withdrawals")
def api_list_withdrawals():
    """List withdrawal requests for assigned warehouses (Operator) or all warehouses (Admin)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403
    if not is_agristore_db_configured():
        return jsonify({"withdrawals": []})

    wh_filter = (request.args.get("warehouse_id") or "").strip()
    status_filter = (request.args.get("status") or "").strip().lower()
    date_filter = (request.args.get("date") or "").strip()
    q = (request.args.get("q") or "").strip().lower()

    if wh_filter and not is_admin and wh_filter not in assigned_ids:
        return jsonify({"error": "Forbidden: warehouse not assigned to operator."}), 403

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT w.id::text AS id, w.withdrawal_ref, w.lot_id::text AS lot_id, w.warehouse_id::text AS warehouse_id,
                   w.zone_id::text AS zone_id, w.rack_id::text AS rack_id, w.farmer_user_id, w.farmer_name,
                   w.requested_kg, w.released_kg, w.preferred_date::text AS preferred_date, w.farmer_notes,
                   w.status, w.rejection_reason, w.operator_name, w.qr_verified,
                   w.released_at::text AS released_at, w.created_at::text AS created_at,
                   l.lot_code, l.commodity, COALESCE(l.variety, '') AS variety,
                   l.initial_quantity_kg, l.remaining_quantity_kg,
                   wh.name AS warehouse_name, wh.code AS warehouse_code, z.name AS zone_name, r.rack_code,
                   rc.receipt_no
            FROM storage_withdrawals w
            JOIN storage_lots l ON l.id = w.lot_id
            JOIN warehouses wh ON wh.id = w.warehouse_id
            JOIN warehouse_zones z ON z.id = w.zone_id
            LEFT JOIN warehouse_racks r ON r.id = w.rack_id
            LEFT JOIN storage_receipts rc ON rc.withdrawal_id = w.id
            ORDER BY w.created_at DESC
            """,
            """
            SELECT w.id, w.withdrawal_ref, w.lot_id, w.warehouse_id,
                   w.zone_id, w.rack_id, w.farmer_user_id, w.farmer_name,
                   w.requested_kg, w.released_kg, w.preferred_date, w.farmer_notes,
                   w.status, w.rejection_reason, w.operator_name, w.qr_verified,
                   w.released_at, w.created_at,
                   l.lot_code, l.commodity, COALESCE(l.variety, '') AS variety,
                   l.initial_quantity_kg, l.remaining_quantity_kg,
                   wh.name AS warehouse_name, wh.code AS warehouse_code, z.name AS zone_name, r.rack_code,
                   rc.receipt_no
            FROM storage_withdrawals w
            JOIN storage_lots l ON l.id = w.lot_id
            JOIN warehouses wh ON wh.id = w.warehouse_id
            JOIN warehouse_zones z ON z.id = w.zone_id
            LEFT JOIN warehouse_racks r ON r.id = w.rack_id
            LEFT JOIN storage_receipts rc ON rc.withdrawal_id = w.id
            ORDER BY w.created_at DESC
            """,
        )
        out = []
        for r in rows:
            if not is_admin and str(r["warehouse_id"]) not in assigned_ids:
                continue
            if wh_filter and str(r["warehouse_id"]) != wh_filter:
                continue
            if status_filter and str(r["status"]).lower() != status_filter:
                continue
            if date_filter and str(r["preferred_date"] or "")[:10] != date_filter:
                continue
            r["farmer_ref"] = _anonymized_farmer_ref(r.get("farmer_user_id"))
            if q:
                hay = f"{r['withdrawal_ref']} {r['lot_code']} {r['commodity']} {r['farmer_ref']} {r.get('farmer_name') or ''}".lower()
                if q not in hay:
                    continue
            out.append(r)
        return jsonify({"withdrawals": out})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/withdrawals/<withdrawal_id>/decision", methods=["POST"])
def api_withdrawal_decision(withdrawal_id):
    """Approve, reject, or mark Ready for Collection."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    decision = str(data.get("decision") or "").strip().lower()
    reason = str(data.get("rejection_reason") or "").strip()
    if decision not in ("approve", "reject", "ready"):
        return jsonify({"error": "decision must be 'approve', 'reject', or 'ready'."}), 400
    if decision == "reject" and not reason:
        return jsonify({"error": "rejection_reason is required when rejecting a withdrawal."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            "SELECT w.id::text AS id, w.warehouse_id::text AS warehouse_id, w.requested_kg, w.status, l.remaining_quantity_kg FROM storage_withdrawals w JOIN storage_lots l ON l.id = w.lot_id WHERE w.id::text = %s",
            "SELECT w.id, w.warehouse_id, w.requested_kg, w.status, l.remaining_quantity_kg FROM storage_withdrawals w JOIN storage_lots l ON l.id = w.lot_id WHERE w.id = ?",
            (str(withdrawal_id),),
        )
        if not rows:
            return jsonify({"error": "Withdrawal request not found."}), 404
        wd = rows[0]
        if not is_admin and str(wd["warehouse_id"]) not in assigned_ids:
            return jsonify({"error": "Forbidden: warehouse not assigned to operator."}), 403

        if decision == "approve":
            if wd["status"] != "pending":
                return jsonify({"error": f"Only pending requests can be approved (current: '{wd['status']}')."}), 400
            if float(wd["requested_kg"]) > float(wd["remaining_quantity_kg"] or 0):
                return jsonify({"error": "Insufficient remaining lot quantity to approve."}), 400
            _db_exec(
                conn,
                "UPDATE storage_withdrawals SET status = 'approved', approved_at = NOW(), updated_at = NOW() WHERE id::text = %s",
                "UPDATE storage_withdrawals SET status = 'approved', approved_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
                (str(withdrawal_id),),
            )
            new_st = "approved"
        elif decision == "ready":
            if wd["status"] != "approved":
                return jsonify({"error": f"Only approved requests can be marked Ready for Collection (current: '{wd['status']}')."}), 400
            _db_exec(
                conn,
                "UPDATE storage_withdrawals SET status = 'ready_for_collection', ready_at = NOW(), updated_at = NOW() WHERE id::text = %s",
                "UPDATE storage_withdrawals SET status = 'ready_for_collection', ready_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
                (str(withdrawal_id),),
            )
            new_st = "ready_for_collection"
        else:
            if wd["status"] not in ("pending", "approved"):
                return jsonify({"error": f"Cannot reject withdrawal in status '{wd['status']}'."}), 400
            _db_exec(
                conn,
                "UPDATE storage_withdrawals SET status = 'rejected', rejection_reason = %s, updated_at = NOW() WHERE id::text = %s",
                "UPDATE storage_withdrawals SET status = 'rejected', rejection_reason = ?, updated_at = datetime('now') WHERE id = ?",
                (reason, str(withdrawal_id)),
            )
            new_st = "rejected"

        conn.commit()
        _log_access(conn, None, session.get("user_id"), role_name, f"withdrawal_{new_st}", "storage_withdrawal", str(withdrawal_id), "allowed")
        return jsonify({"ok": True, "status": new_st})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/withdrawals/<withdrawal_id>/release", methods=["POST"])
def api_withdrawal_release(withdrawal_id):
    """
    Verify Storage Lot QR, transactionally release produce, synchronize storage_lots.remaining_quantity_kg
    & storage_items.quantity_kg, update warehouse_capacity & rack status, record movement & receipt.
    """
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    qr_input = str(data.get("qr_verification") or "").strip()
    try:
        release_kg = float(data.get("released_kg") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "released_kg must be a valid number."}), 400
    if release_kg <= 0:
        return jsonify({"error": "released_kg must be greater than zero."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT w.id::text AS id, w.withdrawal_ref, w.lot_id::text AS lot_id, w.warehouse_id::text AS warehouse_id,
                   w.zone_id::text AS zone_id, w.rack_id::text AS rack_id, w.farmer_user_id, w.requested_kg, w.status,
                   l.lot_code, l.lot_qr_token, l.remaining_quantity_kg, l.initial_quantity_kg, l.farmer_user_id AS lot_farmer_id
            FROM storage_withdrawals w
            JOIN storage_lots l ON l.id = w.lot_id
            WHERE w.id::text = %s
            """,
            """
            SELECT w.id, w.withdrawal_ref, w.lot_id, w.warehouse_id,
                   w.zone_id, w.rack_id, w.farmer_user_id, w.requested_kg, w.status,
                   l.lot_code, l.lot_qr_token, l.remaining_quantity_kg, l.initial_quantity_kg, l.farmer_user_id AS lot_farmer_id
            FROM storage_withdrawals w
            JOIN storage_lots l ON l.id = w.lot_id
            WHERE w.id = ?
            """,
            (str(withdrawal_id),),
        )
        if not rows:
            return jsonify({"error": "Withdrawal request not found."}), 404
        wd = rows[0]
        wh_id = str(wd["warehouse_id"])
        if not is_admin and wh_id not in assigned_ids:
            return jsonify({"error": "Forbidden: warehouse not assigned to operator."}), 403
        if wd["status"] == "released":
            return jsonify({"error": "Duplicate release rejected: this withdrawal has already been released."}), 409
        if wd["status"] not in ("approved", "ready_for_collection"):
            return jsonify({"error": f"Withdrawal must be approved or ready_for_collection before release (current: '{wd['status']}')."}), 400
        if int(wd["farmer_user_id"]) != int(wd["lot_farmer_id"]):
            return jsonify({"error": "Lot ownership mismatch."}), 400

        # Verify Storage Lot QR (accepts raw token, full verify URL ending in token, or lot_code)
        extracted_tok = qr_input.rstrip("/").split("/")[-1] if qr_input else ""
        if not qr_input or (extracted_tok != wd["lot_qr_token"] and qr_input != wd["lot_code"]):
            return jsonify({"error": "Storage Lot QR verification failed: invalid token or lot code."}), 400

        avail = float(wd.get("remaining_quantity_kg") or 0)
        if release_kg > avail:
            return jsonify({"error": f"Release quantity ({release_kg} kg) exceeds remaining lot quantity ({avail} kg)."}), 400

        new_remaining = round(max(0.0, avail - release_kg), 2)
        new_lot_status = "withdrawn" if new_remaining == 0.0 else "partial_withdrawn"
        lot_id = str(wd["lot_id"])
        zone_id = str(wd["zone_id"])
        rack_id = str(wd["rack_id"]) if wd.get("rack_id") else None

        # 1. Update storage_lots (authoritative quantity)
        _db_exec(
            conn,
            "UPDATE storage_lots SET remaining_quantity_kg = %s, status = %s, updated_at = NOW() WHERE id::text = %s",
            "UPDATE storage_lots SET remaining_quantity_kg = ?, status = ?, updated_at = datetime('now') WHERE id = ?",
            (new_remaining, new_lot_status, lot_id),
        )
        # 2. Synchronize storage_items.quantity_kg
        _db_exec(
            conn,
            "UPDATE storage_items SET quantity_kg = %s, updated_at = NOW() WHERE lot_id::text = %s",
            "UPDATE storage_items SET quantity_kg = ?, updated_at = datetime('now') WHERE lot_id = ?",
            (new_remaining, lot_id),
        )
        # 3. Update warehouse_capacity.occupied_kg
        _db_exec(
            conn,
            "UPDATE warehouse_capacity SET occupied_kg = GREATEST(0, occupied_kg - %s), updated_at = NOW() WHERE warehouse_id::text = %s AND zone_id::text = %s",
            "UPDATE warehouse_capacity SET occupied_kg = MAX(0, occupied_kg - ?), updated_at = datetime('now') WHERE warehouse_id = ? AND zone_id = ?",
            (release_kg, wh_id, zone_id),
        )
        # 4. Recompute rack status if rack assigned
        if rack_id:
            rk_rows = _db_fetchall(
                conn,
                "SELECT capacity_kg, status FROM warehouse_racks WHERE id::text = %s",
                "SELECT capacity_kg, status FROM warehouse_racks WHERE id = ?",
                (rack_id,),
            )
            if rk_rows and rk_rows[0]["status"] != "maintenance":
                occ_rows = _db_fetchall(
                    conn,
                    "SELECT COALESCE(SUM(si.quantity_kg), 0) AS occ FROM storage_items si JOIN storage_lots sl ON sl.id = si.lot_id WHERE COALESCE(si.rack_id::text, sl.rack_id::text) = %s AND sl.status IN ('active', 'partial_withdrawn')",
                    "SELECT COALESCE(SUM(si.quantity_kg), 0) AS occ FROM storage_items si JOIN storage_lots sl ON sl.id = si.lot_id WHERE COALESCE(si.rack_id, sl.rack_id) = ? AND sl.status IN ('active', 'partial_withdrawn')",
                    (rack_id,),
                )
                rk_occ = float(occ_rows[0]["occ"] or 0)
                rk_cap = float(rk_rows[0]["capacity_kg"] or 0)
                rk_st = _compute_rack_status("available", rk_occ, rk_cap)
                _db_exec(
                    conn,
                    "UPDATE warehouse_racks SET status = %s, updated_at = NOW() WHERE id::text = %s",
                    "UPDATE warehouse_racks SET status = ?, updated_at = datetime('now') WHERE id = ?",
                    (rk_st, rack_id),
                )

        # 5. Record storage_movements ('withdrawal')
        op_uid = int(session.get("user_id")) if str(session.get("user_id")).isdigit() else None
        op_name = str(session.get("username") or "Operator")[:120]
        _db_exec(
            conn,
            "INSERT INTO storage_movements (id, lot_id, warehouse_id, from_zone_id, movement_type, quantity_kg, operator_user_id, notes) VALUES (%s, %s, %s, %s, 'withdrawal', %s, %s, %s)",
            "INSERT INTO storage_movements (id, lot_id, warehouse_id, from_zone_id, movement_type, quantity_kg, operator_user_id, notes) VALUES (?, ?, ?, ?, 'withdrawal', ?, ?, ?)",
            (new_uuid(), lot_id, wh_id, zone_id, release_kg, op_uid, f"Withdrawal {wd['withdrawal_ref']}"),
        )
        # 6. Mark withdrawal released
        _db_exec(
            conn,
            "UPDATE storage_withdrawals SET status = 'released', released_kg = %s, operator_user_id = %s, operator_name = %s, qr_verified = TRUE, released_at = NOW(), updated_at = NOW() WHERE id::text = %s",
            "UPDATE storage_withdrawals SET status = 'released', released_kg = ?, operator_user_id = ?, operator_name = ?, qr_verified = 1, released_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
            (release_kg, op_uid, op_name, str(withdrawal_id)),
        )
        # 7. Generate withdrawal receipt
        receipt_no = f"RCP-WD-{secrets.token_hex(3).upper()}"
        _db_exec(
            conn,
            "INSERT INTO storage_receipts (id, receipt_no, receipt_type, lot_id, withdrawal_id, warehouse_id, zone_id, rack_id, farmer_user_id, net_weight_kg, inspection_status, operator_ref, amount) VALUES (%s, %s, 'withdrawal', %s, %s, %s, %s, %s, %s, %s, 'qr_verified', %s, 0)",
            "INSERT INTO storage_receipts (id, receipt_no, receipt_type, lot_id, withdrawal_id, warehouse_id, zone_id, rack_id, farmer_user_id, net_weight_kg, inspection_status, operator_ref, amount) VALUES (?, ?, 'withdrawal', ?, ?, ?, ?, ?, ?, ?, 'qr_verified', ?, 0)",
            (new_uuid(), receipt_no, lot_id, str(withdrawal_id), wh_id, zone_id, rack_id, int(wd["farmer_user_id"]), release_kg, op_name),
        )
        w_bags = int(data.get("withdrawn_bags") or 0)
        w_date = str(data.get("release_date") or data.get("withdrawal_date") or "").strip() or date.today().isoformat()
        billing_summary = apply_withdrawal_billing(conn, lot_id, w_date, w_bags, new_remaining == 0.0)
        _log_access(conn, None, session.get("user_id"), role_name, "withdrawal_released", "storage_withdrawal", str(withdrawal_id), "allowed")
        conn.commit()
        return jsonify({
            "ok": True,
            "status": "released",
            "released_kg": release_kg,
            "remaining_quantity_kg": new_remaining,
            "lot_status": new_lot_status,
            "receipt_no": receipt_no,
            "billing": billing_summary,
        })
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/withdrawals/<withdrawal_id>/receipt")
def api_withdrawal_receipt(withdrawal_id):
    """Return Withdrawal Receipt JSON (Farmer owner, assigned Operator, or Platform Admin)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid = session.get("user_id")
    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT w.id::text AS withdrawal_id, w.withdrawal_ref, w.warehouse_id::text AS warehouse_id,
                   w.farmer_user_id, COALESCE(w.farmer_name, '') AS farmer_name,
                   w.requested_kg, w.released_kg, w.status, w.operator_name, w.qr_verified,
                   w.released_at::text AS released_at,
                   l.lot_code, l.commodity, COALESCE(l.variety, '') AS variety,
                   l.initial_quantity_kg, l.remaining_quantity_kg,
                   wh.name AS warehouse_name, wh.code AS warehouse_code, z.name AS zone_name, r.rack_code,
                   rc.receipt_no, rc.issued_at::text AS issued_at
            FROM storage_withdrawals w
            JOIN storage_lots l ON l.id = w.lot_id
            JOIN warehouses wh ON wh.id = w.warehouse_id
            JOIN warehouse_zones z ON z.id = w.zone_id
            LEFT JOIN warehouse_racks r ON r.id = w.rack_id
            LEFT JOIN storage_receipts rc ON rc.withdrawal_id = w.id
            WHERE w.id::text = %s
            """,
            """
            SELECT w.id AS withdrawal_id, w.withdrawal_ref, w.warehouse_id,
                   w.farmer_user_id, COALESCE(w.farmer_name, '') AS farmer_name,
                   w.requested_kg, w.released_kg, w.status, w.operator_name, w.qr_verified,
                   w.released_at,
                   l.lot_code, l.commodity, COALESCE(l.variety, '') AS variety,
                   l.initial_quantity_kg, l.remaining_quantity_kg,
                   wh.name AS warehouse_name, wh.code AS warehouse_code, z.name AS zone_name, r.rack_code,
                   rc.receipt_no, rc.issued_at
            FROM storage_withdrawals w
            JOIN storage_lots l ON l.id = w.lot_id
            JOIN warehouses wh ON wh.id = w.warehouse_id
            JOIN warehouse_zones z ON z.id = w.zone_id
            LEFT JOIN warehouse_racks r ON r.id = w.rack_id
            LEFT JOIN storage_receipts rc ON rc.withdrawal_id = w.id
            WHERE w.id = ?
            """,
            (str(withdrawal_id),),
        )
        if not rows:
            return jsonify({"error": "Withdrawal receipt not found."}), 404
        rec = rows[0]
        is_owner = (str(uid).isdigit() and int(uid) == int(rec["farmer_user_id"])) or (session.get("is_admin") and int(rec["farmer_user_id"]) == 1)
        is_op_wh = authorized and (is_admin or str(rec["warehouse_id"]) in assigned_ids)
        if not (is_owner or is_op_wh):
            return jsonify({"error": "Forbidden"}), 403

        rec["farmer_ref"] = _anonymized_farmer_ref(rec.pop("farmer_user_id", None))
        rec["verification_status"] = "QR Verified" if rec.get("qr_verified") else "Pending"
        return jsonify({"receipt": rec})
    finally:
        release_agristore_connection(conn)


# ============================================================
# DAY 5.1: CANCELLATION APPROVAL, CROP RATES & SPLIT BOOKINGS
# ============================================================

@warehouse_bp.route("/api/agristore/cancellations/<request_id>/decision", methods=["POST"])
def api_cancellation_decision(request_id):
    """Operator (assigned warehouse) or Admin approves/rejects a confirmed booking cancellation."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    decision = str(data.get("decision") or "").strip().lower()
    if decision not in ("approve", "reject"):
        return jsonify({"error": "decision must be 'approve' or 'reject'."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT cr.id::text AS id, cr.legacy_booking_id::text AS legacy_booking_id, cr.allocation_id::text AS allocation_id,
                   cr.status, wb.warehouse_id::text AS wb_wh, wb.zone_id::text AS wb_zone, wb.requested_kg AS wb_kg,
                   ba.warehouse_id::text AS ba_wh, ba.zone_id::text AS ba_zone, ba.requested_kg AS ba_kg
            FROM cancellation_requests cr
            LEFT JOIN warehouse_bookings wb ON wb.id = cr.legacy_booking_id
            LEFT JOIN booking_allocations ba ON ba.id = cr.allocation_id
            WHERE cr.id::text = %s
            """,
            """
            SELECT cr.id, cr.legacy_booking_id, cr.allocation_id,
                   cr.status, wb.warehouse_id AS wb_wh, wb.zone_id AS wb_zone, wb.requested_kg AS wb_kg,
                   ba.warehouse_id AS ba_wh, ba.zone_id AS ba_zone, ba.requested_kg AS ba_kg
            FROM cancellation_requests cr
            LEFT JOIN warehouse_bookings wb ON wb.id = cr.legacy_booking_id
            LEFT JOIN booking_allocations ba ON ba.id = cr.allocation_id
            WHERE cr.id = ?
            """,
            (str(request_id),),
        )
        if not rows:
            return jsonify({"error": "Cancellation request not found."}), 404
        cr = rows[0]
        wh_id = str(cr["ba_wh"] or cr["wb_wh"] or "")
        zone_id = str(cr["ba_zone"] or cr["wb_zone"] or "")
        rel_kg = float(cr["ba_kg"] or cr["wb_kg"] or 0)

        if not is_admin and wh_id not in assigned_ids:
            return jsonify({"error": "Forbidden: warehouse not assigned to operator."}), 403
        if cr["status"] != "pending":
            return jsonify({"error": f"Cancellation request already {cr['status']}."}), 400

        op_uid = int(session.get("user_id")) if str(session.get("user_id")).isdigit() else None
        new_st = "approved" if decision == "approve" else "rejected"
        _db_exec(
            conn,
            "UPDATE cancellation_requests SET status = %s, reviewed_by_operator_id = %s, reviewed_at = NOW() WHERE id::text = %s",
            "UPDATE cancellation_requests SET status = ?, reviewed_by_operator_id = ?, reviewed_at = datetime('now') WHERE id = ?",
            (new_st, op_uid, str(request_id)),
        )
        if decision == "approve":
            if zone_id and rel_kg > 0:
                _db_exec(
                    conn,
                    "UPDATE warehouse_capacity SET reserved_kg = GREATEST(0, reserved_kg - %s), updated_at = NOW() WHERE warehouse_id::text = %s AND zone_id::text = %s",
                    "UPDATE warehouse_capacity SET reserved_kg = MAX(0, reserved_kg - ?), updated_at = datetime('now') WHERE warehouse_id = ? AND zone_id = ?",
                    (rel_kg, wh_id, zone_id),
                )
            if cr.get("legacy_booking_id"):
                _db_exec(
                    conn,
                    "UPDATE warehouse_bookings SET status = 'cancelled', updated_at = NOW() WHERE id::text = %s",
                    "UPDATE warehouse_bookings SET status = 'cancelled', updated_at = datetime('now') WHERE id = ?",
                    (cr["legacy_booking_id"],),
                )
            if cr.get("allocation_id"):
                _db_exec(
                    conn,
                    "UPDATE booking_allocations SET status = 'cancelled', updated_at = NOW() WHERE id::text = %s",
                    "UPDATE booking_allocations SET status = 'cancelled', updated_at = datetime('now') WHERE id = ?",
                    (cr["allocation_id"],),
                )

        _log_access(conn, None, session.get("user_id"), role_name, f"cancellation_{new_st}", "cancellation_request", str(request_id), "allowed")
        conn.commit()
        return jsonify({"ok": True, "status": new_st})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/crops")
def api_list_crops_and_rates():
    """List crop catalogue, storage types, and Admin common rates."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    conn = None
    try:
        conn = get_agristore_connection()
        crops = _db_fetchall(
            conn,
            "SELECT id::text AS id, crop_code, name, category, standard_bag_weight_kg, max_safe_moisture_pct, active FROM crop_catalogue ORDER BY name",
            "SELECT id, crop_code, name, category, standard_bag_weight_kg, max_safe_moisture_pct, active FROM crop_catalogue ORDER BY name",
        )
        stypes = _db_fetchall(
            conn,
            "SELECT id::text AS id, code, name, description FROM storage_types ORDER BY code",
            "SELECT id, code, name, description FROM storage_types ORDER BY code",
        )
        rates = _db_fetchall(
            conn,
            "SELECT r.id::text AS id, r.crop_id::text AS crop_id, r.storage_type_id::text AS storage_type_id, r.rate_per_kg_day, r.rate_per_bag_day, r.currency, c.name AS crop_name, s.code AS storage_type FROM crop_storage_rates r JOIN crop_catalogue c ON c.id = r.crop_id JOIN storage_types s ON s.id = r.storage_type_id WHERE r.active = TRUE",
            "SELECT r.id, r.crop_id, r.storage_type_id, r.rate_per_kg_day, r.rate_per_bag_day, r.currency, c.name AS crop_name, s.code AS storage_type FROM crop_storage_rates r JOIN crop_catalogue c ON c.id = r.crop_id JOIN storage_types s ON s.id = r.storage_type_id WHERE r.active = 1",
        )
        history = _db_fetchall(
            conn,
            "SELECT h.id::text AS id, h.rate_id::text AS rate_id, h.previous_rate, h.new_rate, h.changed_by_admin_id, h.changed_at::text AS changed_at, c.name AS crop_name, s.code AS storage_type FROM rate_history h JOIN crop_storage_rates r ON r.id = h.rate_id JOIN crop_catalogue c ON c.id = r.crop_id JOIN storage_types s ON s.id = r.storage_type_id ORDER BY h.changed_at DESC LIMIT 30",
            "SELECT h.id, h.rate_id, h.previous_rate, h.new_rate, h.changed_by_admin_id, h.changed_at, c.name AS crop_name, s.code AS storage_type FROM rate_history h JOIN crop_storage_rates r ON r.id = h.rate_id JOIN crop_catalogue c ON c.id = r.crop_id JOIN storage_types s ON s.id = r.storage_type_id ORDER BY h.changed_at DESC LIMIT 30",
        )
        return jsonify({"crops": crops, "storage_types": stypes, "rates": rates, "rate_history": history})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/crops", methods=["POST"])
def api_admin_create_crop():
    err = _require_real_admin_json()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    code = str(data.get("crop_code") or "").strip().upper()
    name = str(data.get("name") or "").strip()
    cat = str(data.get("category") or "Grain").strip()
    try:
        bag_wt = float(data.get("standard_bag_weight_kg") or 50.0)
    except (TypeError, ValueError):
        return jsonify({"error": "standard_bag_weight_kg must be numeric."}), 400
    if not (code and name) or bag_wt <= 0:
        return jsonify({"error": "crop_code, name, and positive standard_bag_weight_kg required."}), 400

    cid = new_uuid()
    conn = None
    try:
        conn = get_agristore_connection()
        _db_exec(
            conn,
            "INSERT INTO crop_catalogue (id, crop_code, name, category, standard_bag_weight_kg) VALUES (%s, %s, %s, %s, %s)",
            "INSERT INTO crop_catalogue (id, crop_code, name, category, standard_bag_weight_kg) VALUES (?, ?, ?, ?, ?)",
            (cid, code, name, cat, bag_wt),
        )
        conn.commit()
        return jsonify({"ok": True, "crop_id": cid, "crop_code": code}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/rates", methods=["POST"])
def api_admin_upsert_rate():
    """Admin sets common rate per crop + storage type and logs changes to rate_history."""
    err = _require_real_admin_json()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    crop_id = str(data.get("crop_id") or "").strip()
    storage_type_id = str(data.get("storage_type_id") or "").strip()
    crop_name = str(data.get("crop_name") or "").strip()
    storage_type_code = str(data.get("storage_type_code") or "").strip().lower()
    bag_wt_val = data.get("standard_bag_weight_kg")
    rate_val = data.get("rate_per_bag_day") if data.get("rate_per_bag_day") is not None else data.get("rate_per_kg_day")
    try:
        rate = float(rate_val)
    except (TypeError, ValueError):
        return jsonify({"error": "Numeric rate_per_bag_day required."}), 400
    if rate < 0 or (not (crop_id and storage_type_id) and not (crop_name and storage_type_code)):
        return jsonify({"error": "crop_id+storage_type_id or crop_name+storage_type_code and non-negative rate_per_bag_day required."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        if not crop_id and crop_name:
            crow = _db_fetchall(
                conn,
                "SELECT id::text AS id FROM crop_catalogue WHERE LOWER(name) = LOWER(%s) LIMIT 1",
                "SELECT id FROM crop_catalogue WHERE LOWER(name) = LOWER(?) LIMIT 1",
                (crop_name,),
            )
            if crow:
                crop_id = crow[0]["id"]
            else:
                crop_id = new_uuid()
                ccode = "".join(ch for ch in crop_name.upper() if ch.isalnum())[:12] or "CROP"
                bag_wt = float(bag_wt_val or 50.0)
                _db_exec(
                    conn,
                    "INSERT INTO crop_catalogue (id, crop_code, name, category, standard_bag_weight_kg) VALUES (%s, %s, %s, 'General', %s)",
                    "INSERT INTO crop_catalogue (id, crop_code, name, category, standard_bag_weight_kg) VALUES (?, ?, ?, 'General', ?)",
                    (crop_id, ccode, crop_name, bag_wt),
                )
        if not storage_type_id and storage_type_code:
            srow = _db_fetchall(
                conn,
                "SELECT id::text AS id FROM storage_types WHERE LOWER(code) = LOWER(%s) LIMIT 1",
                "SELECT id FROM storage_types WHERE LOWER(code) = LOWER(?) LIMIT 1",
                (storage_type_code,),
            )
            if srow:
                storage_type_id = srow[0]["id"]
            else:
                storage_type_id = new_uuid()
                _db_exec(
                    conn,
                    "INSERT INTO storage_types (id, code, name) VALUES (%s, %s, %s)",
                    "INSERT INTO storage_types (id, code, name) VALUES (?, ?, ?)",
                    (storage_type_id, storage_type_code, storage_type_code.title()),
                )

        existing = _db_fetchall(
            conn,
            "SELECT id::text AS id, rate_per_bag_day FROM crop_storage_rates WHERE crop_id::text = %s AND storage_type_id::text = %s",
            "SELECT id, rate_per_bag_day FROM crop_storage_rates WHERE crop_id = ? AND storage_type_id = ?",
            (crop_id, storage_type_id),
        )
        admin_id = int(session.get("user_id")) if str(session.get("user_id")).isdigit() else 1
        if existing:
            rid = existing[0]["id"]
            prev = float(existing[0]["rate_per_bag_day"])
            _db_exec(
                conn,
                "INSERT INTO rate_history (id, rate_id, previous_rate, new_rate, changed_by_admin_id) VALUES (%s, %s, %s, %s, %s)",
                "INSERT INTO rate_history (id, rate_id, previous_rate, new_rate, changed_by_admin_id) VALUES (?, ?, ?, ?, ?)",
                (new_uuid(), rid, prev, rate, admin_id),
            )
            _db_exec(
                conn,
                "UPDATE crop_storage_rates SET rate_per_bag_day = %s, rate_per_kg_day = %s, effective_from = NOW() WHERE id::text = %s",
                "UPDATE crop_storage_rates SET rate_per_bag_day = ?, rate_per_kg_day = ?, effective_from = datetime('now') WHERE id = ?",
                (rate, rate, rid),
            )
        else:
            rid = new_uuid()
            _db_exec(
                conn,
                "INSERT INTO crop_storage_rates (id, crop_id, storage_type_id, rate_per_kg_day, rate_per_bag_day) VALUES (%s, %s, %s, %s, %s)",
                "INSERT INTO crop_storage_rates (id, crop_id, storage_type_id, rate_per_kg_day, rate_per_bag_day) VALUES (?, ?, ?, ?, ?)",
                (rid, crop_id, storage_type_id, rate, rate),
            )
            _db_exec(
                conn,
                "INSERT INTO rate_history (id, rate_id, previous_rate, new_rate, changed_by_admin_id) VALUES (%s, %s, %s, %s, %s)",
                "INSERT INTO rate_history (id, rate_id, previous_rate, new_rate, changed_by_admin_id) VALUES (?, ?, ?, ?, ?)",
                (new_uuid(), rid, 0.0, rate, admin_id),
            )
        conn.commit()
        return jsonify({"ok": True, "rate_id": rid, "rate_per_bag_day": rate})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/parent-bookings", methods=["POST"])
def api_farmer_create_parent_booking():
    """Create a parent crop booking split across 1 or more warehouse allocations with rate snapshot."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    crop_id = str(data.get("crop_id") or "").strip()
    storage_type_id = str(data.get("storage_type_id") or "").strip()
    start_date = str(data.get("preferred_start_date") or "").strip()
    allow_split = bool(data.get("allow_split"))
    allocs = data.get("allocations") or []
    try:
        total_kg = float(data.get("total_requested_kg") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "Numeric total_requested_kg required."}), 400

    if not (crop_id and storage_type_id and start_date) or total_kg <= 0 or not allocs:
        return jsonify({"error": "crop_id, storage_type_id, preferred_start_date, positive total_requested_kg, and allocations required."}), 400
    if not allow_split and len(allocs) > 1:
        return jsonify({"error": "Multiple warehouse allocations require allow_split=True."}), 400

    alloc_sum = round(sum(float(a.get("requested_kg") or 0) for a in allocs), 2)
    if round(total_kg, 2) != alloc_sum:
        return jsonify({"error": f"Sum of allocations ({alloc_sum} kg) must equal total_requested_kg ({total_kg} kg)."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        rates = _db_fetchall(
            conn,
            "SELECT rate_per_kg_day FROM crop_storage_rates WHERE crop_id::text = %s AND storage_type_id::text = %s",
            "SELECT rate_per_kg_day FROM crop_storage_rates WHERE crop_id = ? AND storage_type_id = ?",
            (crop_id, storage_type_id),
        )
        rate_snap = float(rates[0]["rate_per_kg_day"]) if rates else 0.50

        pb_id = new_uuid()
        pb_ref = f"PB-{secrets.token_hex(3).upper()}"
        _db_exec(
            conn,
            "INSERT INTO parent_bookings (id, parent_booking_ref, farmer_user_id, crop_id, storage_type_id, total_requested_kg, allow_split, preferred_start_date, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')",
            "INSERT INTO parent_bookings (id, parent_booking_ref, farmer_user_id, crop_id, storage_type_id, total_requested_kg, allow_split, preferred_start_date, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
            (pb_id, pb_ref, uid_int, crop_id, storage_type_id, total_kg,
             allow_split if not isinstance(conn, sqlite3.Connection) else (1 if allow_split else 0), start_date),
        )
        created_allocs = []
        for idx, al in enumerate(allocs, start=1):
            al_kg = float(al.get("requested_kg") or 0)
            if al_kg <= 0:
                raise ValueError("Each allocation requested_kg must be positive.")
            al_id = new_uuid()
            al_ref = f"{pb_ref}-A{idx}"
            _db_exec(
                conn,
                "INSERT INTO booking_allocations (id, allocation_ref, parent_booking_id, warehouse_id, zone_id, requested_kg, agreed_rate_per_kg_day, status) VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')",
                "INSERT INTO booking_allocations (id, allocation_ref, parent_booking_id, warehouse_id, zone_id, requested_kg, agreed_rate_per_kg_day, status) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')",
                (al_id, al_ref, pb_id, str(al["warehouse_id"]), str(al["zone_id"]), al_kg, rate_snap),
            )
            created_allocs.append({"id": al_id, "allocation_ref": al_ref, "agreed_rate_per_kg_day": rate_snap})
        conn.commit()
        return jsonify({"ok": True, "parent_booking_id": pb_id, "parent_booking_ref": pb_ref, "allocations": created_allocs}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/allocations/<allocation_id>/decision", methods=["POST"])
def api_allocation_decision(allocation_id):
    """Independent Operator/Admin approval or rejection per warehouse allocation."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    decision = str(data.get("decision") or "").strip().lower()
    remarks = str(data.get("remarks") or "").strip()
    if decision not in ("approve", "reject"):
        return jsonify({"error": "decision must be 'approve' or 'reject'."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            "SELECT id::text AS id, warehouse_id::text AS warehouse_id, zone_id::text AS zone_id, requested_kg, status FROM booking_allocations WHERE id::text = %s",
            "SELECT id, warehouse_id, zone_id, requested_kg, status FROM booking_allocations WHERE id = ?",
            (str(allocation_id),),
        )
        if not rows:
            return jsonify({"error": "Allocation not found."}), 404
        al = rows[0]
        if not is_admin and str(al["warehouse_id"]) not in assigned_ids:
            return jsonify({"error": "Forbidden: warehouse not assigned to operator."}), 403
        if al["status"] != "pending":
            return jsonify({"error": f"Allocation already {al['status']}."}), 400

        op_uid = int(session.get("user_id")) if str(session.get("user_id")).isdigit() else 1
        if decision == "approve":
            caps = _db_fetchall(
                conn,
                "SELECT total_capacity_kg, reserved_kg, occupied_kg FROM warehouse_capacity WHERE warehouse_id::text = %s AND zone_id::text = %s FOR UPDATE",
                "SELECT total_capacity_kg, reserved_kg, occupied_kg FROM warehouse_capacity WHERE warehouse_id = ? AND zone_id = ?",
                (al["warehouse_id"], al["zone_id"]),
            )
            if not caps:
                return jsonify({"error": "Zone capacity row not found."}), 400
            c = caps[0]
            avail = float(c["total_capacity_kg"]) - float(c["reserved_kg"]) - float(c["occupied_kg"])
            if float(al["requested_kg"]) > avail:
                return jsonify({"error": f"Insufficient capacity (available: {round(avail, 2)} kg)."}), 400
            _db_exec(
                conn,
                "UPDATE warehouse_capacity SET reserved_kg = reserved_kg + %s, updated_at = NOW() WHERE warehouse_id::text = %s AND zone_id::text = %s",
                "UPDATE warehouse_capacity SET reserved_kg = reserved_kg + ?, updated_at = datetime('now') WHERE warehouse_id = ? AND zone_id = ?",
                (float(al["requested_kg"]), al["warehouse_id"], al["zone_id"]),
            )
            new_st = "approved"
            _db_exec(
                conn,
                "UPDATE booking_allocations SET status = 'approved', operator_user_id = %s, approved_at = NOW(), updated_at = NOW() WHERE id::text = %s",
                "UPDATE booking_allocations SET status = 'approved', operator_user_id = ?, approved_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
                (op_uid, str(allocation_id)),
            )
        else:
            new_st = "rejected"
            _db_exec(
                conn,
                "UPDATE booking_allocations SET status = 'rejected', operator_user_id = %s, updated_at = NOW() WHERE id::text = %s",
                "UPDATE booking_allocations SET status = 'rejected', operator_user_id = ?, updated_at = datetime('now') WHERE id = ?",
                (op_uid, str(allocation_id)),
            )

        _db_exec(
            conn,
            "INSERT INTO allocation_approvals (id, allocation_id, operator_user_id, decision, remarks) VALUES (%s, %s, %s, %s, %s)",
            "INSERT INTO allocation_approvals (id, allocation_id, operator_user_id, decision, remarks) VALUES (?, ?, ?, ?, ?)",
            (new_uuid(), str(allocation_id), op_uid, new_st, remarks or None),
        )
        conn.commit()
        return jsonify({"ok": True, "status": new_st})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


# ============================================================
# DAY 6: STORAGE BILLING & EXTENSION ENDPOINTS
# ============================================================

@warehouse_bp.route("/agristore/operator/billing")
def agristore_operator_billing():
    """Operator & Admin Storage Billing Management Dashboard."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    authorized, is_admin, _, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden: active warehouse operator assignment or Platform Admin required."}), 403
    return render_template(
        "agristore_billing.html",
        username=session.get("username", "Operator"),
        is_admin=is_admin,
        role_name=role_name,
    )


@warehouse_bp.route("/api/agristore/farmer/billing")
def api_farmer_billing():
    """Return Farmer's own storage billing agreements, estimated vs finalized charges & extensions."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"agreements": [], "extensions": [], "periods": []})

    conn = None
    try:
        conn = get_agristore_connection()
        agreements = _db_fetchall(
            conn,
            """
            SELECT a.id::text AS id, a.lot_id::text AS lot_id, a.crop_name, a.storage_type,
                   a.rate_per_bag_day, a.initial_bags, a.current_billable_bags,
                   a.deposit_date::text AS deposit_date, a.expected_end_date::text AS expected_end_date,
                   a.final_end_date::text AS final_end_date, a.status AS agreement_status,
                   l.lot_code, w.name AS warehouse_name,
                   c.billable_days, c.total_amount, c.is_estimate, c.status AS charge_status
            FROM storage_billing_agreements a
            JOIN storage_lots l ON l.id = a.lot_id
            JOIN warehouses w ON w.id = a.warehouse_id
            LEFT JOIN storage_charges c ON c.lot_id = a.lot_id
            WHERE a.farmer_user_id = %s
            ORDER BY a.created_at DESC
            """,
            """
            SELECT a.id, a.lot_id, a.crop_name, a.storage_type,
                   a.rate_per_bag_day, a.initial_bags, a.current_billable_bags,
                   a.deposit_date, a.expected_end_date,
                   a.final_end_date, a.status AS agreement_status,
                   l.lot_code, w.name AS warehouse_name,
                   c.billable_days, c.total_amount, c.is_estimate, c.status AS charge_status
            FROM storage_billing_agreements a
            JOIN storage_lots l ON l.id = a.lot_id
            JOIN warehouses w ON w.id = a.warehouse_id
            LEFT JOIN storage_charges c ON c.lot_id = a.lot_id
            WHERE a.farmer_user_id = ?
            ORDER BY a.created_at DESC
            """,
            (uid_int,),
        )
        extensions = _db_fetchall(
            conn,
            """
            SELECT e.id::text AS id, e.extension_ref, e.lot_id::text AS lot_id,
                   e.current_end_date::text AS current_end_date, e.requested_end_date::text AS requested_end_date,
                   e.reason, e.status, e.decision_notes, l.lot_code
            FROM storage_extensions e
            JOIN storage_lots l ON l.id = e.lot_id
            WHERE e.farmer_user_id = %s
            ORDER BY e.created_at DESC
            """,
            """
            SELECT e.id, e.extension_ref, e.lot_id,
                   e.current_end_date, e.requested_end_date,
                   e.reason, e.status, e.decision_notes, l.lot_code
            FROM storage_extensions e
            JOIN storage_lots l ON l.id = e.lot_id
            WHERE e.farmer_user_id = ?
            ORDER BY e.created_at DESC
            """,
            (uid_int,),
        )
        periods = _db_fetchall(
            conn,
            """
            SELECT p.id::text AS id, p.lot_id::text AS lot_id, p.period_start::text AS period_start,
                   p.period_end::text AS period_end, p.billable_days, p.billable_bags, p.rate_per_bag_day,
                   p.amount, p.period_type, p.is_estimate, p.status, l.lot_code
            FROM storage_charge_periods p
            JOIN storage_billing_agreements a ON a.id = p.agreement_id
            JOIN storage_lots l ON l.id = p.lot_id
            WHERE a.farmer_user_id = %s
            ORDER BY p.period_start ASC
            """,
            """
            SELECT p.id, p.lot_id, p.period_start,
                   p.period_end, p.billable_days, p.billable_bags, p.rate_per_bag_day,
                   p.amount, p.period_type, p.is_estimate, p.status, l.lot_code
            FROM storage_charge_periods p
            JOIN storage_billing_agreements a ON a.id = p.agreement_id
            JOIN storage_lots l ON l.id = p.lot_id
            WHERE a.farmer_user_id = ?
            ORDER BY p.period_start ASC
            """,
            (uid_int,),
        )
        return jsonify({"agreements": agreements, "extensions": extensions, "periods": periods})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/extensions", methods=["POST"])
def api_farmer_request_extension():
    """Submit a storage extension request for an active storage lot."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    lot_id = str(data.get("lot_id") or "").strip()
    req_end = str(data.get("requested_end_date") or "").strip()
    reason = str(data.get("reason") or "").strip()
    if not (lot_id and req_end):
        return jsonify({"error": "lot_id and requested_end_date are required."}), 400
    try:
        req_d = date.fromisoformat(req_end)
    except ValueError:
        return jsonify({"error": "Invalid requested_end_date (expected YYYY-MM-DD)."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        agrs = _db_fetchall(
            conn,
            "SELECT id::text AS id, warehouse_id::text AS warehouse_id, farmer_user_id, expected_end_date::text AS expected_end_date, status FROM storage_billing_agreements WHERE lot_id::text = %s",
            "SELECT id, warehouse_id, farmer_user_id, expected_end_date, status FROM storage_billing_agreements WHERE lot_id = ?",
            (lot_id,),
        )
        if not agrs:
            return jsonify({"error": "Billing agreement not found for lot."}), 404
        agr = agrs[0]
        if int(agr["farmer_user_id"]) != uid_int:
            return jsonify({"error": "Forbidden: cannot request extension for another farmer's lot."}), 403
        if agr["status"] != "active":
            return jsonify({"error": "Cannot extend a closed/withdrawn storage agreement."}), 400

        cur_end = date.fromisoformat(str(agr["expected_end_date"])[:10])
        if req_d <= cur_end:
            return jsonify({"error": f"requested_end_date must be after current end date ({cur_end.isoformat()})."}), 400

        existing_pending = _db_fetchall(
            conn,
            "SELECT id::text AS id, extension_ref FROM storage_extensions WHERE lot_id::text = %s AND status = 'pending' LIMIT 1",
            "SELECT id, extension_ref FROM storage_extensions WHERE lot_id = ? AND status = 'pending' LIMIT 1",
            (lot_id,),
        )
        if existing_pending:
            return jsonify({
                "error": f"An extension request ({existing_pending[0]['extension_ref']}) is already pending operator review for this lot."
            }), 409

        ext_id = new_uuid()
        ext_ref = f"EXT-{secrets.token_hex(3).upper()}"
        _db_exec(
            conn,
            "INSERT INTO storage_extensions (id, extension_ref, lot_id, agreement_id, warehouse_id, farmer_user_id, current_end_date, requested_end_date, reason, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')",
            "INSERT INTO storage_extensions (id, extension_ref, lot_id, agreement_id, warehouse_id, farmer_user_id, current_end_date, requested_end_date, reason, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
            (ext_id, ext_ref, lot_id, agr["id"], agr["warehouse_id"], uid_int, cur_end.isoformat(), req_d.isoformat(), reason or None),
        )
        _log_access(conn, None, uid_int, "farmer", "extension_requested", "storage_extension", ext_id, "allowed")
        conn.commit()
        return jsonify({"ok": True, "extension_id": ext_id, "extension_ref": ext_ref, "status": "pending"}), 201
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/operator/billing")
def api_operator_billing():
    """Return billing agreements & extension requests for assigned warehouses (or all for Admin)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403
    if not is_agristore_db_configured():
        return jsonify({"agreements": [], "extensions": []})

    conn = None
    try:
        conn = get_agristore_connection()
        agrs = _db_fetchall(
            conn,
            """
            SELECT a.id::text AS id, a.lot_id::text AS lot_id, a.warehouse_id::text AS warehouse_id,
                   a.farmer_user_id, a.crop_name, a.storage_type, a.rate_per_bag_day,
                   a.initial_bags, a.current_billable_bags, a.deposit_date::text AS deposit_date,
                   a.expected_end_date::text AS expected_end_date, a.final_end_date::text AS final_end_date,
                   a.status AS agreement_status, l.lot_code, w.name AS warehouse_name,
                   c.billable_days, c.total_amount, c.is_estimate, c.status AS charge_status
            FROM storage_billing_agreements a
            JOIN storage_lots l ON l.id = a.lot_id
            JOIN warehouses w ON w.id = a.warehouse_id
            LEFT JOIN storage_charges c ON c.lot_id = a.lot_id
            ORDER BY a.created_at DESC
            """,
            """
            SELECT a.id, a.lot_id, a.warehouse_id,
                   a.farmer_user_id, a.crop_name, a.storage_type, a.rate_per_bag_day,
                   a.initial_bags, a.current_billable_bags, a.deposit_date,
                   a.expected_end_date, a.final_end_date,
                   a.status AS agreement_status, l.lot_code, w.name AS warehouse_name,
                   c.billable_days, c.total_amount, c.is_estimate, c.status AS charge_status
            FROM storage_billing_agreements a
            JOIN storage_lots l ON l.id = a.lot_id
            JOIN warehouses w ON w.id = a.warehouse_id
            LEFT JOIN storage_charges c ON c.lot_id = a.lot_id
            ORDER BY a.created_at DESC
            """,
        )
        exts = _db_fetchall(
            conn,
            """
            SELECT e.id::text AS id, e.extension_ref, e.lot_id::text AS lot_id, e.warehouse_id::text AS warehouse_id,
                   e.farmer_user_id, e.current_end_date::text AS current_end_date,
                   e.requested_end_date::text AS requested_end_date, e.reason, e.status,
                   l.lot_code, w.name AS warehouse_name
            FROM storage_extensions e
            JOIN storage_lots l ON l.id = e.lot_id
            JOIN warehouses w ON w.id = e.warehouse_id
            ORDER BY e.created_at DESC
            """,
            """
            SELECT e.id, e.extension_ref, e.lot_id, e.warehouse_id,
                   e.farmer_user_id, e.current_end_date,
                   e.requested_end_date, e.reason, e.status,
                   l.lot_code, w.name AS warehouse_name
            FROM storage_extensions e
            JOIN storage_lots l ON l.id = e.lot_id
            JOIN warehouses w ON w.id = e.warehouse_id
            ORDER BY e.created_at DESC
            """,
        )
        if not is_admin:
            agrs = [a for a in agrs if str(a["warehouse_id"]) in assigned_ids]
            exts = [e for e in exts if str(e["warehouse_id"]) in assigned_ids]
        for a in agrs:
            a["farmer_ref"] = _anonymized_farmer_ref(a.pop("farmer_user_id", None))
        for e in exts:
            e["farmer_ref"] = _anonymized_farmer_ref(e.pop("farmer_user_id", None))
        return jsonify({"agreements": agrs, "extensions": exts})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/extensions/<extension_id>/decision", methods=["POST"])
def api_extension_decision(extension_id):
    """Operator (assigned warehouse) or Admin approves or rejects a storage extension."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403

    data = request.get_json(silent=True) or {}
    decision = str(data.get("decision") or "").strip().lower()
    notes = str(data.get("decision_notes") or "").strip()
    if decision not in ("approve", "reject"):
        return jsonify({"error": "decision must be 'approve' or 'reject'."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            "SELECT warehouse_id::text AS warehouse_id, status FROM storage_extensions WHERE id::text = %s",
            "SELECT warehouse_id, status FROM storage_extensions WHERE id = ?",
            (str(extension_id),),
        )
        if not rows:
            return jsonify({"error": "Extension request not found."}), 404
        if not is_admin and str(rows[0]["warehouse_id"]) not in assigned_ids:
            return jsonify({"error": "Forbidden: warehouse not assigned to operator."}), 403
        if rows[0]["status"] != "pending":
            return jsonify({"error": f"Extension already {rows[0]['status']}."}), 400

        if decision == "reject":
            op_uid = int(session.get("user_id")) if str(session.get("user_id")).isdigit() else None
            _db_exec(
                conn,
                "UPDATE storage_extensions SET status = 'rejected', operator_user_id = %s, decision_notes = %s, decided_at = NOW() WHERE id::text = %s",
                "UPDATE storage_extensions SET status = 'rejected', operator_user_id = ?, decision_notes = ?, decided_at = datetime('now') WHERE id = ?",
                (op_uid, notes or None, str(extension_id)),
            )
            _log_access(conn, None, session.get("user_id"), role_name, "extension_rejected", "storage_extension", str(extension_id), "allowed")
            conn.commit()
            return jsonify({"ok": True, "status": "rejected"})

        res = apply_extension_approval(conn, str(extension_id), session.get("user_id"), notes)
        _log_access(conn, None, session.get("user_id"), role_name, "extension_approved", "storage_extension", str(extension_id), "allowed")
        conn.commit()
        return jsonify({"ok": True, "status": "approved", **res})
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/billing/overview")
def api_admin_billing_overview():
    """Platform Admin network-wide storage billing analytics (by crop, warehouse, storage type)."""
    err = _require_real_admin_json()
    if err:
        return err
    if not is_agristore_db_configured():
        return jsonify({"total_amount": "0.00", "estimated_amount": "0.00", "finalized_amount": "0.00", "by_crop": {}, "by_warehouse": {}, "by_storage_type": {}})

    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT a.crop_name, a.storage_type, a.deposit_date::text AS deposit_date,
                   w.name AS warehouse_name, c.total_amount, c.is_estimate, c.status
            FROM storage_billing_agreements a
            JOIN warehouses w ON w.id = a.warehouse_id
            JOIN storage_charges c ON c.lot_id = a.lot_id
            """,
            """
            SELECT a.crop_name, a.storage_type, a.deposit_date,
                   w.name AS warehouse_name, c.total_amount, c.is_estimate, c.status
            FROM storage_billing_agreements a
            JOIN warehouses w ON w.id = a.warehouse_id
            JOIN storage_charges c ON c.lot_id = a.lot_id
            """,
        )
        from decimal import Decimal
        tot = Decimal("0.00")
        est = Decimal("0.00")
        fin = Decimal("0.00")
        by_crop, by_wh, by_st = {}, {}, {}
        for r in rows:
            dep = str(r.get("deposit_date") or "")[:10]
            if date_from and dep < date_from:
                continue
            if date_to and dep > date_to:
                continue
            amt = to_decimal(r.get("total_amount"))
            tot += amt
            if r.get("is_estimate"):
                est += amt
            else:
                fin += amt
            by_crop[r["crop_name"]] = str(to_decimal(by_crop.get(r["crop_name"], "0.00")) + amt)
            by_wh[r["warehouse_name"]] = str(to_decimal(by_wh.get(r["warehouse_name"], "0.00")) + amt)
            by_st[r["storage_type"]] = str(to_decimal(by_st.get(r["storage_type"], "0.00")) + amt)

        return jsonify({
            "total_amount": str(tot),
            "estimated_amount": str(est),
            "finalized_amount": str(fin),
            "by_crop": by_crop,
            "by_warehouse": by_wh,
            "by_storage_type": by_st,
            "count": len(rows),
        })
    finally:
        release_agristore_connection(conn)


# ============================================================
# DAY 7: PAYMENT INTEGRATION & TRANSACTION MANAGEMENT
# ============================================================

@warehouse_bp.route("/agristore/operator/payments")
def agristore_operator_payments():
    """Operator & Admin Cash Collection Management Console."""
    if "user_id" not in session:
        return redirect(url_for("login"))
    authorized, is_admin, _, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden: active warehouse operator assignment or Platform Admin required."}), 403
    return render_template(
        "agristore_payments.html",
        username=session.get("username", "Operator"),
        role_name=role_name,
        is_admin=is_admin,
    )


@warehouse_bp.route("/api/agristore/farmer/payments")
def api_farmer_payments():
    """Farmer outstanding charges, payment history, cash references, and receipts."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403
    if not is_agristore_db_configured():
        return jsonify({"charges": [], "payments": [], "cash_collections": [], "receipts": [], "summary": {"total_owed": "0.00", "total_paid": "0.00", "remaining_balance": "0.00"}})

    conn = None
    try:
        conn = get_agristore_connection()
        charges = _db_fetchall(
            conn,
            """
            SELECT c.id::text AS id, c.lot_id::text AS lot_id, c.warehouse_id::text AS warehouse_id,
                   c.total_amount, COALESCE(c.paid_amount, 0) AS paid_amount, c.currency, c.status,
                   c.billing_start::text AS billing_start, c.billing_end::text AS billing_end,
                   l.lot_code, w.name AS warehouse_name, w.location, w.district
            FROM storage_charges c
            JOIN storage_lots l ON l.id = c.lot_id
            JOIN warehouses w ON w.id = c.warehouse_id
            WHERE c.farmer_user_id = %s
            ORDER BY c.created_at DESC
            """,
            """
            SELECT c.id, c.lot_id, c.warehouse_id,
                   c.total_amount, COALESCE(c.paid_amount, 0) AS paid_amount, c.currency, c.status,
                   c.billing_start, c.billing_end,
                   l.lot_code, w.name AS warehouse_name, w.location, w.district
            FROM storage_charges c
            JOIN storage_lots l ON l.id = c.lot_id
            JOIN warehouses w ON w.id = c.warehouse_id
            WHERE c.farmer_user_id = ?
            ORDER BY c.created_at DESC
            """,
            (uid_int,),
        )
        from decimal import Decimal
        tot_owed = Decimal("0.00")
        tot_paid = Decimal("0.00")
        for c in charges:
            t = to_decimal(c.get("total_amount"))
            p = to_decimal(c.get("paid_amount"))
            rem = max(Decimal("0.00"), t - p)
            c["outstanding_amount"] = str(rem)
            if c["status"] in ("invoiced", "paid"):
                tot_owed += t
                tot_paid += p

        payments = _db_fetchall(
            conn,
            """
            SELECT p.id::text AS id, p.charge_id::text AS charge_id, p.amount, p.currency,
                   p.payment_method, p.reference_no, p.status, p.gateway_provider,
                   p.gateway_order_id, p.gateway_payment_id, p.paid_at::text AS paid_at,
                   p.created_at::text AS created_at, r.receipt_no
            FROM storage_payments p
            LEFT JOIN payment_receipts r ON r.payment_id = p.id
            WHERE p.farmer_user_id = %s
            ORDER BY p.created_at DESC
            """,
            """
            SELECT p.id, p.charge_id, p.amount, p.currency,
                   p.payment_method, p.reference_no, p.status, p.gateway_provider,
                   p.gateway_order_id, p.gateway_payment_id, p.paid_at,
                   p.created_at, r.receipt_no
            FROM storage_payments p
            LEFT JOIN payment_receipts r ON r.payment_id = p.id
            WHERE p.farmer_user_id = ?
            ORDER BY p.created_at DESC
            """,
            (uid_int,),
        )
        cash_colls = _db_fetchall(
            conn,
            """
            SELECT cc.id::text AS id, cc.cash_collection_ref, cc.charge_id::text AS charge_id,
                   cc.amount_due, cc.amount_collected, cc.status, cc.collected_at::text AS collected_at,
                   w.name AS warehouse_name, w.location, w.district
            FROM cash_collections cc
            JOIN warehouses w ON w.id = cc.warehouse_id
            WHERE cc.farmer_user_id = %s
            ORDER BY cc.created_at DESC
            """,
            """
            SELECT cc.id, cc.cash_collection_ref, cc.charge_id,
                   cc.amount_due, cc.amount_collected, cc.status, cc.collected_at,
                   w.name AS warehouse_name, w.location, w.district
            FROM cash_collections cc
            JOIN warehouses w ON w.id = cc.warehouse_id
            WHERE cc.farmer_user_id = ?
            ORDER BY cc.created_at DESC
            """,
            (uid_int,),
        )
        receipts = _db_fetchall(
            conn,
            "SELECT id::text AS id, receipt_no, payment_id::text AS payment_id, charge_id::text AS charge_id, payment_method, payment_reference, gateway_transaction_ref, amount_received, currency, receipt_status, issued_at::text AS issued_at FROM payment_receipts WHERE farmer_user_id = %s ORDER BY issued_at DESC",
            "SELECT id, receipt_no, payment_id, charge_id, payment_method, payment_reference, gateway_transaction_ref, amount_received, currency, receipt_status, issued_at FROM payment_receipts WHERE farmer_user_id = ? ORDER BY issued_at DESC",
            (uid_int,),
        )
        refunds = _db_fetchall(
            conn,
            "SELECT r.id::text AS id, r.refund_ref, r.payment_id::text AS payment_id, r.charge_id::text AS charge_id, r.refund_method, r.amount, r.currency, r.reason, r.status, r.gateway_refund_id, r.decision_notes, r.requested_at::text AS requested_at, r.processed_at::text AS processed_at, p.reference_no AS payment_reference FROM refund_transactions r JOIN storage_payments p ON p.id = r.payment_id WHERE r.farmer_user_id = %s ORDER BY r.requested_at DESC",
            "SELECT r.id, r.refund_ref, r.payment_id, r.charge_id, r.refund_method, r.amount, r.currency, r.reason, r.status, r.gateway_refund_id, r.decision_notes, r.requested_at, r.processed_at, p.reference_no AS payment_reference FROM refund_transactions r JOIN storage_payments p ON p.id = r.payment_id WHERE r.farmer_user_id = ? ORDER BY r.requested_at DESC",
            (uid_int,),
        )
        pend_cnt = sum(1 for p in payments if p.get("status") == "pending")
        fail_cnt = sum(1 for p in payments if p.get("status") == "failed")
        return jsonify({
            "charges": charges,
            "payments": payments,
            "cash_collections": cash_colls,
            "receipts": receipts,
            "refunds": refunds,
            "summary": {
                "total_owed": str(tot_owed),
                "total_paid": str(tot_paid),
                "remaining_balance": str(max(Decimal("0.00"), tot_owed - tot_paid)),
                "pending_count": pend_cnt,
                "failed_count": fail_cnt,
                "refund_count": len(refunds),
            },
        })
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/payments/online/order", methods=["POST"])
def api_farmer_online_order():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403
    data = request.get_json(silent=True) or {}
    charge_id = str(data.get("charge_id") or "").strip()
    if not charge_id:
        return jsonify({"error": "charge_id is required."}), 400
    submitted_amount = data.get("amount")
    idem_key = (request.headers.get("Idempotency-Key") or data.get("idempotency_key") or "").strip() or None

    conn = None
    try:
        conn = get_agristore_connection()
        res = create_online_payment_order(conn, uid_int, charge_id, submitted_amount=submitted_amount, idempotency_key=idem_key)
        _log_access(conn, None, uid_int, "farmer", "online_payment_initiated", "storage_payment", res["payment_id"], "allowed")
        conn.commit()
        return jsonify({"ok": True, **res}), 201
    except PermissionError as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 403
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/payments/online/verify", methods=["POST"])
def api_farmer_online_verify():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403
    data = request.get_json(silent=True) or {}
    payment_id = str(data.get("payment_id") or "").strip()
    if not payment_id:
        return jsonify({"error": "payment_id is required."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        owners = _db_fetchall(
            conn,
            "SELECT farmer_user_id FROM storage_payments WHERE id::text = %s",
            "SELECT farmer_user_id FROM storage_payments WHERE id = ?",
            (payment_id,),
        )
        if not owners:
            return jsonify({"error": "Payment not found."}), 404
        if int(owners[0]["farmer_user_id"]) != uid_int:
            return jsonify({"error": "Forbidden: cannot verify another farmer's payment."}), 403

        res = verify_online_payment(
            conn,
            payment_id=payment_id,
            gateway_order_id=str(data.get("gateway_order_id") or "").strip(),
            gateway_payment_id=str(data.get("gateway_payment_id") or "").strip(),
            gateway_signature=str(data.get("gateway_signature") or "").strip(),
            gateway_status=str(data.get("gateway_status") or "captured").strip(),
            idempotency_key=(request.headers.get("Idempotency-Key") or data.get("idempotency_key") or "").strip() or None,
            failure_reason=str(data.get("failure_reason") or "").strip(),
        )
        _log_access(conn, None, uid_int, "farmer", f"online_payment_{res.get('status')}", "storage_payment", payment_id, "allowed" if res.get("ok") else "denied")
        conn.commit()
        return jsonify(res), (200 if res.get("ok") else 402)
    except PermissionError as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/payments/webhook", methods=["POST"])
def api_payment_webhook():
    """Idempotent server-side gateway webhook handler with HMAC-SHA256 signature verification."""
    raw_body = request.get_data() or b""
    sig = (request.headers.get("X-Razorpay-Signature") or "").strip()
    adapter = PaymentGatewayAdapter()
    if not adapter.verify_webhook_signature(raw_body, sig):
        return jsonify({"error": "Invalid webhook signature."}), 401

    payload = request.get_json(silent=True) or {}
    payment_id = str(payload.get("payment_id") or "").strip()
    order_id = str(payload.get("gateway_order_id") or "").strip()
    gw_pay_id = str(payload.get("gateway_payment_id") or "").strip()
    gw_status = str(payload.get("gateway_status") or "captured").strip()
    event_id = str(payload.get("event_id") or f"wh:{order_id}:{gw_pay_id}:{gw_status}")

    conn = None
    try:
        conn = get_agristore_connection()
        if not payment_id and order_id:
            rows = _db_fetchall(
                conn,
                "SELECT id::text AS id FROM storage_payments WHERE gateway_order_id = %s LIMIT 1",
                "SELECT id FROM storage_payments WHERE gateway_order_id = ? LIMIT 1",
                (order_id,),
            )
            if rows:
                payment_id = rows[0]["id"]
        if not payment_id:
            return jsonify({"error": "Payment record not found for webhook."}), 404

        gw_sig = adapter.compute_signature(order_id, gw_pay_id) if gw_status == "captured" else ""
        is_new_ev = record_webhook_event(
            conn, event_id, adapter.provider, f"payment.{gw_status}",
            order_id, gw_pay_id, True, "processed", raw_body.decode("utf-8", "replace")
        )
        res = verify_online_payment(
            conn,
            payment_id=payment_id,
            gateway_order_id=order_id,
            gateway_payment_id=gw_pay_id,
            gateway_signature=gw_sig,
            gateway_status=gw_status,
            idempotency_key=event_id,
        )
        if not is_new_ev:
            res["webhook_duplicate"] = True
        conn.commit()
        return jsonify(res)
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/payments/cash", methods=["POST"])
def api_farmer_cash_initiate():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403
    data = request.get_json(silent=True) or {}
    charge_id = str(data.get("charge_id") or "").strip()
    if not charge_id:
        return jsonify({"error": "charge_id is required."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        res = initiate_cash_payment(conn, uid_int, charge_id)
        _log_access(conn, None, uid_int, "farmer", "cash_payment_initiated", "cash_collection", res["collection_id"], "allowed")
        conn.commit()
        return jsonify({"ok": True, **res}), 201
    except PermissionError as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 403
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/operator/cash-collections")
def api_operator_cash_collections():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden"}), 403
    if not is_agristore_db_configured():
        return jsonify({"collections": []})

    q = (request.args.get("q") or "").strip().lower()
    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT cc.id::text AS id, cc.payment_id::text AS payment_id, cc.cash_collection_ref,
                   cc.charge_id::text AS charge_id, cc.warehouse_id::text AS warehouse_id,
                   cc.farmer_user_id, cc.operator_user_id, cc.amount_due, cc.amount_collected,
                   cc.status, cc.notes, cc.collected_at::text AS collected_at, cc.created_at::text AS created_at,
                   w.name AS warehouse_name, l.lot_code, r.receipt_no
            FROM cash_collections cc
            JOIN warehouses w ON w.id = cc.warehouse_id
            JOIN storage_charges c ON c.id = cc.charge_id
            JOIN storage_lots l ON l.id = c.lot_id
            LEFT JOIN payment_receipts r ON r.payment_id = cc.payment_id
            ORDER BY cc.created_at DESC
            """,
            """
            SELECT cc.id, cc.payment_id, cc.cash_collection_ref,
                   cc.charge_id, cc.warehouse_id,
                   cc.farmer_user_id, cc.operator_user_id, cc.amount_due, cc.amount_collected,
                   cc.status, cc.notes, cc.collected_at, cc.created_at,
                   w.name AS warehouse_name, l.lot_code, r.receipt_no
            FROM cash_collections cc
            JOIN warehouses w ON w.id = cc.warehouse_id
            JOIN storage_charges c ON c.id = cc.charge_id
            JOIN storage_lots l ON l.id = c.lot_id
            LEFT JOIN payment_receipts r ON r.payment_id = cc.payment_id
            ORDER BY cc.created_at DESC
            """,
        )
        if not is_admin:
            rows = [r for r in rows if str(r["warehouse_id"]) in assigned_ids]
        if q:
            rows = [r for r in rows if q in str(r["cash_collection_ref"]).lower() or q in str(r["lot_code"]).lower()]
        for r in rows:
            r["farmer_ref"] = _anonymized_farmer_ref(r.pop("farmer_user_id", None))
        return jsonify({"collections": rows})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/cash-collections/<collection_id>/confirm", methods=["POST"])
def api_confirm_cash_collection(collection_id):
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden: only assigned Warehouse Operator or Admin can confirm cash."}), 403

    data = request.get_json(silent=True) or {}
    amount_collected = data.get("amount_collected")
    if amount_collected is None:
        return jsonify({"error": "amount_collected is required."}), 400
    notes = str(data.get("notes") or "").strip()

    conn = None
    try:
        conn = get_agristore_connection()
        res = confirm_cash_collection(
            conn,
            collection_id=str(collection_id),
            operator_user_id=session.get("user_id"),
            is_admin=is_admin,
            assigned_warehouse_ids=assigned_ids,
            amount_collected=amount_collected,
            notes=notes,
        )
        _log_access(conn, None, session.get("user_id"), role_name, "cash_collection_confirmed", "cash_collection", str(collection_id), "allowed")
        conn.commit()
        return jsonify(res)
    except PermissionError as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 403
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/payments/receipts/<receipt_no>")
def api_get_payment_receipt(receipt_no):
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()
    farmer_uid = _current_farmer_uid()
    if not authorized and farmer_uid is None:
        return jsonify({"error": "Forbidden"}), 403

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT r.receipt_no, r.payment_id::text AS payment_id, r.charge_id::text AS charge_id,
                   r.lot_id::text AS lot_id, r.warehouse_id::text AS warehouse_id,
                   r.farmer_user_id, r.operator_user_id, r.payment_method, r.payment_reference,
                   r.gateway_transaction_ref, r.amount_received, r.currency, r.receipt_status,
                   r.issued_at::text AS issued_at, w.name AS warehouse_name, w.location, w.district,
                   l.lot_code
            FROM payment_receipts r
            JOIN warehouses w ON w.id = r.warehouse_id
            JOIN storage_lots l ON l.id = r.lot_id
            WHERE r.receipt_no = %s
            """,
            """
            SELECT r.receipt_no, r.payment_id, r.charge_id,
                   r.lot_id, r.warehouse_id,
                   r.farmer_user_id, r.operator_user_id, r.payment_method, r.payment_reference,
                   r.gateway_transaction_ref, r.amount_received, r.currency, r.receipt_status,
                   r.issued_at, w.name AS warehouse_name, w.location, w.district,
                   l.lot_code
            FROM payment_receipts r
            JOIN warehouses w ON w.id = r.warehouse_id
            JOIN storage_lots l ON l.id = r.lot_id
            WHERE r.receipt_no = ?
            """,
            (str(receipt_no),),
        )
        if not rows:
            return jsonify({"error": "Receipt not found."}), 404
        rcp = rows[0]
        if not is_admin:
            if authorized:
                if str(rcp["warehouse_id"]) not in assigned_ids:
                    return jsonify({"error": "Forbidden"}), 403
            elif int(rcp["farmer_user_id"]) != int(farmer_uid):
                return jsonify({"error": "Forbidden"}), 403
        rcp["farmer_ref"] = _anonymized_farmer_ref(rcp["farmer_user_id"])
        return jsonify({"receipt": rcp})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/payments/receipts/<receipt_no>/pdf")
def api_get_payment_receipt_pdf(receipt_no):
    """Download a verified PDF payment receipt (Farmer owner, Assigned Operator, or Admin)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    authorized, is_admin, assigned_ids, _ = _get_inventory_auth_context()
    farmer_uid = _current_farmer_uid()
    if not authorized and farmer_uid is None:
        return jsonify({"error": "Forbidden"}), 403

    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT r.receipt_no, r.payment_id::text AS payment_id, r.charge_id::text AS charge_id,
                   r.lot_id::text AS lot_id, r.warehouse_id::text AS warehouse_id,
                   r.farmer_user_id, r.operator_user_id, r.payment_method, r.payment_reference,
                   r.gateway_transaction_ref, r.amount_received, r.currency, r.receipt_status,
                   r.issued_at::text AS issued_at, w.name AS warehouse_name, w.location, w.district,
                   l.lot_code, c.total_amount AS charge_total, COALESCE(c.paid_amount, 0) AS charge_paid
            FROM payment_receipts r
            JOIN warehouses w ON w.id = r.warehouse_id
            JOIN storage_lots l ON l.id = r.lot_id
            JOIN storage_charges c ON c.id = r.charge_id
            WHERE r.receipt_no = %s
            """,
            """
            SELECT r.receipt_no, r.payment_id, r.charge_id,
                   r.lot_id, r.warehouse_id,
                   r.farmer_user_id, r.operator_user_id, r.payment_method, r.payment_reference,
                   r.gateway_transaction_ref, r.amount_received, r.currency, r.receipt_status,
                   r.issued_at, w.name AS warehouse_name, w.location, w.district,
                   l.lot_code, c.total_amount AS charge_total, COALESCE(c.paid_amount, 0) AS charge_paid
            FROM payment_receipts r
            JOIN warehouses w ON w.id = r.warehouse_id
            JOIN storage_lots l ON l.id = r.lot_id
            JOIN storage_charges c ON c.id = r.charge_id
            WHERE r.receipt_no = ?
            """,
            (str(receipt_no),),
        )
        if not rows:
            return jsonify({"error": "Receipt not found."}), 404
        rcp = rows[0]
        if not is_admin:
            if authorized:
                if str(rcp["warehouse_id"]) not in assigned_ids:
                    return jsonify({"error": "Forbidden"}), 403
            elif int(rcp["farmer_user_id"]) != int(farmer_uid):
                return jsonify({"error": "Forbidden"}), 403
        rcp["farmer_ref"] = _anonymized_farmer_ref(rcp["farmer_user_id"])
        rcp["outstanding_balance"] = max(0.0, float(rcp.get("charge_total") or 0) - float(rcp.get("charge_paid") or 0))
        pdf_bytes = render_receipt_pdf(rcp)
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{rcp["receipt_no"]}.pdf"'},
        )
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/farmer/refunds", methods=["POST"])
def api_farmer_request_refund():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    uid_int = _current_farmer_uid()
    if uid_int is None:
        return jsonify({"error": "Forbidden"}), 403
    data = request.get_json(silent=True) or {}
    payment_id = str(data.get("payment_id") or "").strip()
    amount = data.get("amount")
    reason = str(data.get("reason") or "").strip()
    if not payment_id or amount is None:
        return jsonify({"error": "payment_id and amount are required."}), 400

    conn = None
    try:
        conn = get_agristore_connection()
        res = request_refund(conn, uid_int, payment_id, amount, reason)
        _log_access(conn, None, uid_int, "farmer", "refund_requested", "refund_transaction", res["refund_id"], "allowed")
        conn.commit()
        return jsonify({"ok": True, **res}), 201
    except PermissionError as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 403
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/refunds")
def api_admin_list_refunds():
    err = _require_real_admin_json()
    if err:
        return err
    if not is_agristore_db_configured():
        return jsonify({"refunds": []})
    conn = None
    try:
        conn = get_agristore_connection()
        rows = _db_fetchall(
            conn,
            """
            SELECT r.id::text AS id, r.refund_ref, r.payment_id::text AS payment_id, r.charge_id::text AS charge_id,
                   r.warehouse_id::text AS warehouse_id, r.farmer_user_id, r.refund_method, r.amount, r.currency,
                   r.reason, r.status, r.gateway_refund_id, r.decision_notes, r.requested_at::text AS requested_at,
                   r.processed_at::text AS processed_at, w.name AS warehouse_name, p.reference_no AS payment_reference
            FROM refund_transactions r
            JOIN warehouses w ON w.id = r.warehouse_id
            JOIN storage_payments p ON p.id = r.payment_id
            ORDER BY r.requested_at DESC
            """,
            """
            SELECT r.id, r.refund_ref, r.payment_id, r.charge_id,
                   r.warehouse_id, r.farmer_user_id, r.refund_method, r.amount, r.currency,
                   r.reason, r.status, r.gateway_refund_id, r.decision_notes, r.requested_at,
                   r.processed_at, w.name AS warehouse_name, p.reference_no AS payment_reference
            FROM refund_transactions r
            JOIN warehouses w ON w.id = r.warehouse_id
            JOIN storage_payments p ON p.id = r.payment_id
            ORDER BY r.requested_at DESC
            """,
        )
        for r in rows:
            r["farmer_ref"] = _anonymized_farmer_ref(r.get("farmer_user_id"))
        return jsonify({"refunds": rows})
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/refunds/<refund_id>/decision", methods=["POST"])
def api_admin_decide_refund(refund_id):
    err = _require_real_admin_json()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    decision = str(data.get("decision") or "").strip().lower()
    notes = str(data.get("decision_notes") or "").strip()
    conn = None
    try:
        conn = get_agristore_connection()
        res = decide_refund(conn, str(refund_id), session.get("user_id"), decision, notes)
        _log_access(conn, None, session.get("user_id"), "admin", f"refund_{res['status']}", "refund_transaction", str(refund_id), "allowed")
        conn.commit()
        return jsonify(res)
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        release_agristore_connection(conn)


@warehouse_bp.route("/api/agristore/admin/payments/overview")
def api_admin_payments_overview():
    """Platform Admin network-wide payment overview, filters, and reports."""
    err = _require_real_admin_json()
    if err:
        return err
    if not is_agristore_db_configured():
        return jsonify({"summary": {}, "payments": [], "transactions": [], "warehouse_report": {}, "daily_report": {}, "monthly_report": {}})

    wh_filter = (request.args.get("warehouse_id") or "").strip()
    method_filter = (request.args.get("payment_method") or "").strip().lower()
    status_filter = (request.args.get("status") or "").strip().lower()
    ref_filter = (request.args.get("reference_no") or "").strip().lower()
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()

    conn = None
    try:
        conn = get_agristore_connection()
        pays = _db_fetchall(
            conn,
            """
            SELECT p.id::text AS id, p.charge_id::text AS charge_id, p.warehouse_id::text AS warehouse_id,
                   p.farmer_user_id, p.amount, p.currency, p.payment_method, p.reference_no,
                   p.status, p.gateway_provider, p.gateway_order_id, p.gateway_payment_id,
                   p.paid_at::text AS paid_at, p.created_at::text AS created_at,
                   w.name AS warehouse_name, r.receipt_no
            FROM storage_payments p
            LEFT JOIN warehouses w ON w.id = p.warehouse_id
            LEFT JOIN payment_receipts r ON r.payment_id = p.id
            ORDER BY p.created_at DESC
            """,
            """
            SELECT p.id, p.charge_id, p.warehouse_id,
                   p.farmer_user_id, p.amount, p.currency, p.payment_method, p.reference_no,
                   p.status, p.gateway_provider, p.gateway_order_id, p.gateway_payment_id,
                   p.paid_at, p.created_at,
                   w.name AS warehouse_name, r.receipt_no
            FROM storage_payments p
            LEFT JOIN warehouses w ON w.id = p.warehouse_id
            LEFT JOIN payment_receipts r ON r.payment_id = p.id
            ORDER BY p.created_at DESC
            """,
        )
        txs = _db_fetchall(
            conn,
            "SELECT id::text AS id, payment_id::text AS payment_id, gateway_provider, gateway_order_id, gateway_payment_id, event_type, status, amount, raw_status_note, created_at::text AS created_at FROM payment_transactions ORDER BY created_at DESC LIMIT 100",
            "SELECT id, payment_id, gateway_provider, gateway_order_id, gateway_payment_id, event_type, status, amount, raw_status_note, created_at FROM payment_transactions ORDER BY created_at DESC LIMIT 100",
        )
        charges = _db_fetchall(
            conn,
            "SELECT total_amount, COALESCE(paid_amount, 0) AS paid_amount, status FROM storage_charges WHERE status IN ('invoiced', 'paid')",
            "SELECT total_amount, COALESCE(paid_amount, 0) AS paid_amount, status FROM storage_charges WHERE status IN ('invoiced', 'paid')",
        )

        from decimal import Decimal
        filtered = []
        tot_online = Decimal("0.00")
        tot_cash = Decimal("0.00")
        tot_succ = Decimal("0.00")
        cnt_pend = 0
        cnt_fail = 0
        wh_rep, daily_rep, monthly_rep = {}, {}, {}

        for p in pays:
            dt = str(p.get("created_at") or "")[:10]
            if wh_filter and str(p.get("warehouse_id") or "") != wh_filter:
                continue
            if method_filter and str(p.get("payment_method") or "").lower() != method_filter:
                continue
            if status_filter and str(p.get("status") or "").lower() != status_filter:
                continue
            if ref_filter and ref_filter not in str(p.get("reference_no") or "").lower():
                continue
            if date_from and dt < date_from:
                continue
            if date_to and dt > date_to:
                continue
            filtered.append(p)
            amt = to_decimal(p.get("amount"))
            if p["status"] == "completed":
                tot_succ += amt
                if p["payment_method"] == "cash":
                    tot_cash += amt
                else:
                    tot_online += amt
                wname = p.get("warehouse_name") or "Unknown"
                wh_rep[wname] = str(to_decimal(wh_rep.get(wname, "0.00")) + amt)
                if dt:
                    daily_rep[dt] = str(to_decimal(daily_rep.get(dt, "0.00")) + amt)
                    ym = dt[:7]
                    monthly_rep[ym] = str(to_decimal(monthly_rep.get(ym, "0.00")) + amt)
            elif p["status"] == "pending":
                cnt_pend += 1
            elif p["status"] == "failed":
                cnt_fail += 1

        outstanding_amt = sum(
            (max(Decimal("0.00"), to_decimal(c["total_amount"]) - to_decimal(c["paid_amount"])) for c in charges),
            Decimal("0.00"),
        )
        total_charges_amt = sum((to_decimal(c["total_amount"]) for c in charges), Decimal("0.00"))
        refunds = _db_fetchall(
            conn,
            "SELECT id::text AS id, refund_ref, payment_id::text AS payment_id, warehouse_id::text AS warehouse_id, farmer_user_id, refund_method, amount, reason, status, gateway_refund_id, requested_at::text AS requested_at, processed_at::text AS processed_at FROM refund_transactions ORDER BY requested_at DESC LIMIT 100",
            "SELECT id, refund_ref, payment_id, warehouse_id, farmer_user_id, refund_method, amount, reason, status, gateway_refund_id, requested_at, processed_at FROM refund_transactions ORDER BY requested_at DESC LIMIT 100",
        )
        refund_total = sum((to_decimal(r["amount"]) for r in refunds if r["status"] == "processed"), Decimal("0.00"))
        op_rows = _db_fetchall(
            conn,
            "SELECT COALESCE(CAST(operator_user_id AS TEXT), 'Admin') AS operator_id, COALESCE(SUM(amount_collected), 0) AS total_collected, COUNT(*) AS cnt FROM cash_collections WHERE status = 'confirmed' GROUP BY operator_user_id",
            "SELECT COALESCE(CAST(operator_user_id AS TEXT), 'Admin') AS operator_id, COALESCE(SUM(amount_collected), 0) AS total_collected, COUNT(*) AS cnt FROM cash_collections WHERE status = 'confirmed' GROUP BY operator_user_id",
        )
        wh_events = _db_fetchall(
            conn,
            "SELECT event_id, gateway_provider, event_type, gateway_order_id, processing_status, received_at::text AS received_at FROM webhook_events ORDER BY received_at DESC LIMIT 50",
            "SELECT event_id, gateway_provider, event_type, gateway_order_id, processing_status, received_at FROM webhook_events ORDER BY received_at DESC LIMIT 50",
        )
        return jsonify({
            "summary": {
                "total_charges_generated": str(total_charges_amt),
                "total_online_payments": str(tot_online),
                "total_cash_payments": str(tot_cash),
                "total_successful_amount": str(tot_succ),
                "pending_count": cnt_pend,
                "failed_count": cnt_fail,
                "outstanding_charges_amount": str(outstanding_amt),
                "total_refunded_amount": str(refund_total),
                "pending_refunds_count": sum(1 for r in refunds if r["status"] == "requested"),
            },
            "payments": filtered,
            "transactions": txs,
            "refunds": refunds,
            "operator_collections": op_rows,
            "webhook_events": wh_events,
            "warehouse_report": wh_rep,
            "daily_report": daily_rep,
            "monthly_report": monthly_rep,
        })
    finally:
        release_agristore_connection(conn)


# ============================================================
# GLOBAL ROLE ARCHITECTURE: OPERATOR WORKSPACE
# ============================================================

@warehouse_bp.route("/operator/dashboard")
def operator_dashboard():
    """Dedicated Operator Workspace: shows ONLY actively assigned warehouses (never Farmer cards)."""
    if "user_id" not in session:
        return redirect(url_for("login", role_slug="operator"))
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden: active warehouse operator assignment required."}), 403

    wh_cards = []
    if is_agristore_db_configured():
        conn = None
        try:
            conn = get_agristore_connection()
            whs = _db_fetchall(
                conn,
                "SELECT id::text AS id, code, name, location, district, status FROM warehouses ORDER BY name",
                "SELECT id, code, name, location, district, status FROM warehouses ORDER BY name",
            )
            caps = _db_fetchall(
                conn,
                "SELECT warehouse_id::text AS warehouse_id, COALESCE(SUM(total_capacity_kg),0) AS tot, COALESCE(SUM(reserved_kg),0) AS res, COALESCE(SUM(occupied_kg),0) AS occ FROM warehouse_capacity GROUP BY warehouse_id",
                "SELECT warehouse_id, COALESCE(SUM(total_capacity_kg),0) AS tot, COALESCE(SUM(reserved_kg),0) AS res, COALESCE(SUM(occupied_kg),0) AS occ FROM warehouse_capacity GROUP BY warehouse_id",
            )
            cap_map = {str(c["warehouse_id"]): c for c in caps}
            bks = _db_fetchall(
                conn,
                "SELECT warehouse_id::text AS warehouse_id, COUNT(*) AS cnt FROM warehouse_bookings WHERE status = 'pending' GROUP BY warehouse_id",
                "SELECT warehouse_id, COUNT(*) AS cnt FROM warehouse_bookings WHERE status = 'pending' GROUP BY warehouse_id",
            )
            bk_map = {str(b["warehouse_id"]): int(b["cnt"] or 0) for b in bks}
            lots = _db_fetchall(
                conn,
                "SELECT warehouse_id::text AS warehouse_id, COUNT(*) AS cnt FROM storage_lots WHERE status IN ('stored','partial_withdrawn') GROUP BY warehouse_id",
                "SELECT warehouse_id, COUNT(*) AS cnt FROM storage_lots WHERE status IN ('stored','partial_withdrawn') GROUP BY warehouse_id",
            )
            lot_map = {str(l["warehouse_id"]): int(l["cnt"] or 0) for l in lots}

            for w in whs:
                wid = str(w["id"])
                if not is_admin and wid not in assigned_ids:
                    continue
                c = cap_map.get(wid, {})
                tot = float(c.get("tot") or 0)
                res = float(c.get("res") or 0)
                occ = float(c.get("occ") or 0)
                avail = round(max(0.0, tot - res - occ), 2)
                wh_cards.append({
                    **w,
                    "assigned_status": "active",
                    "total_capacity_kg": tot,
                    "reserved_kg": res,
                    "occupied_kg": occ,
                    "available_kg": avail,
                    "pending_bookings": bk_map.get(wid, 0),
                    "active_lots": lot_map.get(wid, 0),
                })
        finally:
            release_agristore_connection(conn)

    return render_template(
        "operator_dashboard.html",
        username=session.get("username", "Operator"),
        role_name=role_name,
        is_admin=is_admin,
        warehouses=wh_cards,
    )


@warehouse_bp.route("/operator/warehouse/<warehouse_id>")
def operator_warehouse_workspace(warehouse_id):
    """Warehouse-specific Operations Workspace (strictly enforced for assigned warehouses)."""
    if "user_id" not in session:
        return redirect(url_for("login", role_slug="operator"))
    authorized, is_admin, assigned_ids, role_name = _get_inventory_auth_context()
    if not authorized:
        return jsonify({"error": "Forbidden: active warehouse operator assignment required."}), 403
    if not is_admin and str(warehouse_id) not in assigned_ids:
        return jsonify({"error": "Forbidden: you are not assigned to this warehouse."}), 403

    wh = None
    summary = {"pending_bookings": 0, "active_lots": 0, "pending_withdrawals": 0, "pending_cash": 0, "pending_extensions": 0, "open_incidents": 0}
    if is_agristore_db_configured():
        conn = None
        try:
            conn = get_agristore_connection()
            rows = _db_fetchall(
                conn,
                "SELECT id::text AS id, code, name, location, district, status FROM warehouses WHERE id::text = %s",
                "SELECT id, code, name, location, district, status FROM warehouses WHERE id = ?",
                (str(warehouse_id),),
            )
            if not rows:
                return jsonify({"error": "Warehouse not found."}), 404
            wh = rows[0]
            summary["pending_bookings"] = _db_fetchall(conn, "SELECT COUNT(*) AS c FROM warehouse_bookings WHERE warehouse_id::text = %s AND status = 'pending'", "SELECT COUNT(*) AS c FROM warehouse_bookings WHERE warehouse_id = ? AND status = 'pending'", (str(warehouse_id),))[0]["c"]
            summary["active_lots"] = _db_fetchall(conn, "SELECT COUNT(*) AS c FROM storage_lots WHERE warehouse_id::text = %s AND status IN ('stored','partial_withdrawn')", "SELECT COUNT(*) AS c FROM storage_lots WHERE warehouse_id = ? AND status IN ('stored','partial_withdrawn')", (str(warehouse_id),))[0]["c"]
            summary["pending_withdrawals"] = _db_fetchall(conn, "SELECT COUNT(*) AS c FROM storage_withdrawals WHERE warehouse_id::text = %s AND status IN ('pending','approved','ready_for_collection')", "SELECT COUNT(*) AS c FROM storage_withdrawals WHERE warehouse_id = ? AND status IN ('pending','approved','ready_for_collection')", (str(warehouse_id),))[0]["c"]
            summary["pending_cash"] = _db_fetchall(conn, "SELECT COUNT(*) AS c FROM cash_collections WHERE warehouse_id::text = %s AND status = 'pending'", "SELECT COUNT(*) AS c FROM cash_collections WHERE warehouse_id = ? AND status = 'pending'", (str(warehouse_id),))[0]["c"]
            summary["pending_extensions"] = _db_fetchall(conn, "SELECT COUNT(*) AS c FROM storage_extensions WHERE warehouse_id::text = %s AND status = 'pending'", "SELECT COUNT(*) AS c FROM storage_extensions WHERE warehouse_id = ? AND status = 'pending'", (str(warehouse_id),))[0]["c"]
            summary["open_incidents"] = _db_fetchall(conn, "SELECT COUNT(*) AS c FROM warehouse_incidents WHERE warehouse_id::text = %s AND status != 'resolved'", "SELECT COUNT(*) AS c FROM warehouse_incidents WHERE warehouse_id = ? AND status != 'resolved'", (str(warehouse_id),))[0]["c"]
        finally:
            release_agristore_connection(conn)

    if not wh:
        return jsonify({"error": "Warehouse not found."}), 404

    return render_template(
        "operator_warehouse.html",
        username=session.get("username", "Operator"),
        role_name=role_name,
        is_admin=is_admin,
        warehouse=wh,
        summary=summary,
    )
