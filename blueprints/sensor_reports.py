"""
KrishiSense - Daily Sensor Activity Summary & Monthly Consolidated Reports
===========================================================================
Safe, additive module that:
1. Aggregates raw telemetry readings from `telemetry.db` (`readings` table)
   into idempotent per-day summaries in `daily_sensor_summaries`.
2. Evaluates each sensor independently (soil moisture, air temp, humidity,
   soil temp, soil pH) using crop/agronomic thresholds without mixing units.
3. Generates farmer-friendly health reports and actionable recommendations.
4. Consolidates Monthly Activity Reports to guarantee strictly ONE summary
   entry per calendar date per farmer/device.
5. Runs a background scheduler for automatic end-of-day finalization and
   offline-recovery backfill.
"""

import json
import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, request, session
from db import get_connection

sensor_reports_bp = Blueprint("sensor_reports_bp", __name__)

TELEMETRY_DB = "telemetry.db"
DEFAULT_TZ_NAME = os.environ.get("KRISHISENSE_TIMEZONE", "Asia/Kolkata")
EXPECTED_DAILY_READINGS = int(os.environ.get("KRISHISENSE_EXPECTED_DAILY_READINGS", "0") or 0)
MIN_READINGS_FOR_HEALTH = 3

_SUMMARY_LOCK = threading.Lock()
_SCHEDULER_STARTED = False
_LAST_LIVE_REFRESH = {}
_LIVE_REFRESH_INTERVAL_SEC = 60.0

SENSOR_SPECS = {
    "moisture_pct": {
        "label": "Soil Moisture",
        "unit": "%",
        "recommended": "35% – 75%",
    },
    "air_temp_c": {
        "label": "Air Temperature",
        "unit": "°C",
        "recommended": "18°C – 32°C",
    },
    "humidity_pct": {
        "label": "Air Humidity",
        "unit": "%",
        "recommended": "40% – 80%",
    },
    "soil_temp_c": {
        "label": "Soil Temperature",
        "unit": "°C",
        "recommended": "18°C – 30°C",
    },
    "ph": {
        "label": "Soil pH",
        "unit": "pH",
        "recommended": "6.0 – 7.2",
    },
}

STATUS_ORDER = {
    "Insufficient Data": 0,
    "Healthy": 1,
    "Moderate": 2,
    "Warning": 3,
    "Critical": 4,
}

STATUS_COLORS = {
    "Healthy": "green",
    "Moderate": "yellow",
    "Warning": "orange",
    "Critical": "red",
    "Insufficient Data": "grey",
}


def _get_tz():
    try:
        return ZoneInfo(DEFAULT_TZ_NAME)
    except Exception:
        return timezone(timedelta(hours=5, minutes=30))


def _get_db():
    return get_connection(TELEMETRY_DB, timeout=30.0)


def init_sensor_reports_db():
    """Create additive summary and farmer-device mapping tables without touching existing tables."""
    conn = _get_db()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS daily_sensor_summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_username TEXT NOT NULL DEFAULT '__global__',
                device_id TEXT NOT NULL,
                summary_date TEXT NOT NULL,
                total_readings INTEGER NOT NULL DEFAULT 0,
                valid_readings_json TEXT,
                uptime_minutes REAL,
                data_availability_pct REAL,
                overall_status TEXT NOT NULL DEFAULT 'Insufficient Data',
                health_color TEXT NOT NULL DEFAULT 'grey',
                summary_text TEXT,
                recommendations_json TEXT,
                is_finalized INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                UNIQUE(farmer_username, device_id, summary_date)
            );
            CREATE INDEX IF NOT EXISTS idx_daily_summaries_lookup
                ON daily_sensor_summaries(farmer_username, summary_date);
            CREATE INDEX IF NOT EXISTS idx_daily_summaries_device_date
                ON daily_sensor_summaries(device_id, summary_date);

            CREATE TABLE IF NOT EXISTS farmer_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_username TEXT NOT NULL,
                device_id TEXT NOT NULL,
                label TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(farmer_username, device_id)
            );
        """)
        conn.commit()
    finally:
        conn.close()


def _parse_ts_to_local(ts_str, tz):
    """Parse ISO timestamp string into timezone-aware local datetime."""
    if not ts_str:
        return None
    s = str(ts_str).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            # Stored readings from datetime.utcnow().isoformat() are UTC-naive;
            # treat naive timestamps consistently as UTC if TZ is non-UTC, or local?
            # In telemetry_module.py line 99 & 247: datetime.utcnow().isoformat() is used.
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(tz)
    except Exception:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(s[:19], fmt).replace(tzinfo=timezone.utc)
                return dt.astimezone(tz)
            except Exception:
                continue
        return None


def _is_valid_number(val):
    if val is None:
        return False
    try:
        f = float(val)
        return not (math.isnan(f) or math.isinf(f))
    except (TypeError, ValueError):
        return False


def _evaluate_sensor_health(sensor_key, avg_val, count):
    """Evaluate individual sensor health and return (status, message, action)."""
    if count < MIN_READINGS_FOR_HEALTH or avg_val is None:
        return (
            "Insufficient Data",
            "Not enough valid readings collected today for a reliable assessment.",
            "Keep the sensor node powered and connected to collect more readings.",
        )

    if sensor_key == "moisture_pct":
        if avg_val < 20 or avg_val > 92:
            if avg_val < 20:
                return ("Critical", "Soil is severely dry.", "Irrigate immediately to prevent crop wilting.")
            return ("Critical", "Soil is severely waterlogged.", "Stop irrigation and open drainage channels immediately.")
        if avg_val < 30 or avg_val > 85:
            if avg_val < 30:
                return ("Warning", "Soil moisture is below the comfort band.", "Schedule irrigation soon to support root uptake.")
            return ("Warning", "Soil is overly wet.", "Pause watering and inspect field drainage.")
        if avg_val < 35 or avg_val > 75:
            return ("Moderate", "Soil moisture is slightly outside the ideal band.", "Monitor moisture over the next few hours before watering.")
        return ("Healthy", "Soil moisture is in the optimal comfort zone.", "Maintain your current watering schedule.")

    if sensor_key == "air_temp_c":
        if avg_val > 38 or avg_val < 10:
            if avg_val > 38:
                return ("Critical", "Extreme heat stress conditions detected.", "Provide shade/mulch and irrigate in the cool evening.")
            return ("Critical", "Extreme cold stress conditions detected.", "Protect sensitive seedlings with frost/cold covers.")
        if avg_val > 36 or avg_val < 15:
            return ("Warning", "Temperature is stressful for most crops.", "Adjust irrigation timing to early morning or evening.")
        if avg_val > 32 or avg_val < 18:
            return ("Moderate", "Temperature is slightly outside the ideal range.", "Keep an eye on leaf hydration during peak afternoon.")
        return ("Healthy", "Air temperature is ideal for healthy crop growth.", "No temperature action needed.")

    if sensor_key == "humidity_pct":
        if avg_val > 92 or avg_val < 20:
            if avg_val > 92:
                return ("Critical", "Very high humidity increases fungal blight risk.", "Improve airflow and inspect leaves for fungal spots.")
            return ("Critical", "Extremely dry air increases water loss.", "Increase mulching and check soil moisture.")
        if avg_val > 85 or avg_val < 30:
            if avg_val > 85:
                return ("Warning", "High humidity favors fungal diseases.", "Run a Leaf Disease Scan and avoid overhead watering.")
            return ("Warning", "Low air humidity detected.", "Monitor crops for rapid moisture evaporation.")
        if avg_val > 80 or avg_val < 40:
            return ("Moderate", "Humidity is slightly outside the comfort band.", "Continue routine field observation.")
        return ("Healthy", "Humidity levels are balanced and normal.", "No humidity intervention required.")

    if sensor_key == "soil_temp_c":
        if avg_val > 36 or avg_val < 12:
            return ("Critical", "Soil temperature is at extreme levels for roots.", "Apply organic mulch to stabilize root-zone temperature.")
        if avg_val > 34 or avg_val < 14:
            return ("Warning", "Soil temperature is outside the safe root zone.", "Use mulching or light evening irrigation to moderate soil heat.")
        if avg_val > 30 or avg_val < 18:
            return ("Moderate", "Soil temperature is slightly off-optimal.", "Monitor root-zone conditions.")
        return ("Healthy", "Soil temperature is ideal for root activity.", "Conditions are favorable for nutrient uptake.")

    if sensor_key == "ph":
        if avg_val < 4.8 or avg_val > 8.2:
            if avg_val < 4.8:
                return ("Critical", "Soil is strongly acidic, blocking nutrient uptake.", "Apply agricultural lime based on soil test dosage.")
            return ("Critical", "Soil is strongly alkaline, risking micronutrient lockup.", "Apply organic compost or gypsum to lower pH.")
        if avg_val < 5.5 or avg_val > 7.5:
            if avg_val < 5.5:
                return ("Warning", "Soil is acidic.", "Consider applying agricultural lime to bring pH toward 6.5.")
            return ("Warning", "Soil is alkaline.", "Add organic matter or gypsum to improve iron and zinc availability.")
        if avg_val < 6.0 or avg_val > 7.2:
            return ("Moderate", "Soil pH is slightly outside the neutral ideal.", "Plan gradual organic soil conditioning.")
        return ("Healthy", "Soil pH is well-balanced for nutrient absorption.", "Soil chemistry is in great shape.")

    return ("Insufficient Data", "Unknown sensor type.", "")


def resolve_farmer_devices(farmer_username):
    """Return device_ids associated with a farmer, defaulting to ['pot-node-1'] if none mapped."""
    conn = _get_db()
    try:
        rows = conn.execute(
            "SELECT device_id FROM farmer_devices WHERE LOWER(farmer_username) = LOWER(?) ORDER BY id",
            (str(farmer_username or ""),),
        ).fetchall()
        if rows:
            return [r["device_id"] for r in rows]
        dev_rows = conn.execute("SELECT name FROM devices ORDER BY id").fetchall()
        if dev_rows:
            return [r["name"] for r in dev_rows]
    except Exception:
        pass
    finally:
        conn.close()
    return ["pot-node-1"]


def assign_farmer_device(farmer_username, device_id, label=None):
    """Safely associate a sensor device with a farmer (idempotent)."""
    conn = _get_db()
    try:
        conn.execute(
            """INSERT OR IGNORE INTO farmer_devices (farmer_username, device_id, label, created_at)
               VALUES (?, ?, ?, ?)""",
            (str(farmer_username), str(device_id), label or str(device_id), datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def compute_and_store_daily_summary(summary_date, device_id="pot-node-1", farmer_username="__global__", finalize=False):
    """
    Idempotently compute and upsert the daily sensor summary for (farmer_username, device_id, summary_date).
    Uses timezone-aware day boundaries so midnight boundaries are handled accurately.
    """
    tz = _get_tz()
    target_day = datetime.strptime(summary_date, "%Y-%m-%d").date()
    day_start_local = datetime(target_day.year, target_day.month, target_day.day, 0, 0, 0, tzinfo=tz)
    day_end_local = day_start_local + timedelta(days=1)

    # Expand SQL pre-filter window by +/- 1 day in UTC to catch any timezone-shifted ISO strings
    utc_low = (day_start_local - timedelta(hours=14)).astimezone(timezone.utc).strftime("%Y-%m-%d")
    utc_high = (day_end_local + timedelta(hours=14)).astimezone(timezone.utc).strftime("%Y-%m-%d")

    conn = _get_db()
    try:
        rows = conn.execute(
            """SELECT ts, moisture_pct, air_temp_c, humidity_pct, soil_temp_c, ph
               FROM readings
               WHERE device_id = ?
                 AND COALESCE(quarantined, 0) = 0
                 AND substr(ts, 1, 10) >= ?
                 AND substr(ts, 1, 10) <= ?
               ORDER BY ts ASC, id ASC""",
            (device_id, utc_low, utc_high),
        ).fetchall()
    finally:
        conn.close()

    # Filter strictly by local timezone date and deduplicate identical (ts, sensor_tuple) readings
    day_readings = []
    seen_ts = set()
    for r in rows:
        local_dt = _parse_ts_to_local(r["ts"], tz)
        if local_dt is None:
            continue
        if not (day_start_local <= local_dt < day_end_local):
            continue
        dedupe_key = (
            local_dt.isoformat(),
            r["moisture_pct"],
            r["air_temp_c"],
            r["humidity_pct"],
            r["soil_temp_c"],
            r["ph"],
        )
        if dedupe_key in seen_ts:
            continue
        seen_ts.add(dedupe_key)
        day_readings.append((local_dt, r))

    total_readings = len(day_readings)
    sensor_stats = {}
    worst_rank = 0
    overall_status = "Insufficient Data"
    recommendations = []
    summary_parts = []

    for key, spec in SENSOR_SPECS.items():
        vals = [float(r[key]) for _, r in day_readings if _is_valid_number(r[key])]
        cnt = len(vals)
        if cnt > 0:
            avg_v = round(sum(vals) / cnt, 2)
            min_v = round(min(vals), 2)
            max_v = round(max(vals), 2)
            first_v = round(vals[0], 2)
            last_v = round(vals[-1], 2)
        else:
            avg_v = min_v = max_v = first_v = last_v = None

        status, explanation, action = _evaluate_sensor_health(key, avg_v, cnt)
        rank = STATUS_ORDER.get(status, 0)
        if rank > worst_rank:
            worst_rank = rank
            overall_status = status

        sensor_stats[key] = {
            "label": spec["label"],
            "unit": spec["unit"],
            "recommended": spec["recommended"],
            "count": cnt,
            "avg": avg_v,
            "min": min_v,
            "max": max_v,
            "first": first_v,
            "last": last_v,
            "status": status,
            "color": STATUS_COLORS[status],
            "explanation": explanation,
            "action": action,
        }

        if cnt >= MIN_READINGS_FOR_HEALTH and avg_v is not None:
            summary_parts.append(f"{spec['label']}: Average {avg_v}{spec['unit']} – {status}")
            if status in ("Moderate", "Warning", "Critical") and action:
                recommendations.append(f"[{spec['label']}] {action}")

    if overall_status == "Insufficient Data":
        summary_text = (
            f"Only {total_readings} reading(s) recorded on {summary_date}. "
            f"At least {MIN_READINGS_FOR_HEALTH} valid readings per sensor are needed for a reliable plant health report."
        )
        recommendations = ["Ensure your sensor node is powered on and sending readings regularly."]
    else:
        summary_text = "; ".join(summary_parts) + f". Total valid readings: {total_readings:,}. Overall Status: {overall_status}."
        if not recommendations:
            recommendations = ["All monitored sensors are within healthy ranges. Continue your current care schedule."]

    uptime_minutes = None
    if total_readings >= 2:
        span_sec = (day_readings[-1][0] - day_readings[0][0]).total_seconds()
        uptime_minutes = round(max(span_sec / 60.0, 0.0), 1)

    data_availability_pct = None
    if EXPECTED_DAILY_READINGS > 0:
        data_availability_pct = round(min((total_readings / EXPECTED_DAILY_READINGS) * 100.0, 100.0), 1)

    health_color = STATUS_COLORS.get(overall_status, "grey")
    prediction = _build_daily_prediction(sensor_stats, total_readings, overall_status)
    now_iso = datetime.now(tz).isoformat()
    today_local = datetime.now(tz).strftime("%Y-%m-%d")
    is_final = 1 if (finalize or summary_date < today_local) else 0

    with _SUMMARY_LOCK:
        conn = _get_db()
        try:
            conn.execute(
                """INSERT INTO daily_sensor_summaries (
                       farmer_username, device_id, summary_date, total_readings,
                       valid_readings_json, uptime_minutes, data_availability_pct,
                       overall_status, health_color, summary_text, recommendations_json,
                       is_finalized, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(farmer_username, device_id, summary_date) DO UPDATE SET
                       total_readings = excluded.total_readings,
                       valid_readings_json = excluded.valid_readings_json,
                       uptime_minutes = excluded.uptime_minutes,
                       data_availability_pct = excluded.data_availability_pct,
                       overall_status = excluded.overall_status,
                       health_color = excluded.health_color,
                       summary_text = excluded.summary_text,
                       recommendations_json = excluded.recommendations_json,
                       is_finalized = CASE
                           WHEN daily_sensor_summaries.is_finalized = 1 AND excluded.is_finalized = 1 THEN 1
                           ELSE excluded.is_finalized
                       END,
                       updated_at = excluded.updated_at""",
                (
                    farmer_username,
                    device_id,
                    summary_date,
                    total_readings,
                    json.dumps(sensor_stats),
                    uptime_minutes,
                    data_availability_pct,
                    overall_status,
                    health_color,
                    summary_text,
                    json.dumps(recommendations),
                    is_final,
                    now_iso,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "farmer_username": farmer_username,
        "device_id": device_id,
        "summary_date": summary_date,
        "total_readings": total_readings,
        "sensors": sensor_stats,
        "uptime_minutes": uptime_minutes,
        "data_availability_pct": data_availability_pct,
        "overall_status": overall_status,
        "health_color": health_color,
        "summary_text": summary_text,
        "recommendations": recommendations,
        "prediction": prediction,
        "is_finalized": bool(is_final),
        "updated_at": now_iso,
    }


def _build_daily_prediction(sensor_stats, total_readings, overall_status):
    """Generate a farmer-friendly next-day prediction based on sensor averages & intra-day trends."""
    if total_readings < MIN_READINGS_FOR_HEALTH or overall_status == "Insufficient Data":
        return {
            "outlook": "Insufficient Data",
            "color": "grey",
            "headline": "Not enough sensor readings to forecast tomorrow's field condition.",
            "guidance": "Keep the sensor node online to collect at least 3 valid readings for an accurate prediction.",
        }

    m = sensor_stats.get("moisture_pct") or {}
    t = sensor_stats.get("air_temp_c") or {}
    h = sensor_stats.get("humidity_pct") or {}
    p = sensor_stats.get("ph") or {}

    alerts = []
    outlook = "Stable & Favorable"
    color = "green"

    # Moisture trend prediction
    if m.get("avg") is not None:
        m_avg = m["avg"]
        m_delta = (m["last"] - m["first"]) if (m.get("first") is not None and m.get("last") is not None) else 0.0
        if m_avg < 30 or (m_avg < 38 and m_delta < -3.0):
            outlook = "Irrigation Needed Soon"
            color = "orange" if m_avg < 30 else "yellow"
            alerts.append(
                f"Soil moisture averaged {m_avg}% (trend {m_delta:+.1f}%). Moisture is likely to drop further tomorrow — plan irrigation."
            )
        elif m_avg > 82:
            outlook = "Drainage / Over-Watering Risk"
            color = "orange"
            alerts.append(
                f"Soil moisture averaged {m_avg}%. Pause watering tomorrow to avoid root waterlogging."
            )

    # Fungal blight / heat stress forecast
    if h.get("avg") is not None and t.get("avg") is not None:
        if h["avg"] > 82 and 18 <= t["avg"] <= 30:
            if color == "green":
                outlook = "Moderate Fungal Risk"
                color = "yellow"
            alerts.append(
                f"Warm & humid conditions (Temp {t['avg']}°C, Humidity {h['avg']}%) increase leaf blight risk — inspect leaves tomorrow."
            )
        elif t["avg"] > 36:
            outlook = "Heat Stress Expected"
            color = "red" if t["avg"] > 38 else "orange"
            alerts.append(
                f"High air temperature ({t['avg']}°C) detected. Irrigate in early morning or evening to protect crops."
            )

    # Soil pH forecast
    if p.get("avg") is not None and (p["avg"] < 5.5 or p["avg"] > 7.5):
        if color == "green":
            outlook = "Soil pH Attention"
            color = "yellow"
        alerts.append(
            f"Soil pH averaged {p['avg']}. Plan soil conditioning ({'lime' if p['avg'] < 5.5 else 'organic compost/gypsum'}) for better nutrient uptake."
        )

    if not alerts:
        alerts.append(
            "Soil moisture, temperature, humidity, and pH are all steady and within healthy crop ranges for the next 24 hours."
        )

    return {
        "outlook": outlook,
        "color": color,
        "headline": f"Tomorrow's Field Outlook: {outlook}",
        "guidance": " ".join(alerts),
    }


def _get_day_series(summary_date, device_id):
    """Return downsampled chronological sensor points for the daily activity chart."""
    tz = _get_tz()
    target_day = datetime.strptime(summary_date, "%Y-%m-%d").date()
    day_start_local = datetime(target_day.year, target_day.month, target_day.day, 0, 0, 0, tzinfo=tz)
    day_end_local = day_start_local + timedelta(days=1)
    utc_low = (day_start_local - timedelta(hours=14)).astimezone(timezone.utc).strftime("%Y-%m-%d")
    utc_high = (day_end_local + timedelta(hours=14)).astimezone(timezone.utc).strftime("%Y-%m-%d")

    conn = _get_db()
    try:
        rows = conn.execute(
            """SELECT ts, moisture_pct, air_temp_c, humidity_pct, soil_temp_c, ph
               FROM readings
               WHERE device_id = ?
                 AND COALESCE(quarantined, 0) = 0
                 AND substr(ts, 1, 10) >= ?
                 AND substr(ts, 1, 10) <= ?
               ORDER BY ts ASC, id ASC""",
            (device_id, utc_low, utc_high),
        ).fetchall()
    finally:
        conn.close()

    pts = []
    for r in rows:
        dt = _parse_ts_to_local(r["ts"], tz)
        if dt and day_start_local <= dt < day_end_local:
            pts.append({
                "time": dt.strftime("%H:%M"),
                "moisture_pct": r["moisture_pct"],
                "air_temp_c": r["air_temp_c"],
                "humidity_pct": r["humidity_pct"],
                "soil_temp_c": r["soil_temp_c"],
                "ph": r["ph"],
            })

    # Downsample evenly if > 120 points so chart stays fast on mobile/low-network
    if len(pts) > 120:
        step = max(1, len(pts) // 120)
        pts = pts[::step]
    return pts


def backfill_missing_summaries(days_back=90):
    """Discover all dates in `readings` and ensure daily summaries exist (recovery after downtime)."""
    tz = _get_tz()
    today_str = datetime.now(tz).strftime("%Y-%m-%d")
    conn = _get_db()
    try:
        rows = conn.execute(
            """SELECT DISTINCT device_id, substr(ts, 1, 10) AS raw_day
               FROM readings
               WHERE COALESCE(quarantined, 0) = 0
                 AND ts IS NOT NULL
               ORDER BY raw_day DESC LIMIT ?""",
            (days_back * 4,),
        ).fetchall()
        existing = set(
            (r["device_id"], r["summary_date"], r["is_finalized"])
            for r in conn.execute(
                "SELECT device_id, summary_date, is_finalized FROM daily_sensor_summaries WHERE farmer_username = '__global__'"
            ).fetchall()
        )
    finally:
        conn.close()

    existing_final = {(d, dt) for (d, dt, fin) in existing if fin == 1}
    seen_pairs = set()
    for r in rows:
        dev = r["device_id"] or "pot-node-1"
        raw_day = r["raw_day"]
        if not raw_day:
            continue
        if (dev, raw_day) in seen_pairs:
            continue
        seen_pairs.add((dev, raw_day))
        if raw_day < today_str and (dev, raw_day) in existing_final:
            continue
        try:
            compute_and_store_daily_summary(raw_day, device_id=dev, farmer_username="__global__", finalize=(raw_day < today_str))
        except Exception as e:
            print(f"[sensor_reports] Backfill skip {dev} {raw_day}: {e}")


def notify_new_reading(device_id, ts_str):
    """Throttled non-blocking hook called when a new reading arrives."""
    now = time.time()
    last = _LAST_LIVE_REFRESH.get(device_id, 0.0)
    if (now - last) < _LIVE_REFRESH_INTERVAL_SEC:
        return
    _LAST_LIVE_REFRESH[device_id] = now

    def _bg():
        try:
            tz = _get_tz()
            dt = _parse_ts_to_local(ts_str, tz) or datetime.now(tz)
            day_str = dt.strftime("%Y-%m-%d")
            compute_and_store_daily_summary(day_str, device_id=device_id, farmer_username="__global__", finalize=False)
        except Exception as e:
            print(f"[sensor_reports] Live refresh error: {e}")

    threading.Thread(target=_bg, daemon=True).start()


def start_daily_summary_scheduler():
    """Start background scheduler that backfills missed days and finalizes end-of-day summaries."""
    global _SCHEDULER_STARTED
    if _SCHEDULER_STARTED:
        return
    _SCHEDULER_STARTED = True

    def _loop():
        time.sleep(2)
        try:
            backfill_missing_summaries(days_back=90)
        except Exception as e:
            print(f"[sensor_reports] Initial backfill error: {e}")

        while True:
            time.sleep(300)  # Every 5 minutes: update today & finalize yesterday
            try:
                tz = _get_tz()
                now_local = datetime.now(tz)
                today_str = now_local.strftime("%Y-%m-%d")
                yesterday_str = (now_local - timedelta(days=1)).strftime("%Y-%m-%d")
                conn = _get_db()
                try:
                    devs = [r["name"] for r in conn.execute("SELECT name FROM devices").fetchall()] or ["pot-node-1"]
                finally:
                    conn.close()
                for dev in devs:
                    compute_and_store_daily_summary(yesterday_str, device_id=dev, farmer_username="__global__", finalize=True)
                    compute_and_store_daily_summary(today_str, device_id=dev, farmer_username="__global__", finalize=False)
            except Exception as e:
                print(f"[sensor_reports] Scheduler tick error: {e}")

    threading.Thread(target=_loop, daemon=True).start()


def _resolve_farmer_scope(username):
    """Return (farmer_key, device_id) for the logged-in user."""
    devices = resolve_farmer_devices(username)
    req_dev = request.args.get("device_id")
    if req_dev and req_dev in devices:
        device_id = req_dev
    else:
        device_id = devices[0] if devices else "pot-node-1"

    conn = _get_db()
    try:
        mapped = conn.execute(
            "SELECT 1 FROM farmer_devices WHERE LOWER(farmer_username) = LOWER(?) AND device_id = ?",
            (str(username or ""), device_id),
        ).fetchone()
    finally:
        conn.close()

    farmer_key = str(username).lower() if mapped else "__global__"
    return farmer_key, device_id


@sensor_reports_bp.route("/api/sensor-reports/daily")
def api_daily_sensor_report():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    tz = _get_tz()
    today_str = datetime.now(tz).strftime("%Y-%m-%d")
    req_date = (request.args.get("date") or "").strip()
    if not req_date:
        # Default to latest date with readings if today has none, else today
        conn = _get_db()
        try:
            row = conn.execute(
                "SELECT MAX(substr(ts, 1, 10)) AS max_d FROM readings WHERE COALESCE(quarantined, 0) = 0"
            ).fetchone()
            req_date = (row["max_d"] if row and row["max_d"] else today_str)
        finally:
            conn.close()

    try:
        datetime.strptime(req_date, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD."}), 400

    farmer_key, device_id = _resolve_farmer_scope(session.get("username"))
    summary = compute_and_store_daily_summary(
        req_date,
        device_id=device_id,
        farmer_username=farmer_key,
        finalize=(req_date < today_str),
    )
    summary["series"] = _get_day_series(req_date, device_id)
    summary["timezone"] = DEFAULT_TZ_NAME
    if "prediction" not in summary:
        summary["prediction"] = _build_daily_prediction(
            summary.get("sensors") or {},
            summary.get("total_readings") or 0,
            summary.get("overall_status") or "Insufficient Data",
        )
    return jsonify(summary)


@sensor_reports_bp.route("/api/sensor-reports/month-dates")
def api_month_sensor_dates():
    """Return all consolidated daily sensor summaries for a calendar month (1-12 or YYYY-MM)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    month_param = (request.args.get("month") or "").strip()
    if not month_param:
        return jsonify({"error": "month parameter is required"}), 400

    farmer_key, device_id = _resolve_farmer_scope(session.get("username"))
    tz = _get_tz()
    today_str = datetime.now(tz).strftime("%Y-%m-%d")

    # Support either 'MM' (e.g. '11' or '12' across any year) or 'YYYY-MM'
    if len(month_param) <= 2 and month_param.isdigit():
        mm = month_param.zfill(2)
        where_expr = "strftime('%m', ts) = ?"
        sum_where = "strftime('%m', summary_date) = ?"
        arg = mm
    else:
        where_expr = "substr(ts, 1, 7) = ?"
        sum_where = "substr(summary_date, 1, 7) = ?"
        arg = month_param

    conn = _get_db()
    try:
        raw_days = conn.execute(
            f"""SELECT DISTINCT substr(ts, 1, 10) AS d
                FROM readings
                WHERE device_id = ? AND COALESCE(quarantined, 0) = 0 AND {where_expr}
                ORDER BY d ASC""",
            (device_id, arg),
        ).fetchall()
        existing = conn.execute(
            f"""SELECT summary_date, is_finalized
                FROM daily_sensor_summaries
                WHERE farmer_username = ? AND device_id = ? AND {sum_where}""",
            (farmer_key, device_id, arg),
        ).fetchall()
    finally:
        conn.close()

    final_set = {r["summary_date"] for r in existing if r["is_finalized"] == 1}
    for r in raw_days:
        d_str = r["d"]
        if d_str and (d_str >= today_str or d_str not in final_set):
            compute_and_store_daily_summary(
                d_str, device_id=device_id, farmer_username=farmer_key, finalize=(d_str < today_str)
            )

    conn = _get_db()
    try:
        rows = conn.execute(
            f"""SELECT summary_date, total_readings, valid_readings_json, overall_status, health_color
                FROM daily_sensor_summaries
                WHERE farmer_username = ? AND device_id = ? AND {sum_where} AND total_readings > 0
                ORDER BY summary_date DESC""",
            (farmer_key, device_id, arg),
        ).fetchall()
    finally:
        conn.close()

    days = {}
    for r in rows:
        sensors = json.loads(r["valid_readings_json"] or "{}")
        days[r["summary_date"]] = {
            "date": r["summary_date"],
            "total_readings": r["total_readings"],
            "overall_status": r["overall_status"],
            "health_color": r["health_color"],
            "sensors": {
                k: {"avg": v.get("avg"), "unit": v.get("unit")}
                for k, v in sensors.items()
                if v.get("avg") is not None
            },
        }
    return jsonify({"month": month_param, "device_id": device_id, "days": days})


@sensor_reports_bp.route("/api/sensor-reports/monthly")
def api_monthly_sensor_report():
    """
    Return strictly ONE consolidated daily summary per calendar date in the selected month,
    plus monthly sensor aggregates, health-day counts, and daily trend series.
    """
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    tz = _get_tz()
    now_local = datetime.now(tz)
    req_month = (request.args.get("month") or "").strip()
    if not req_month:
        conn = _get_db()
        try:
            row = conn.execute(
                "SELECT MAX(substr(ts, 1, 7)) AS max_m FROM readings WHERE COALESCE(quarantined, 0) = 0"
            ).fetchone()
            req_month = (row["max_m"] if row and row["max_m"] else now_local.strftime("%Y-%m"))
        finally:
            conn.close()

    try:
        month_dt = datetime.strptime(req_month, "%Y-%m")
    except ValueError:
        return jsonify({"error": "Invalid month format. Use YYYY-MM."}), 400

    farmer_key, device_id = _resolve_farmer_scope(session.get("username"))
    today_str = now_local.strftime("%Y-%m-%d")

    # Ensure all dates in this month that have raw readings are consolidated once (idempotent)
    conn = _get_db()
    try:
        raw_days = conn.execute(
            """SELECT DISTINCT substr(ts, 1, 10) AS d
               FROM readings
               WHERE device_id = ?
                 AND COALESCE(quarantined, 0) = 0
                 AND substr(ts, 1, 7) = ?
               ORDER BY d ASC""",
            (device_id, req_month),
        ).fetchall()
        existing_rows = conn.execute(
            """SELECT summary_date, is_finalized
               FROM daily_sensor_summaries
               WHERE farmer_username = ? AND device_id = ? AND substr(summary_date, 1, 7) = ?""",
            (farmer_key, device_id, req_month),
        ).fetchall()
    finally:
        conn.close()

    finalized_set = {r["summary_date"] for r in existing_rows if r["is_finalized"] == 1}
    for r in raw_days:
        d_str = r["d"]
        if d_str and (d_str >= today_str or d_str not in finalized_set):
            compute_and_store_daily_summary(
                d_str,
                device_id=device_id,
                farmer_username=farmer_key,
                finalize=(d_str < today_str),
            )

    # Read consolidated daily summaries (strictly 1 row per date due to UNIQUE constraint)
    conn = _get_db()
    try:
        rows = conn.execute(
            """SELECT summary_date, total_readings, valid_readings_json, uptime_minutes,
                      data_availability_pct, overall_status, health_color, summary_text,
                      recommendations_json, updated_at
               FROM daily_sensor_summaries
               WHERE farmer_username = ?
                 AND device_id = ?
                 AND substr(summary_date, 1, 7) = ?
                 AND total_readings > 0
               ORDER BY summary_date ASC""",
            (farmer_key, device_id, req_month),
        ).fetchall()
    finally:
        conn.close()

    days = []
    status_counts = {
        "Healthy": 0,
        "Moderate": 0,
        "Warning": 0,
        "Critical": 0,
        "Insufficient Data": 0,
    }
    total_month_readings = 0
    sensor_accum = {k: {"sum_weighted": 0.0, "count": 0, "min": None, "max": None} for k in SENSOR_SPECS}

    for r in rows:
        sensors = json.loads(r["valid_readings_json"] or "{}")
        recs = json.loads(r["recommendations_json"] or "[]")
        st = r["overall_status"] or "Insufficient Data"
        status_counts[st] = status_counts.get(st, 0) + 1
        total_month_readings += int(r["total_readings"] or 0)

        for sk, acc in sensor_accum.items():
            s_info = sensors.get(sk) or {}
            cnt = s_info.get("count") or 0
            avg_v = s_info.get("avg")
            min_v = s_info.get("min")
            max_v = s_info.get("max")
            if cnt > 0 and avg_v is not None:
                acc["sum_weighted"] += float(avg_v) * cnt
                acc["count"] += cnt
            if min_v is not None:
                acc["min"] = min_v if acc["min"] is None else min(acc["min"], min_v)
            if max_v is not None:
                acc["max"] = max_v if acc["max"] is None else max(acc["max"], max_v)

        days.append({
            "date": r["summary_date"],
            "display_date": datetime.strptime(r["summary_date"], "%Y-%m-%d").strftime("%d %b"),
            "total_readings": r["total_readings"],
            "sensors": sensors,
            "uptime_minutes": r["uptime_minutes"],
            "data_availability_pct": r["data_availability_pct"],
            "overall_status": st,
            "health_color": r["health_color"],
            "summary_text": r["summary_text"],
            "recommendations": recs,
            "updated_at": r["updated_at"],
        })

    monthly_sensors = {}
    for sk, spec in SENSOR_SPECS.items():
        acc = sensor_accum[sk]
        monthly_sensors[sk] = {
            "label": spec["label"],
            "unit": spec["unit"],
            "avg": round(acc["sum_weighted"] / acc["count"], 2) if acc["count"] > 0 else None,
            "min": acc["min"],
            "max": acc["max"],
            "total_valid": acc["count"],
        }

    return jsonify({
        "month": req_month,
        "month_label": month_dt.strftime("%B %Y"),
        "device_id": device_id,
        "total_readings": total_month_readings,
        "days_count": len(days),
        "status_counts": status_counts,
        "monthly_sensors": monthly_sensors,
        "days": days,
    })


@sensor_reports_bp.route("/api/sensor-reports/recalculate", methods=["POST"])
def api_recalculate_sensor_reports():
    """Safely recalculate daily summaries (e.g., after historical reading corrections)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    req_date = (data.get("date") or "").strip()
    if not req_date:
        return jsonify({"error": "date (YYYY-MM-DD) is required"}), 400
    try:
        datetime.strptime(req_date, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD."}), 400

    farmer_key, device_id = _resolve_farmer_scope(session.get("username"))
    tz = _get_tz()
    today_str = datetime.now(tz).strftime("%Y-%m-%d")
    res = compute_and_store_daily_summary(
        req_date,
        device_id=device_id,
        farmer_username=farmer_key,
        finalize=(req_date < today_str),
    )
    return jsonify({"status": "ok", "summary": res})
