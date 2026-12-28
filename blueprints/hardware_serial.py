"""
Real Arduino / ESP32 sensor-node reader over USB serial.
------------------------------------------------------------------------
Reads the physical Arduino UNO node (pH probe + DHT11 + HW-080 soil moisture + LCD)
over USB serial, parses structured JSON (or legacy block/inline formats),
updates the database directly and immediately, evaluates advisory rules,
and scores plant health on rolling averages.

Features:
  - Continuous automatic port detection and auto-reconnection.
  - Native JSON parsing with sensor failure handling (null support).
  - Direct local DB updates + remote HTTP telemetry forwarding if configured.
  - Single background daemon thread preventing duplicate serial port locks.
"""
import json
import os
import re
import sys
import time
import queue
import threading
from collections import deque
from datetime import datetime

import numpy as np

DEVICE_TOKEN = os.environ.get("KRISHISENSE_DEVICE_TOKEN", "demo-node-token")
SERIAL_PORT_ENV = os.environ.get("KRISHISENSE_SERIAL_PORT")  # None => auto-detect
SERIAL_BAUD = int(os.environ.get("KRISHISENSE_SERIAL_BAUD", "9600"))
TELEMETRY_URL = os.environ.get("KRISHISENSE_TELEMETRY_URL", "http://127.0.0.1:5000/api/telemetry")
DEVICE_ID = os.environ.get("KRISHISENSE_DEVICE_ID", "pot-node-1")

PLANT_HEALTH_MODEL_PATH = os.path.join("saved_models", "plant_health_random_forest.pkl")
MODEL_FEATURES = ["PHvalues", "temperature", "humidity", "water needed or not"]
WINDOW_SIZE = 10  # readings to average before scoring plant health

# Soil ADC calibration defaults
SOIL_RAW_DRY = 900
SOIL_RAW_WET = 300

_last_raw_readings = deque(maxlen=WINDOW_SIZE)
_health_state = {
    "status": "warming_up",
    "message": f"Waiting for hardware readings...",
    "readings_collected": 0,
    "port": None,
    "baud": SERIAL_BAUD,
    "connected": False,
    "updated_at": None,
}
_health_lock = threading.Lock()
_plant_health_model = None
_manager_thread = None
_manager_lock = threading.Lock()
_total_readings = 0

_post_queue = queue.Queue(maxsize=200)


# ------------------------------------------------------------------
# Port discovery
# ------------------------------------------------------------------
def list_available_ports():
    """Returns list of (device, description, hwid) tuples."""
    try:
        from serial.tools import list_ports
    except Exception as e:
        print(f"[hardware] pyserial not installed ({e}). Run: pip install pyserial")
        return []
    ports = []
    for p in sorted(list_ports.comports(), key=lambda x: x.device):
        ports.append((p.device, p.description or "", p.hwid or ""))
    return ports


def _looks_like_board(description, hwid):
    text = f"{description} {hwid}".lower()
    keywords = ("arduino", "ch340", "ch9102", "cp210", "ftdi", "usb serial",
                "wchusbserial", "silicon labs", "esp32", "usb-serial", "usb to uart")
    return any(k in text for k in keywords)


def auto_pick_port(ports):
    """Find the most likely Arduino/ESP32 port."""
    if SERIAL_PORT_ENV:
        for p in ports:
            if p[0].upper() == SERIAL_PORT_ENV.upper():
                return p[0]
        return SERIAL_PORT_ENV

    for device, desc, hwid in ports:
        if _looks_like_board(desc, hwid):
            return device
    return ports[0][0] if ports else None


def get_connection_status():
    with _health_lock:
        return {
            "connected": _health_state["connected"],
            "port": _health_state["port"],
            "baud": _health_state["baud"],
            "readings_collected": _total_readings,
            "last_reading": _health_state.get("updated_at"),
            "last_error": _health_state.get("last_error"),
        }


# ------------------------------------------------------------------
# Plant Health Model
# ------------------------------------------------------------------
def _load_plant_health_model():
    global _plant_health_model
    if _plant_health_model is not None:
        return
    try:
        import joblib
        if os.path.exists(PLANT_HEALTH_MODEL_PATH):
            _plant_health_model = joblib.load(PLANT_HEALTH_MODEL_PATH)
            print(f"[hardware] plant health model loaded ({PLANT_HEALTH_MODEL_PATH})")
    except Exception as e:
        print(f"[hardware] could not load plant health model: {e}")
        _plant_health_model = None


def get_plant_health_state():
    with _health_lock:
        return dict(_health_state)


def _score_plant_health(avg):
    if _plant_health_model is None:
        return {"status": "unavailable", "message": "Plant health model not loaded."}

    ph_val = avg.get("ph", 7.0)
    temp_val = avg.get("temperature")
    hum_val = avg.get("humidity")
    moist_val = avg.get("moisture")
    water_needed = 1 if (avg.get("water_needed", 0) >= 0.5 or (moist_val is not None and moist_val < 30.0)) else 0

    model_temp = temp_val if temp_val is not None else 25.0
    model_hum = hum_val if hum_val is not None else 60.0
    row = [ph_val, model_temp, model_hum, water_needed]
    try:
        try:
            import pandas as pd
            X = pd.DataFrame([row], columns=MODEL_FEATURES)
        except Exception:
            X = np.array([row])
        pred = _plant_health_model.predict(X)[0]
        proba = None
        if hasattr(_plant_health_model, "predict_proba"):
            proba = float(max(_plant_health_model.predict_proba(X)[0]))
    except Exception as e:
        return {"status": "error", "message": f"Prediction failed: {e}"}

    issues = []
    if moist_val is not None and moist_val < 20.0:
        issues.append("very low soil moisture")
    elif moist_val is not None and moist_val > 85.0:
        issues.append("waterlogging")
    if ph_val is not None and (ph_val < 5.0 or ph_val > 8.5):
        issues.append(f"extreme pH ({round(ph_val, 2)})")
    if temp_val is not None and temp_val > 38.0:
        issues.append("heat stress")
    if temp_val is None or hum_val is None:
        issues.append("Temp/Humidity sensor ERR")

    healthy = (int(pred) == 1) and len(issues) == 0
    if healthy:
        msg = "Plant healthy"
    elif issues:
        msg = "Attention needed: " + ", ".join(issues)
    else:
        msg = "Plant not healthy -- check the alert feed"

    return {
        "status": "healthy" if healthy else "attention",
        "message": msg,
        "confidence": proba,
        "averaged_over": len(_last_raw_readings),
        "inputs": {
            "ph": round(ph_val, 2) if ph_val is not None else None,
            "temperature": round(temp_val, 1) if temp_val is not None else None,
            "humidity": round(hum_val, 1) if hum_val is not None else None,
            "moisture": round(moist_val, 1) if moist_val is not None else None,
            "water_needed": water_needed,
        },
    }


# ------------------------------------------------------------------
# Data Parsing
# ------------------------------------------------------------------
def _soil_raw_to_pct(raw):
    if raw is None:
        return None
    span = SOIL_RAW_WET - SOIL_RAW_DRY
    if span == 0:
        return None
    pct = (raw - SOIL_RAW_DRY) / span * 100.0
    return round(max(0.0, min(100.0, pct)), 1)


# Legacy Block & Inline regex patterns
_LINE_PATTERNS = {
    "ph": re.compile(r"^(?:soil\s*)?p\s*h\s*[:=]\s*([-\d.]+)", re.I),
    "temperature": re.compile(r"^(?:temp|temperature|air)\s*[:=]\s*([-\d.]+)", re.I),
    "humidity": re.compile(r"^(?:humidity|hum|rh)\s*[:=]\s*([-\d.]+)", re.I),
    "soil_raw": re.compile(r"^soil\s*(?:raw|adc|value)\s*[:=]\s*([-\d.]+)", re.I),
    "moisture_pct": re.compile(r"^(?:moisture|soil\s*moisture)\s*[:=]\s*([-\d.]+)\s*%?", re.I),
    "soil_state": re.compile(r"^soil(?:\s*status)?\s*[:=]\s*([A-Za-z ]+)$", re.I),
}

_INLINE_PATTERNS = {
    "ph": re.compile(r"\b(?:soil\s*)?p\s*h\s*[:=]\s*([-\d.]+)", re.I),
    "temperature": re.compile(r"\b(?:air|temp|temperature)\s*[:=]\s*([-\d.]+)", re.I),
    "humidity": re.compile(r"\b(?:rh|humidity|hum)\s*[:=]\s*([-\d.]+)", re.I),
    "moisture_pct": re.compile(r"\b(?:soil\s*)?moisture\s*[:=]\s*([-\d.]+)", re.I),
    "soil_raw": re.compile(r"\bsoil\s*(?:raw|adc)\s*[:=]\s*([-\d.]+)", re.I),
}


def parse_json_line(line):
    """Attempt to parse a single JSON line sent by Arduino."""
    line = line.strip()
    if not (line.startswith("{") and line.endswith("}")):
        return None
    try:
        data = json.loads(line)
        if not isinstance(data, dict):
            return None
        reading = {}
        # pH
        if "ph" in data and data["ph"] is not None:
            reading["ph"] = round(float(data["ph"]), 2)
        # Temperature
        for k in ("temperature", "temp", "air_temp_c", "air"):
            if k in data:
                reading["temperature"] = round(float(data[k]), 1) if data[k] is not None else None
                break
        # Humidity
        for k in ("humidity", "hum", "humidity_pct", "rh"):
            if k in data:
                reading["humidity"] = round(float(data[k]), 1) if data[k] is not None else None
                break
        # Soil Moisture
        for k in ("moisture_pct", "moisture", "soil_moisture"):
            if k in data:
                reading["moisture_pct"] = round(float(data[k]), 1) if data[k] is not None else None
                break
        # Soil Raw ADC
        for k in ("soil_raw", "raw_soil", "soil_adc"):
            if k in data and data[k] is not None:
                reading["soil_raw"] = int(data[k])
                break

        # Calculate moisture from raw if not provided
        if reading.get("moisture_pct") is None and reading.get("soil_raw") is not None:
            reading["moisture_pct"] = _soil_raw_to_pct(reading["soil_raw"])

        # Water needed flag
        if reading.get("moisture_pct") is not None:
            reading["water_needed"] = 1 if reading["moisture_pct"] < 35.0 else 0
        elif reading.get("soil_raw") is not None:
            reading["water_needed"] = 1 if reading["soil_raw"] > 600 else 0

        # Require at least one sensor reading
        if any(v is not None for v in [reading.get("ph"), reading.get("temperature"),
                                      reading.get("humidity"), reading.get("moisture_pct")]):
            return reading
    except Exception:
        pass
    return None


def parse_legacy_line(line):
    """Parse single-line or inline key=value readings."""
    reading = {}
    for key, pattern in _INLINE_PATTERNS.items():
        m = pattern.search(line)
        if m:
            try:
                reading[key] = float(m.group(1))
            except ValueError:
                pass
    if len(reading) >= 2:
        if "moisture_pct" not in reading and "soil_raw" in reading:
            reading["moisture_pct"] = _soil_raw_to_pct(reading["soil_raw"])
        if "water_needed" not in reading and reading.get("moisture_pct") is not None:
            reading["water_needed"] = 1 if reading["moisture_pct"] < 35 else 0
        return reading
    return None


def parse_block_lines(lines):
    reading = {}
    for line in lines:
        for key, pattern in _LINE_PATTERNS.items():
            m = pattern.match(line.strip())
            if m:
                if key == "soil_state":
                    val = m.group(1).upper()
                    reading["water_needed"] = 1 if ("WATER" in val or "DRY" in val) and "WET" not in val else 0
                else:
                    try:
                        reading[key] = float(m.group(1))
                    except ValueError:
                        pass
                break
    if reading.get("moisture_pct") is None and reading.get("soil_raw") is not None:
        reading["moisture_pct"] = _soil_raw_to_pct(reading["soil_raw"])
    if "water_needed" not in reading and reading.get("moisture_pct") is not None:
        reading["water_needed"] = 1 if reading["moisture_pct"] < 35 else 0
    return reading if len(reading) >= 2 else None


# ------------------------------------------------------------------
# Ingestion & Dispatch
# ------------------------------------------------------------------
def _post_worker():
    """Forward telemetry to external URL if remote."""
    while True:
        payload = _post_queue.get()
        try:
            import requests
            requests.post(
                TELEMETRY_URL, json=payload,
                headers={"X-Device-Token": DEVICE_TOKEN}, timeout=5,
            )
        except Exception:
            pass
        finally:
            _post_queue.task_done()


def handle_incoming_reading(reading):
    """Immediately processes a verified hardware reading:
    1. Updates local DB + advisory rules (zero latency)
    2. Updates in-memory plant health window
    3. Queues for remote forward if configured
    """
    global _total_readings
    _total_readings += 1
    now_iso = datetime.utcnow().isoformat()

    # Direct in-process database ingestion
    try:
        from blueprints.telemetry_module import record_reading
        payload = {
            "device_id": DEVICE_ID,
            "ts": now_iso,
            "moisture_pct": reading.get("moisture_pct"),
            "air_temp_c": reading.get("temperature"),
            "humidity_pct": reading.get("humidity"),
            "soil_temp_c": reading.get("soil_temp"),
            "ph": reading.get("ph"),
        }
        record_reading(payload)
    except Exception as e:
        print(f"[hardware] in-process record_reading error: {e}")

    # Forward to remote URL if configured to an external endpoint
    if "127.0.0.1" not in TELEMETRY_URL and "localhost" not in TELEMETRY_URL:
        try:
            _post_queue.put_nowait({
                "device_id": DEVICE_ID,
                "ts": now_iso,
                "moisture_pct": reading.get("moisture_pct"),
                "air_temp_c": reading.get("temperature"),
                "humidity_pct": reading.get("humidity"),
                "soil_temp_c": reading.get("soil_temp"),
                "ph": reading.get("ph"),
            })
        except queue.Full:
            pass

    # Rolling window for plant health scoring
    _last_raw_readings.append(reading)
    n = len(_last_raw_readings)

    # Status log
    m_str = f"{reading.get('moisture_pct')}%" if reading.get('moisture_pct') is not None else "--"
    t_str = f"{reading.get('temperature')}°C" if reading.get('temperature') is not None else "ERR"
    h_str = f"{reading.get('humidity')}%" if reading.get('humidity') is not None else "ERR"
    p_str = f"{reading.get('ph')}" if reading.get('ph') is not None else "--"

    print(f"[hardware] #{_total_readings:04d} [{n}/{WINDOW_SIZE}] -> "
          f"Moisture: {m_str:<7} Temp: {t_str:<7} Hum: {h_str:<7} pH: {p_str}", flush=True)

    with _health_lock:
        _health_state["readings_collected"] = n
        _health_state["updated_at"] = now_iso
        _health_state["connected"] = True
        _health_state["last_error"] = None

    if n >= WINDOW_SIZE:
        t_vals = [r["temperature"] for r in _last_raw_readings if r.get("temperature") is not None]
        h_vals = [r["humidity"] for r in _last_raw_readings if r.get("humidity") is not None]
        m_vals = [r["moisture_pct"] for r in _last_raw_readings if r.get("moisture_pct") is not None]
        p_vals = [r["ph"] for r in _last_raw_readings if r.get("ph") is not None]
        avg = {
            "ph": float(np.mean(p_vals)) if p_vals else 7.0,
            "temperature": float(np.mean(t_vals)) if t_vals else None,
            "humidity": float(np.mean(h_vals)) if h_vals else None,
            "moisture": float(np.mean(m_vals)) if m_vals else None,
            "water_needed": float(np.mean([r.get("water_needed", 0) for r in _last_raw_readings])),
        }
        res = _score_plant_health(avg)
        print(f"[hardware] Rolling {WINDOW_SIZE}-reading Plant Health -> {res.get('status','?').upper()}: {res.get('message','')}", flush=True)
        with _health_lock:
            _health_state.update(res)


# ------------------------------------------------------------------
# Continuous Serial Connection Manager Loop
# ------------------------------------------------------------------
def _serial_manager_loop():
    """Single persistent background thread that:
    1. Scans and finds the Arduino COM port
    2. Connects and continuously reads JSON lines
    3. Handles disconnections and automatically reconnects
    """
    try:
        import serial
    except Exception as e:
        print(f"[hardware] pyserial missing: {e}. Install via: pip install pyserial", flush=True)
        return

    _load_plant_health_model()
    last_scan_log = 0

    while True:
        ports = list_available_ports()
        target_port = auto_pick_port(ports)

        if not target_port:
            now = time.time()
            if now - last_scan_log > 10:
                print("[hardware] Scanning for Arduino sensor node... (none detected yet)", flush=True)
                last_scan_log = now
            with _health_lock:
                _health_state["connected"] = False
                _health_state["port"] = None
                _health_state["last_error"] = "No Arduino sensor node detected on USB ports. Plug in the board or check USB cable."
            time.sleep(2)
            continue

        ser = None
        try:
            print(f"[hardware] Detected device at {target_port}. Connecting at {SERIAL_BAUD} baud...", flush=True)
            ser = serial.Serial(target_port, SERIAL_BAUD, timeout=1)
            time.sleep(2)  # Allow Arduino bootloader to initialize
            ser.reset_input_buffer()
            print(f"[hardware] Connected to {target_port} @ {SERIAL_BAUD} baud. Telemetry streaming active.", flush=True)

            with _health_lock:
                _health_state["connected"] = True
                _health_state["port"] = target_port
                _health_state["baud"] = SERIAL_BAUD
                _health_state["last_error"] = None

            block_lines = []
            last_activity = time.time()

            while True:
                raw_line = ser.readline()
                now = time.time()

                if raw_line:
                    last_activity = now
                    try:
                        line = raw_line.decode("utf-8", errors="ignore").strip()
                    except Exception:
                        continue

                    if not line:
                        continue

                    # 1. Primary format: JSON
                    reading = parse_json_line(line)
                    if reading:
                        handle_incoming_reading(reading)
                        block_lines = []
                        continue

                    # 2. Legacy inline format: "temp=30.8 hum=64.4 ..."
                    reading = parse_legacy_line(line)
                    if reading:
                        handle_incoming_reading(reading)
                        block_lines = []
                        continue

                    # 3. Block format separator (e.g. "====", "----", "LIVE SENSOR DATA")
                    if "===" in line or "---" in line or (set(line) <= set("-=_*# ") and len(line) >= 4):
                        if block_lines:
                            b_reading = parse_block_lines(block_lines)
                            if b_reading:
                                handle_incoming_reading(b_reading)
                            block_lines = []
                        continue

                    block_lines.append(line)
                    if len(block_lines) > 30:
                        block_lines = block_lines[-15:]

                else:
                    # Flush block on idle
                    if block_lines and (now - last_activity > 3.0):
                        b_reading = parse_block_lines(block_lines)
                        if b_reading:
                            handle_incoming_reading(b_reading)
                        block_lines = []

                # Yield CPU briefly
                time.sleep(0.01)

        except Exception as ex:
            print(f"[hardware] Serial communication error on {target_port}: {ex}", flush=True)
            msg = str(ex)
            if "PermissionError" in msg or "Access is denied" in msg:
                friendly = f"{target_port} is busy (Access denied). Close Arduino IDE Serial Monitor or any other app using {target_port}."
            elif "FileNotFoundError" in msg or "cannot find the file" in msg:
                friendly = f"{target_port} disconnected. Check USB cable and Arduino power."
            else:
                friendly = f"Serial error on {target_port}: {msg}"
            with _health_lock:
                _health_state["connected"] = False
                _health_state["last_error"] = friendly
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass
            time.sleep(2)  # Wait before retrying


def start_hardware_reader(port=None):
    """Starts the single persistent serial manager daemon thread."""
    global _manager_thread
    with _manager_lock:
        if _manager_thread is not None and _manager_thread.is_alive():
            return "running"

        if port:
            os.environ["KRISHISENSE_SERIAL_PORT"] = port

        # Start post worker thread
        threading.Thread(target=_post_worker, daemon=True).start()

        # Start manager thread
        _manager_thread = threading.Thread(target=_serial_manager_loop, daemon=True)
        _manager_thread.start()
        print("[hardware] Serial auto-detect & auto-reconnect manager started.")
        return "started"


if __name__ == "__main__":
    start_hardware_reader()
    print("[hardware] Standalone test running. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[hardware] Stopped.")
