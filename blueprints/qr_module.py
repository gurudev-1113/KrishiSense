"""
KrishiSense - Individual User QR Code Generation & Verification Module
======================================================================
Provides:
- Non-destructive SQLite3 / PostgreSQL schema migration (`user_qr_codes` table)
- Cryptographically secure unique QR token generation per user
- High-contrast scannable PNG QR image generation (`static/qr_codes/`)
- Authenticated user & admin APIs: generate, view, download, verify, regenerate, revoke
- Mobile-camera friendly verification page (`/qr/verify/<token>`)
"""

import os
import re
import time
import secrets
import threading
from datetime import datetime
from urllib.parse import urlparse

import qrcode
from flask import (
    Blueprint,
    current_app,
    jsonify,
    render_template,
    request,
    send_file,
    session,
)

from db import get_connection

qr_bp = Blueprint("qr", __name__)

USER_DB_PATH = "users.db"
_QR_LOCK = threading.Lock()
_VERIFY_RATE = {}  # ip -> [timestamps]
_RATE_WINDOW_SEC = 60
_RATE_MAX_REQ = 30


def _qr_storage_dir():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    qr_dir = os.path.join(base_dir, "static", "qr_codes")
    os.makedirs(qr_dir, exist_ok=True)
    return qr_dir


_LAN_IP_CACHE = None


def _get_lan_ip():
    global _LAN_IP_CACHE
    if _LAN_IP_CACHE:
        return _LAN_IP_CACHE
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        _LAN_IP_CACHE = ip
        return ip
    except Exception:
        return "127.0.0.1"


def _get_base_url():
    env_url = (os.environ.get("KRISHISENSE_BASE_URL") or "").strip().rstrip("/")
    if env_url:
        return env_url
    try:
        if request and request.url_root:
            root = request.url_root.rstrip("/")
            if "127.0.0.1" not in root and "localhost" not in root:
                return root
            port = request.host.split(":")[1] if ":" in (request.host or "") else "5000"
            lan_ip = _get_lan_ip()
            if lan_ip and lan_ip != "127.0.0.1":
                return f"http://{lan_ip}:{port}"
            return root
    except RuntimeError:
        pass
    lan_ip = _get_lan_ip()
    return f"http://{lan_ip}:5000"


def build_verification_url(token, base_url=None):
    root = (base_url or _get_base_url()).rstrip("/")
    return f"{root}/qr/verify/{token}"


def extract_token_from_input(raw_value):
    """Extract token from either a raw token string or a verification URL."""
    val = (raw_value or "").strip()
    if not val:
        return ""
    if "://" in val or "/" in val:
        try:
            parsed = urlparse(val)
            parts = [p for p in (parsed.path or "").split("/") if p]
            if parts:
                val = parts[-1]
        except Exception:
            pass
    # Only allow URL-safe token characters
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", val):
        return ""
    return val


def init_qr_db():
    """Safely create user_qr_codes table without modifying existing tables or records."""
    conn = get_connection(USER_DB_PATH)
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS user_qr_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                qr_token TEXT UNIQUE NOT NULL,
                qr_status TEXT NOT NULL DEFAULT 'active',
                qr_image_path TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_qr_user_id ON user_qr_codes(user_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_qr_token ON user_qr_codes(qr_token)"
        )
        conn.commit()
    finally:
        conn.close()


def _generate_unique_token(cursor):
    for _ in range(10):
        token = secrets.token_urlsafe(32)
        existing = cursor.execute(
            "SELECT id FROM user_qr_codes WHERE qr_token = ?", (token,)
        ).fetchone()
        if not existing:
            return token
    raise RuntimeError("Could not generate unique QR token")


def _render_qr_png(user_id, token, base_url=None):
    verify_url = build_verification_url(token, base_url=base_url)
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(verify_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0a3d24", back_color="#ffffff").convert("RGB")

    short_id = secrets.token_hex(4)
    filename = f"user_{int(user_id)}_{short_id}.png"
    abs_path = os.path.join(_qr_storage_dir(), filename)
    img.save(abs_path, format="PNG")
    rel_url = f"/static/qr_codes/{filename}"
    return rel_url, abs_path


def _row_to_qr_dict(row, base_url=None):
    if not row:
        return None
    d = dict(row)
    token = d.get("qr_token", "")
    img_url = d.get("qr_image_path") or ""
    return {
        "id": d.get("id"),
        "user_id": d.get("user_id"),
        "qr_token": token,
        "qr_status": d.get("qr_status", "active"),
        "qr_image_url": img_url,
        "verification_url": build_verification_url(token, base_url=base_url) if token else "",
        "created_at": str(d.get("created_at") or ""),
        "updated_at": str(d.get("updated_at") or ""),
    }


def _ensure_png_file_exists(qr_record, base_url=None):
    """If PNG file is missing on disk (e.g. fresh clone), re-render it for the existing token."""
    if not qr_record:
        return qr_record
    rel_url = qr_record.get("qr_image_url") or ""
    filename = os.path.basename(rel_url) if rel_url else ""
    abs_path = os.path.join(_qr_storage_dir(), filename) if filename else ""
    if not abs_path or not os.path.exists(abs_path):
        new_rel, _ = _render_qr_png(qr_record["user_id"], qr_record["qr_token"], base_url=base_url)
        conn = get_connection(USER_DB_PATH)
        try:
            conn.execute(
                "UPDATE user_qr_codes SET qr_image_path = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_rel, qr_record["id"]),
            )
            conn.commit()
        finally:
            conn.close()
        qr_record["qr_image_url"] = new_rel
    return qr_record


def ensure_user_qr_code(user_id, base_url=None):
    """Return latest QR record for user_id, or safely create an active one if none exists."""
    init_qr_db()
    with _QR_LOCK:
        conn = get_connection(USER_DB_PATH)
        cursor = conn.cursor()
        try:
            row = cursor.execute(
                """
                SELECT id, user_id, qr_token, qr_status, qr_image_path, created_at, updated_at
                FROM user_qr_codes
                WHERE user_id = ?
                ORDER BY CASE WHEN qr_status = 'active' THEN 0 ELSE 1 END, id DESC
                LIMIT 1
                """,
                (int(user_id),),
            ).fetchone()
            if row:
                rec = _row_to_qr_dict(row, base_url=base_url)
                conn.close()
                return _ensure_png_file_exists(rec, base_url=base_url)

            token = _generate_unique_token(cursor)
            rel_url, _ = _render_qr_png(user_id, token, base_url=base_url)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute(
                """
                INSERT INTO user_qr_codes (user_id, qr_token, qr_status, qr_image_path, created_at, updated_at)
                VALUES (?, ?, 'active', ?, ?, ?)
                """,
                (int(user_id), token, rel_url, now_str, now_str),
            )
            conn.commit()
            row = cursor.execute(
                """
                SELECT id, user_id, qr_token, qr_status, qr_image_path, created_at, updated_at
                FROM user_qr_codes
                WHERE user_id = ? AND qr_token = ?
                LIMIT 1
                """,
                (int(user_id), token),
            ).fetchone()
            return _row_to_qr_dict(row, base_url=base_url)
        finally:
            try:
                conn.close()
            except Exception:
                pass


def regenerate_user_qr_code(user_id, base_url=None):
    """Revoke all previous active QR codes for user_id and issue a brand new unique one."""
    init_qr_db()
    with _QR_LOCK:
        conn = get_connection(USER_DB_PATH)
        cursor = conn.cursor()
        try:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute(
                """
                UPDATE user_qr_codes
                SET qr_status = 'revoked', updated_at = ?
                WHERE user_id = ? AND qr_status = 'active'
                """,
                (now_str, int(user_id)),
            )
            token = _generate_unique_token(cursor)
            rel_url, _ = _render_qr_png(user_id, token, base_url=base_url)
            cursor.execute(
                """
                INSERT INTO user_qr_codes (user_id, qr_token, qr_status, qr_image_path, created_at, updated_at)
                VALUES (?, ?, 'active', ?, ?, ?)
                """,
                (int(user_id), token, rel_url, now_str, now_str),
            )
            conn.commit()
            row = cursor.execute(
                """
                SELECT id, user_id, qr_token, qr_status, qr_image_path, created_at, updated_at
                FROM user_qr_codes
                WHERE user_id = ? AND qr_token = ?
                LIMIT 1
                """,
                (int(user_id), token),
            ).fetchone()
            return _row_to_qr_dict(row, base_url=base_url)
        finally:
            conn.close()


def revoke_user_qr_code(user_id):
    """Revoke active QR code(s) for user_id without deleting records."""
    init_qr_db()
    with _QR_LOCK:
        conn = get_connection(USER_DB_PATH)
        cursor = conn.cursor()
        try:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute(
                """
                UPDATE user_qr_codes
                SET qr_status = 'revoked', updated_at = ?
                WHERE user_id = ? AND qr_status = 'active'
                """,
                (now_str, int(user_id)),
            )
            conn.commit()
            row = cursor.execute(
                """
                SELECT id, user_id, qr_token, qr_status, qr_image_path, created_at, updated_at
                FROM user_qr_codes
                WHERE user_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (int(user_id),),
            ).fetchone()
            return _row_to_qr_dict(row)
        finally:
            conn.close()


def verify_qr_token(raw_input):
    """Verify a QR token safely without exposing sensitive user fields."""
    init_qr_db()
    token = extract_token_from_input(raw_input)
    if not token:
        return {
            "valid": False,
            "status": "invalid",
            "message": "Invalid QR code format.",
            "user": None,
        }

    conn = get_connection(USER_DB_PATH)
    cursor = conn.cursor()
    try:
        row = cursor.execute(
            """
            SELECT q.id AS qr_id, q.user_id, q.qr_status, q.created_at AS qr_created_at,
                   u.username, u.profile_image, u.created_at AS member_since
            FROM user_qr_codes q
            JOIN users u ON u.id = q.user_id
            WHERE q.qr_token = ?
            LIMIT 1
            """,
            (token,),
        ).fetchone()
        if not row:
            return {
                "valid": False,
                "status": "unknown",
                "message": "QR code or user could not be found.",
                "user": None,
            }

        d = dict(row)
        if (d.get("qr_status") or "").lower() != "active":
            return {
                "valid": False,
                "status": "revoked",
                "message": "This QR code has been revoked and is no longer active.",
                "user": {
                    "user_id": d.get("user_id"),
                    "username": d.get("username"),
                },
            }

        return {
            "valid": True,
            "status": "active",
            "message": "Verified KrishiSense Farmer.",
            "user": {
                "user_id": d.get("user_id"),
                "username": d.get("username"),
                "profile_image": d.get("profile_image") or "/static/img/default-avatar.png",
                "member_since": str(d.get("member_since") or ""),
                "qr_issued_at": str(d.get("qr_created_at") or ""),
            },
        }
    finally:
        conn.close()


def _is_rate_limited(ip_addr):
    now = time.time()
    bucket = _VERIFY_RATE.get(ip_addr, [])
    bucket = [t for t in bucket if (now - t) < _RATE_WINDOW_SEC]
    if len(bucket) >= _RATE_MAX_REQ:
        _VERIFY_RATE[ip_addr] = bucket
        return True
    bucket.append(now)
    _VERIFY_RATE[ip_addr] = bucket
    return False


def _resolve_target_user_id():
    """Only admins may specify another user_id; regular users only act on their own session user_id."""
    session_uid = session.get("user_id")
    if not session_uid:
        return None, 401
    data = request.get_json(silent=True) or {}
    req_uid = data.get("user_id") or request.args.get("user_id")
    if req_uid is not None and str(req_uid) != str(session_uid):
        if not session.get("is_admin"):
            return None, 403
        try:
            return int(req_uid), None
        except (TypeError, ValueError):
            return None, 400
    return int(session_uid), None


# ------------------------------------------------------------------
# API & Verification Routes
# ------------------------------------------------------------------

@qr_bp.route("/api/qr/generate", methods=["POST"])
def api_qr_generate():
    target_uid, err = _resolve_target_user_id()
    if err:
        return jsonify({"success": False, "error": "Unauthorized" if err == 401 else "Forbidden"}), err
    qr_rec = ensure_user_qr_code(target_uid)
    return jsonify({"success": True, "qr": qr_rec})


@qr_bp.route("/api/qr/my-code", methods=["GET"])
def api_qr_my_code():
    if "user_id" not in session:
        return jsonify({"success": False, "error": "Authentication required"}), 401
    qr_rec = ensure_user_qr_code(int(session["user_id"]))
    return jsonify({"success": True, "qr": qr_rec})


@qr_bp.route("/api/qr/download", methods=["GET"])
def api_qr_download():
    target_uid, err = _resolve_target_user_id()
    if err:
        return jsonify({"success": False, "error": "Unauthorized" if err == 401 else "Forbidden"}), err
    qr_rec = ensure_user_qr_code(target_uid)
    filename = os.path.basename(qr_rec.get("qr_image_url") or "")
    abs_path = os.path.join(_qr_storage_dir(), filename)
    if not os.path.exists(abs_path):
        return jsonify({"success": False, "error": "QR image not found"}), 404
    return send_file(
        abs_path,
        mimetype="image/png",
        as_attachment=True,
        download_name=f"krishisense-user-{target_uid}-qr.png",
    )


@qr_bp.route("/api/qr/verify", methods=["POST"])
def api_qr_verify():
    ip = request.remote_addr or "unknown"
    if not current_app.config.get("TESTING") and _is_rate_limited(ip):
        return jsonify({"valid": False, "status": "rate_limited", "message": "Too many verification requests. Please wait."}), 429
    data = request.get_json(silent=True) or {}
    raw_token = data.get("token") or data.get("qr_url") or request.form.get("token") or ""
    result = verify_qr_token(raw_token)
    code = 200 if result["valid"] else (404 if result["status"] == "unknown" else 400)
    return jsonify(result), code


@qr_bp.route("/qr/verify/<path:token>", methods=["GET"])
def qr_verify_page(token):
    ip = request.remote_addr or "unknown"
    if not current_app.config.get("TESTING") and _is_rate_limited(ip):
        result = {"valid": False, "status": "rate_limited", "message": "Too many verification requests. Please wait.", "user": None}
    else:
        result = verify_qr_token(token)
    return render_template("qr_verify.html", result=result)


@qr_bp.route("/api/qr/regenerate", methods=["POST"])
def api_qr_regenerate():
    target_uid, err = _resolve_target_user_id()
    if err:
        return jsonify({"success": False, "error": "Unauthorized" if err == 401 else "Forbidden"}), err
    qr_rec = regenerate_user_qr_code(target_uid)
    return jsonify({"success": True, "qr": qr_rec})


@qr_bp.route("/api/qr/revoke", methods=["POST"])
def api_qr_revoke():
    target_uid, err = _resolve_target_user_id()
    if err:
        return jsonify({"success": False, "error": "Unauthorized" if err == 401 else "Forbidden"}), err
    qr_rec = revoke_user_qr_code(target_uid)
    return jsonify({"success": True, "qr": qr_rec})
