"""
Modules M1 (real-time monitoring) + M5 (advisory rule engine)
------------------------------------------------------------------
No physical ESP32 node was in scope for this integration pass, so this
module implements the FULL server side exactly as specced in the
synopsis (ingest endpoint, SQLite schema, threshold engine with
persistence + severity grading + de-duplication) and adds a background
simulator thread standing in for the field node, so the dashboard is
demoable without hardware. Swapping in the real ESP32 later requires
zero changes here -- it just needs to POST the same JSON shape to
/api/telemetry with the shared device token.
"""
import json
import os
import sqlite3
import threading
import time
import random
from datetime import datetime, timedelta

from flask import Blueprint, request, jsonify, session, render_template, redirect, url_for

telemetry_bp = Blueprint("telemetry_bp", __name__)

_LATEST_CACHE = {"row": None, "last_seen": None, "fetched_at": 0.0}
_CACHE_LOCK = threading.Lock()

TELEMETRY_DB = "telemetry.db"
DEVICE_TOKEN = os.environ.get("KRISHISENSE_DEVICE_TOKEN", "demo-node-token")
# Default is now OFF: no fake numbers are shown unless you explicitly ask
# for the demo. Set KRISHISENSE_HARDWARE_MODE=serial once your Arduino
# node is plugged in, or KRISHISENSE_HARDWARE_MODE=simulate if you
# specifically want the random-walk demo data back.
SIMULATE = os.environ.get("KRISHISENSE_SIMULATE", "0") == "1"
SIMULATE_INTERVAL_SEC = 10

# ------------------------------------------------------------
# Schema (synopsis §9 data model)
# ------------------------------------------------------------
from db import get_connection

def get_db():
    return get_connection(TELEMETRY_DB, timeout=30.0)


def init_telemetry_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id TEXT,
            ts TEXT,
            moisture_pct REAL,
            air_temp_c REAL,
            humidity_pct REAL,
            soil_temp_c REAL,
            ph REAL,
            quarantined INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts_raised TEXT,
            ts_cleared TEXT,
            rule_key TEXT,
            severity TEXT,
            message TEXT,
            acknowledged INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS disease_scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT,
            image_path TEXT,
            predicted_class TEXT,
            confidence REAL
        );
        CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            token_hash TEXT,
            last_seen TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_disease_scans_ts ON disease_scans(ts);
        CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings(ts);
        CREATE INDEX IF NOT EXISTS idx_alerts_ack_ts ON alerts(acknowledged, ts_raised);
    """)
    conn.commit()
    conn.execute(
        "INSERT OR IGNORE INTO devices (name, token_hash, last_seen) VALUES (?, ?, ?)",
        ("pot-node-1", DEVICE_TOKEN, None),
    )
    conn.commit()
    conn.close()


def log_disease_scan(image_path, predicted_class, confidence):
    conn = get_db()
    conn.execute(
        "INSERT INTO disease_scans (ts, image_path, predicted_class, confidence) VALUES (?, ?, ?, ?)",
        (datetime.utcnow().isoformat(), image_path, predicted_class, confidence),
    )
    conn.commit()
    conn.close()


# ------------------------------------------------------------
# Advisory rule engine (synopsis §M5 rule table, verbatim)
# ------------------------------------------------------------
RULES = {
    "moisture_low":  {"severity": "warning",  "message": "Irrigate now -- root zone below the comfort band", "streak_needed": 3},
    "waterlogging":  {"severity": "warning",  "message": "Stop watering; check drainage before root rot sets in", "streak_needed": 3},
    "acidic_soil":   {"severity": "info",     "message": "Apply agricultural lime; most vegetables prefer 6.0-7.0", "streak_needed": 1},
    "alkaline_soil": {"severity": "info",     "message": "Add organic matter or gypsum; iron uptake will suffer", "streak_needed": 1},
    "heat_stress":   {"severity": "critical", "message": "Provide shade and irrigate in the evening", "streak_needed": 1},
    "fungal_risk":   {"severity": "warning",  "message": "Blight-favourable conditions -- run a leaf scan today", "streak_needed": 3},
    "node_offline":  {"severity": "critical", "message": "Sensor node unreachable -- check power and Wi-Fi", "streak_needed": 1},
}

_streaks = {k: 0 for k in RULES}
_lock = threading.Lock()


def _evaluate_conditions(reading):
    """Returns the set of rule_keys whose raw condition is true for this reading."""
    hit = set()
    moisture = reading.get("moisture_pct")
    ph = reading.get("ph")
    air_temp = reading.get("air_temp_c")
    humidity = reading.get("humidity_pct")
    if moisture is not None and moisture < 30:
        hit.add("moisture_low")
    if moisture is not None and moisture > 85:
        hit.add("waterlogging")
    if ph is not None and ph < 5.5:
        hit.add("acidic_soil")
    if ph is not None and ph > 7.5:
        hit.add("alkaline_soil")
    if air_temp is not None and air_temp > 38:
        hit.add("heat_stress")
    if (humidity is not None and air_temp is not None
            and humidity > 85 and 18 <= air_temp <= 28):
        hit.add("fungal_risk")
    return hit


def _active_alert(conn, rule_key):
    return conn.execute(
        "SELECT id FROM alerts WHERE rule_key=? AND ts_cleared IS NULL", (rule_key,)
    ).fetchone()


def _raise_alert(conn, rule_key):
    rule = RULES[rule_key]
    if _active_alert(conn, rule_key):
        return  # de-duplicated: already active
    conn.execute(
        "INSERT INTO alerts (ts_raised, ts_cleared, rule_key, severity, message, acknowledged) VALUES (?, NULL, ?, ?, ?, 0)",
        (datetime.utcnow().isoformat(), rule_key, rule["severity"], rule["message"]),
    )
    conn.commit()


def _clear_alert(conn, rule_key):
    active = _active_alert(conn, rule_key)
    if active:
        conn.execute(
            "UPDATE alerts SET ts_cleared=? WHERE id=?",
            (datetime.utcnow().isoformat(), active["id"]),
        )
        conn.commit()


def evaluate_rules(reading):
    """Threshold + persistence logic: a rule fires only after
    `streak_needed` consecutive breaches, and is re-armed only after
    the condition clears (synopsis M5)."""
    conditions_now = _evaluate_conditions(reading)
    conn = get_db()
    try:
        with _lock:
            for rule_key, rule in RULES.items():
                if rule_key == "node_offline":
                    continue  # handled separately, by absence of readings
                if rule_key in conditions_now:
                    _streaks[rule_key] += 1
                    if _streaks[rule_key] >= rule["streak_needed"]:
                        _raise_alert(conn, rule_key)
                else:
                    _streaks[rule_key] = 0
                    _clear_alert(conn, rule_key)
    finally:
        conn.close()


def check_node_offline():
    """No payload for 2 minutes -> Critical (checked by the simulator
    loop / could equally be a cron job in a real deployment)."""
    conn = get_db()
    try:
        last = conn.execute("SELECT ts FROM readings ORDER BY id DESC LIMIT 1").fetchone()
        if last:
            last_ts = datetime.fromisoformat(last["ts"])
            if datetime.utcnow() - last_ts > timedelta(minutes=2):
                _raise_alert(conn, "node_offline")
            else:
                _clear_alert(conn, "node_offline")
    finally:
        conn.close()


# ------------------------------------------------------------
# Ingest (Lane A) -- range/spike validation then insert
# ------------------------------------------------------------
RANGES = {
    "moisture_pct": (0, 100),
    "ph": (0, 14),
    "air_temp_c": (-10, 70),
    "soil_temp_c": (-10, 70),
    "humidity_pct": (0, 100),
}


def _in_range(field, value):
    if value is None:
        return True
    lo, hi = RANGES.get(field, (None, None))
    if lo is None:
        return True
    return lo <= value <= hi


def _safe_float(val):
    if val is None or val == "":
        return None
    try:
        import math
        f = float(val)
        return None if math.isnan(f) or math.isinf(f) else f
    except (TypeError, ValueError):
        return None


def record_reading(payload):
    """Direct in-process database ingestion for local serial hardware
    or remote field nodes. Stores reading, updates device last_seen,
    and triggers advisory rules."""
    device_id = payload.get("device_id", "pot-node-1")
    ts = payload.get("ts") or datetime.utcnow().isoformat()
    
    # Normalize field aliases between JSON, hardware, and schema
    moisture = payload.get("moisture_pct")
    if moisture is None:
        moisture = payload.get("moisture")
        
    temp = payload.get("air_temp_c")
    if temp is None:
        temp = payload.get("temperature") or payload.get("temp")
        
    hum = payload.get("humidity_pct")
    if hum is None:
        hum = payload.get("humidity") or payload.get("rh")
        
    soil_temp = payload.get("soil_temp_c") or payload.get("soil_temp")
    ph = payload.get("ph")

    reading = {
        "device_id": device_id,
        "ts": ts,
        "moisture_pct": _safe_float(moisture),
        "air_temp_c": _safe_float(temp),
        "humidity_pct": _safe_float(hum),
        "soil_temp_c": _safe_float(soil_temp),
        "ph": _safe_float(ph),
    }

    quarantined = any(not _in_range(f, reading[f]) for f in RANGES)

    if not quarantined:
        with _CACHE_LOCK:
            _LATEST_CACHE["row"] = dict(reading)
            _LATEST_CACHE["last_seen"] = reading["ts"]
            _LATEST_CACHE["fetched_at"] = time.time()

    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO readings (device_id, ts, moisture_pct, air_temp_c, humidity_pct, soil_temp_c, ph, quarantined)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (reading["device_id"], reading["ts"], reading["moisture_pct"], reading["air_temp_c"],
             reading["humidity_pct"], reading["soil_temp_c"], reading["ph"], int(quarantined)),
        )
        conn.execute("UPDATE devices SET last_seen=? WHERE name=?", (reading["ts"], reading["device_id"]))
        conn.commit()
    finally:
        conn.close()

    # Keep local SQLite telemetry.db in sync when primary connection actually used Postgres
    try:
        from db import is_postgres_enabled
        if is_postgres_enabled() and type(conn).__name__ != "Connection":
            lconn = sqlite3.connect(TELEMETRY_DB, timeout=10.0)
            try:
                lconn.execute(
                    """INSERT INTO readings (device_id, ts, moisture_pct, air_temp_c, humidity_pct, soil_temp_c, ph, quarantined)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (reading["device_id"], reading["ts"], reading["moisture_pct"], reading["air_temp_c"],
                     reading["humidity_pct"], reading["soil_temp_c"], reading["ph"], int(quarantined)),
                )
                lconn.execute("UPDATE devices SET last_seen=? WHERE name=?", (reading["ts"], reading["device_id"]))
                lconn.commit()
            finally:
                lconn.close()
    except Exception:
        pass

    if not quarantined:
        evaluate_rules(reading)
        try:
            from blueprints.sensor_reports import notify_new_reading
            notify_new_reading(reading["device_id"], reading["ts"])
        except Exception:
            pass

    return {"status": "ok", "quarantined": quarantined, "ts": ts}


@telemetry_bp.route("/api/telemetry", methods=["POST"])
def api_telemetry():
    """The HTTP ingest endpoint for field nodes."""
    token = request.headers.get("X-Device-Token")
    if token != DEVICE_TOKEN:
        return jsonify({"error": "invalid device token"}), 401

    payload = request.get_json(silent=True) or {}
    res = record_reading(payload)
    return jsonify(res)


@telemetry_bp.route("/api/latest")
def api_latest():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    serial_status = None
    try:
        from blueprints.hardware_serial import get_connection_status
        serial_status = get_connection_status()
    except Exception:
        pass

    now_mono = time.time()
    row_dict = None
    last_seen_ts = None
    with _CACHE_LOCK:
        if _LATEST_CACHE["row"] is not None and (now_mono - _LATEST_CACHE["fetched_at"]) < 30.0:
            row_dict = dict(_LATEST_CACHE["row"])
            last_seen_ts = _LATEST_CACHE["last_seen"]

    if row_dict is None:
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT * FROM readings WHERE COALESCE(quarantined, 0) = 0 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            device = conn.execute("SELECT last_seen FROM devices WHERE name='pot-node-1'").fetchone()
            if row:
                row_dict = dict(row)
                last_seen_ts = (device["last_seen"] if device and device["last_seen"] else row_dict.get("ts"))
                with _CACHE_LOCK:
                    _LATEST_CACHE["row"] = dict(row_dict)
                    _LATEST_CACHE["last_seen"] = last_seen_ts
                    _LATEST_CACHE["fetched_at"] = now_mono
        finally:
            conn.close()

    if not row_dict:
        return jsonify({"status": "no data yet", "serial_status": serial_status}), 200

    online = False
    seconds_ago = None
    if last_seen_ts:
        try:
            diff = (datetime.utcnow() - datetime.fromisoformat(str(last_seen_ts))).total_seconds()
            seconds_ago = round(max(0.0, diff), 1)
            # Active if a reading arrived within 75s (handles 20-45s Arduino cycle + DB latency)
            online = diff <= 75.0
        except Exception:
            online = False

    if not online and serial_status and serial_status.get("connected") and seconds_ago is not None and seconds_ago <= 120.0:
        online = True

    return jsonify({
        **row_dict,
        "node_online": online,
        "is_stale": not online,
        "freshness_status": "live" if online else "stale",
        "seconds_since_last_seen": seconds_ago,
        "serial_status": serial_status,
    })


@telemetry_bp.route("/api/history")
def api_history():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    hours = int(request.args.get("hours", 24))
    since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM readings WHERE ts >= ? AND COALESCE(quarantined, 0) = 0 ORDER BY ts ASC", (since,)
        ).fetchall()
    finally:
        conn.close()
    return jsonify([dict(r) for r in rows])


@telemetry_bp.route("/api/alerts")
def api_alerts():
    if "user_id" not in session:
        return jsonify({"error": "Authentication required"}), 401
    try:
        conn = get_db()
        rows = conn.execute(
            "SELECT * FROM alerts ORDER BY ts_raised DESC LIMIT 50"
        ).fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        return jsonify([])


@telemetry_bp.route("/telemetry")
def telemetry_dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))
    username = session.get("username", "User")
    
    try:
        from blueprints.assistant_module import log_activity
        conn = get_db()
        r = conn.execute("SELECT * FROM readings ORDER BY id DESC LIMIT 1").fetchone()
        conn.close()
        latest_reading = dict(r) if r else None
        m_val = latest_reading.get("moisture_pct") if latest_reading else None
        t_val = latest_reading.get("air_temp_c") if latest_reading else None
        log_activity(
            username=username,
            action_type="sensor_telemetry",
            description="Inspected IoT Sensor Node",
            details=f"Moisture: {m_val}%, Temp: {t_val}°C" if m_val is not None else "Sensor node monitored",
            page="/telemetry",
            profile_image=session.get("profile_image"),
            meta_json={
                "module": "sensor_telemetry",
                "reading": latest_reading,
                "hardware_status": get_hardware_status()
            }
        )
    except Exception as e:
        pass

    return render_template(
        "telemetry_dashboard.html",
        username=username,
        hardware_status=get_hardware_status(),
    )


# ------------------------------------------------------------
# Field-node simulator (stands in for the ESP32 until one is wired up)
# ------------------------------------------------------------
def _simulate_loop():
    import urllib.request
    state = {"moisture": 55.0, "ph": 6.5}
    while True:
        # Gentle random walk so trend charts look like real sensor drift,
        # occasionally wandering into alert territory so rules can be seen firing.
        state["moisture"] = max(5, min(98, state["moisture"] + random.uniform(-4, 3)))
        state["ph"] = max(4.0, min(8.5, state["ph"] + random.uniform(-0.1, 0.1)))
        payload = {
            "device_id": "pot-node-1",
            "moisture_pct": round(state["moisture"], 1),
            "air_temp_c": round(random.uniform(20, 34), 1),
            "humidity_pct": round(random.uniform(50, 92), 1),
            "soil_temp_c": round(random.uniform(18, 30), 1),
            "ph": round(state["ph"], 2),
        }
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:5000/api/telemetry",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json", "X-Device-Token": DEVICE_TOKEN},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=5)
        except Exception as e:
            print(f"[simulator] telemetry post failed: {e}")
        time.sleep(SIMULATE_INTERVAL_SEC)


def get_hardware_status():
    """Single source of truth for which sensor-node source is active:
      - 'serial'   -> real Arduino Uno over USB serial (connected or auto-scanning)
      - 'simulate' -> demo random-walk data, only when explicitly asked for
      - 'waiting'  -> no hardware currently connected (auto-scanning in background)
    """
    hardware_mode = os.environ.get("KRISHISENSE_HARDWARE_MODE", "auto").lower()
    if hardware_mode == "simulate" or SIMULATE:
        return "simulate"

    try:
        from blueprints.hardware_serial import get_connection_status
        status = get_connection_status()
        if status.get("connected"):
            return "serial"
    except Exception:
        pass

    try:
        from blueprints.hardware_serial import list_available_ports
        if list_available_ports():
            return "serial"
    except Exception as e:
        print(f"[telemetry] serial auto-detect unavailable: {e}")
    return "waiting"


def start_simulator_if_enabled():
    hardware_mode = os.environ.get("KRISHISENSE_HARDWARE_MODE", "auto").lower()
    if hardware_mode == "simulate" or SIMULATE:
        t = threading.Thread(target=_simulate_loop, daemon=True)
        t.start()
        print("[telemetry] demo simulator started (KRISHISENSE_HARDWARE_MODE=simulate)")
    else:
        # Start the background serial reader with auto-detection & auto-reconnect
        from blueprints.hardware_serial import start_hardware_reader
        start_hardware_reader()
        print("[telemetry] real hardware mode: background serial monitor active with auto-reconnect.")


@telemetry_bp.route("/api/plant-health")
def api_plant_health():
    if "user_id" not in session:
        return jsonify({"error": "Authentication required"}), 401
    try:
        from blueprints.hardware_serial import get_plant_health_state, _score_plant_health, _load_plant_health_model
        state = get_plant_health_state()
        if state.get("status") in ("healthy", "attention"):
            return jsonify(state)

        # Fallback to recent valid (non-quarantined) database readings ONLY if fresh (< 300s)
        conn = get_db()
        rows = conn.execute(
            "SELECT ts, ph, air_temp_c, humidity_pct, moisture_pct FROM readings WHERE COALESCE(quarantined, 0) = 0 ORDER BY id DESC LIMIT 10"
        ).fetchall()
        conn.close()

        if len(rows) >= 5:
            latest_ts = rows[0][0]
            try:
                age_sec = (datetime.utcnow() - datetime.fromisoformat(str(latest_ts))).total_seconds()
            except Exception:
                age_sec = None
            if age_sec is None or age_sec > 300.0:
                return jsonify({
                    "status": "stale",
                    "is_stale": True,
                    "last_reading_ts": latest_ts,
                    "seconds_since_last_seen": round(max(0.0, age_sec), 1) if age_sec is not None else None,
                    "message": f"Sensor node is offline/stale; last valid reading was at {latest_ts}."
                })

            ph_vals = [r[1] for r in rows if r[1] is not None]
            temp_vals = [r[2] for r in rows if r[2] is not None]
            hum_vals = [r[3] for r in rows if r[3] is not None]
            moist_vals = [r[4] for r in rows if r[4] is not None]
            if not (ph_vals and temp_vals and hum_vals and moist_vals):
                return jsonify({
                    "status": "unavailable",
                    "message": "Incomplete sensor readings; cannot compute plant health reliably."
                })

            import numpy as np
            _load_plant_health_model()
            avg = {
                "ph": float(np.mean(ph_vals)),
                "temperature": float(np.mean(temp_vals)),
                "humidity": float(np.mean(hum_vals)),
                "water_needed": float(np.mean([1 if m < 35 else 0 for m in moist_vals])),
            }
            res = _score_plant_health(avg)
            res["averaged_over"] = len(rows)
            res["is_stale"] = False
            res["last_reading_ts"] = latest_ts
            return jsonify(res)

        return jsonify(state)
    except Exception as e:
        return jsonify({"status": "unavailable", "message": str(e)})
