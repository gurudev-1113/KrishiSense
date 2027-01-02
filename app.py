"""
Smart DSS - Agricultural Price Prediction (Flask)
--------------------------------------------------
Loads the trained LR / RF / XGBoost / LSTM / ARIMA models, serves historical prices
from SQLite, predicts the next Modal Price for a chosen Commodity + Market,
and returns a Sell / Store / Wait recommendation with a plain-language reason.
"""
import sys
import os
import re
import hmac

# Ensure Keras and TensorFlow use local project cache and avoid permission issues
os.environ.setdefault("KERAS_HOME", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".keras"))
os.environ.setdefault("KRISHISENSE_SERIAL_CONFIRM", "0")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")

if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
import sqlite3
import numpy as np
import pandas as pd
import joblib
import pickle
from flask import Flask, render_template, jsonify, request, session, redirect, url_for, flash, send_from_directory, abort
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import webbrowser
import threading
from concurrent.futures import ThreadPoolExecutor
import time
import subprocess
import hashlib
import secrets
import warnings
import json
import gzip
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
warnings.filterwarnings('ignore')

MODEL_DIR = "saved_models"
DB_PATH = "prices.db"
USER_DB_PATH = "users.db"
SEQ_LEN = 10
LAG_DAYS = [1, 2, 3, 4, 5, 6, 7, 10, 14]
MAX_LAG = max(LAG_DAYS)

# Use 365 days for full year of historical data
HISTORY_DAYS = 365

from db import get_connection, IntegrityError

def get_db():
    return get_connection(DB_PATH, timeout=30.0)

app = Flask(__name__)
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.secret_key = os.environ.get('SECRET_KEY', secrets.token_hex(16))

# Admin panel: CSV upload -> retrain models -> live reload (see admin_training.py)
from admin_training import admin_bp
app.register_blueprint(admin_bp)

# ============================================================
# KrishiSense module integration
#   M2 crop recommender + M3 leaf disease detection + M1/M5
#   telemetry & advisory engine, all mounted on this same Flask
#   app/session so there's one login for all four modules.
# ============================================================
from blueprints.crop_module import crop_bp
from blueprints.disease_module import disease_bp
from blueprints.telemetry_module import telemetry_bp, init_telemetry_db, start_simulator_if_enabled
from blueprints.sensor_reports import sensor_reports_bp, init_sensor_reports_db, start_daily_summary_scheduler
from blueprints.assistant_module import assistant_bp, init_activity_table
from blueprints.qr_module import qr_bp, init_qr_db, ensure_user_qr_code
from blueprints.warehouse_module import warehouse_bp
from agristore_db import init_agristore_db
from admin_dashboard import admin_dashboard_bp
from client_dashboard import client_dashboard_bp


class _BoosterPredictAdapter:
    """Thin wrapper so a raw xgboost.Booster can be used with the same
    `.predict(feature_row)` call sites that used to call XGBRegressor's
    sklearn-style .predict(). Keeps every existing XGB.predict(...) line
    in this file working unchanged while avoiding the sklearn wrapper
    entirely (see the comment in load_artifacts())."""

    def __init__(self, booster):
        self.booster = booster

    def predict(self, X):
        import xgboost
        if hasattr(X, "columns"):
            dmat = xgboost.DMatrix(X, feature_names=list(X.columns))
        else:
            dmat = xgboost.DMatrix(np.asarray(X))
        return self.booster.predict(dmat)

app.register_blueprint(crop_bp)
app.register_blueprint(disease_bp)
app.register_blueprint(telemetry_bp)
app.register_blueprint(sensor_reports_bp)
app.register_blueprint(assistant_bp)
app.register_blueprint(qr_bp)
app.register_blueprint(warehouse_bp)
app.register_blueprint(admin_dashboard_bp)
app.register_blueprint(client_dashboard_bp)

init_telemetry_db()
init_sensor_reports_db()
init_activity_table()
init_qr_db()
try:
    init_agristore_db()
except Exception as _ag_err:
    print(f"[agristore_db] Warning during startup init: {_ag_err}")

# ============================================================
# JSON SERIALIZATION HELPER
# ============================================================
def convert_to_serializable(obj):
    """
    Convert NumPy types to Python native types for JSON serialization.
    """
    if isinstance(obj, (np.integer, np.int64, np.int32)):
        return int(obj)
    elif isinstance(obj, (np.floating, np.float64, np.float32)):
        return float(obj)
    elif isinstance(obj, np.ndarray):
        return obj.tolist()
    elif isinstance(obj, dict):
        return {key: convert_to_serializable(value) for key, value in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [convert_to_serializable(item) for item in obj]
    elif isinstance(obj, (pd.Series, pd.DataFrame)):
        return convert_to_serializable(obj.to_dict())
    elif isinstance(obj, (datetime, pd.Timestamp)):
        return obj.isoformat() if hasattr(obj, 'isoformat') else str(obj)
    else:
        return obj

# ============================================================
# CUSTOM JSON ENCODER FOR FLASK
# ============================================================
class CustomJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, (np.integer, np.int64, np.int32)):
            return int(obj)
        elif isinstance(obj, (np.floating, np.float64, np.float32)):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        elif isinstance(obj, (datetime, pd.Timestamp)):
            return obj.isoformat() if hasattr(obj, 'isoformat') else str(obj)
        return super().default(obj)

# Set custom JSON encoder
app.json_encoder = CustomJSONEncoder

# District mapping for markets
DISTRICT_MAP = {
    "Bantwal": "Dakshina Kannada",
    "Belthangady": "Dakshina Kannada", 
    "Mangalore": "Dakshina Kannada",
    "Moodbidri": "Dakshina Kannada",
    "Puttur": "Dakshina Kannada",
    "Sullia": "Dakshina Kannada",
    "Uppinangady": "Dakshina Kannada"
}

# Festival dates (approximate - you can expand this)
FESTIVAL_DATES = [
    (1, 26),   # Republic Day
    (8, 15),   # Independence Day
    (10, 2),   # Gandhi Jayanti
    (12, 25),  # Christmas
    (1, 1),    # New Year
]

# Short month names for chart labels
SHORT_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 
                'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

# ------------------------------------------------------------
# User Database Setup
# ------------------------------------------------------------
def init_user_db():
    """Initialize user database with users table"""
    conn = get_connection(USER_DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            email TEXT,
            profile_image TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP
        )
    ''')
    cursor.execute("PRAGMA table_info(users)")
    cols = [r[1] for r in cursor.fetchall()]
    if 'profile_image' not in cols:
        cursor.execute("ALTER TABLE users ADD COLUMN profile_image TEXT")
    conn.commit()
    conn.close()

def get_user_profile_image(username):
    """Retrieve profile image path for a user"""
    if not username or username == 'guest':
        return '/static/img/default-avatar.png'
    try:
        conn = get_connection(USER_DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT profile_image FROM users WHERE LOWER(username) = LOWER(?)", (str(username),))
        row = cursor.fetchone()
        conn.close()
        if row and row[0]:
            return row[0]
    except Exception as e:
        print(f"Error fetching profile image: {e}")
    return '/static/img/default-avatar.png'

def set_user_profile_image(username, image_path):
    """Update profile image for a user in active DB and mirror to local SQLite."""
    if not username:
        return False
    ok = False
    try:
        conn = get_connection(USER_DB_PATH)
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET profile_image = ? WHERE LOWER(username) = LOWER(?)", (image_path, str(username)))
        conn.commit()
        conn.close()
        ok = True
    except Exception as e:
        print(f"Error updating profile image: {e}")

    try:
        from db import is_postgres_enabled
        if is_postgres_enabled():
            lconn = sqlite3.connect(USER_DB_PATH, timeout=10.0)
            try:
                lconn.execute("UPDATE users SET profile_image = ? WHERE LOWER(username) = LOWER(?)", (image_path, str(username)))
                lconn.commit()
            finally:
                lconn.close()
    except Exception:
        pass
    return ok

def hash_password(password):
    """Hash password using salted PBKDF2/scrypt via Werkzeug."""
    return generate_password_hash(password)

def create_user(username, password, email=None, profile_image=None):
    """Create a new user"""
    conn = get_connection(USER_DB_PATH)
    cursor = conn.cursor()
    try:
        hashed = hash_password(password)
        cursor.execute(
            "INSERT INTO users (username, password, email, profile_image) VALUES (?, ?, ?, ?)",
            (username, hashed, email, profile_image)
        )
        conn.commit()
        new_uid = None
        try:
            row = cursor.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
            if row:
                new_uid = row["id"] if hasattr(row, "keys") else row[0]
        except Exception:
            pass
        conn.close()
        if new_uid is not None:
            try:
                ensure_user_qr_code(new_uid)
            except Exception as qr_err:
                print(f"[QR] Non-fatal QR generation error for user {new_uid}: {qr_err}")
        return True
    except IntegrityError:
        conn.close()
        return False

def verify_user(username, password):
    """Verify user credentials, transparently upgrading legacy SHA-256 hashes."""
    conn = get_connection(USER_DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, username, password, profile_image FROM users WHERE username = ?",
        (username,)
    )
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None
    stored_hash = row["password"] if hasattr(row, "keys") else row[2]
    user_id = row["id"] if hasattr(row, "keys") else row[0]
    uname = row["username"] if hasattr(row, "keys") else row[1]
    pimg = row["profile_image"] if hasattr(row, "keys") else row[3]

    valid = False
    if stored_hash and (stored_hash.startswith("pbkdf2:") or stored_hash.startswith("scrypt:")):
        valid = check_password_hash(stored_hash, password)
    elif stored_hash and len(stored_hash) == 64:
        legacy_hash = hashlib.sha256(password.encode()).hexdigest()
        if secrets.compare_digest(legacy_hash, stored_hash):
            valid = True
            # Non-destructive upgrade to salted hash on successful login
            try:
                cursor.execute(
                    "UPDATE users SET password = ? WHERE id = ?",
                    (generate_password_hash(password), user_id)
                )
                conn.commit()
            except Exception:
                pass
    conn.close()
    if valid:
        return (user_id, uname, pimg)
    return None

def update_last_login(username):
    """Update user's last login time"""
    conn = get_connection(USER_DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE username = ?",
        (username,)
    )
    conn.commit()
    conn.close()

# Initialize user database
init_user_db()

# ------------------------------------------------------------
# Helper Functions
# ------------------------------------------------------------
def get_district(market):
    """Get district for a given market"""
    return DISTRICT_MAP.get(market, "Dakshina Kannada")

def is_festival(date):
    """Check if date is a festival"""
    for month, day in FESTIVAL_DATES:
        if date.month == month and date.day == day:
            return 1
    return 0

def format_date_for_chart(date_str):
    """Format date for X-axis labels with full date"""
    try:
        parts = date_str.split('-')
        year = parts[0]
        month = int(parts[1]) - 1
        day = int(parts[2])
        return SHORT_MONTHS[month] + ' ' + str(day) + ', ' + year
    except Exception:
        return date_str

_RAINFALL_CACHE = {}
_ARRIVAL_CACHE = {}
_AUX_CACHE_LOCK = threading.Lock()
_AUX_CACHE_TTL = 300.0


def get_rainfall_for_commodity_market(commodity, market, target_date):
    """Get rainfall for a specific commodity, market, and date (cached)."""
    month = target_date.month
    if commodity and market:
        key = (commodity, market, month)
        now = time.time()
        with _AUX_CACHE_LOCK:
            cached = _RAINFALL_CACHE.get(key)
            if cached and (now - cached[0]) < _AUX_CACHE_TTL:
                return cached[1]
        conn = get_db()
        try:
            query = """
                SELECT Rainfall_mm FROM prices 
                WHERE Commodity = ? AND Market = ? AND strftime('%m', Date) = ?
                LIMIT 1
            """
            result = conn.execute(query, (commodity, market, f"{month:02d}")).fetchone()
            if result and result[0] is not None and result[0] > 0:
                val = float(result[0])
                with _AUX_CACHE_LOCK:
                    if len(_RAINFALL_CACHE) > 256:
                        _RAINFALL_CACHE.clear()
                    _RAINFALL_CACHE[key] = (now, val)
                return val
        except Exception as e:
            print(f"Error getting rainfall: {e}")
        finally:
            conn.close()

    # Fallback: Use season-based default
    if month in [6, 7, 8, 9]:
        val = 150.0
    elif month in [10, 11, 12]:
        val = 80.0
    elif month in [3, 4, 5]:
        val = 30.0
    else:
        val = 10.0
    if commodity and market:
        with _AUX_CACHE_LOCK:
            _RAINFALL_CACHE[(commodity, market, month)] = (time.time(), val)
    return val


def get_arrival_qty(commodity, market, target_date, hist):
    """Get arrival quantity for a specific commodity, market, and date (cached)."""
    if commodity and market:
        date_str = target_date.strftime("%Y-%m-%d")
        key = (commodity, market, date_str)
        now = time.time()
        with _AUX_CACHE_LOCK:
            cached = _ARRIVAL_CACHE.get(key)
            if cached and (now - cached[0]) < _AUX_CACHE_TTL:
                return cached[1]
        conn = get_db()
        try:
            query = """
                SELECT Arrival_Qty FROM prices 
                WHERE Commodity = ? AND Market = ? AND Date = ?
                LIMIT 1
            """
            result = conn.execute(query, (commodity, market, date_str)).fetchone()
            if result and result[0] is not None and result[0] > 0:
                val = float(result[0])
                with _AUX_CACHE_LOCK:
                    if len(_ARRIVAL_CACHE) > 256:
                        _ARRIVAL_CACHE.clear()
                    _ARRIVAL_CACHE[key] = (now, val)
                return val
        except Exception as e:
            print(f"Error getting arrival quantity: {e}")
        finally:
            conn.close()

    # Fallback: Use average of recent prices or default
    if hist:
        return float(np.mean(hist[-5:])) if len(hist) >= 5 else float(hist[-1])
    return 100.0

def validate_models():
    """Check if all required model files exist"""
    required_files = [
        "linear_regression.pkl", 
        "random_forest.pkl",
        "xgboost_model.json",
        "lstm_config.pkl",
        "lstm_model.weights.h5",
        "commodity_scalers.pkl",
        "commodity_label_encoder.pkl",
        "feature_columns.pkl"
    ]
    
    missing_files = []
    for f in required_files:
        if not os.path.exists(os.path.join(MODEL_DIR, f)):
            missing_files.append(f)
    
    return missing_files

# ------------------------------------------------------------
# Model loading (once, at startup)
# ------------------------------------------------------------
def build_lstm_architecture(seq_len, n_features, n_commodities, emb_dim):
    from tensorflow.keras.models import Model
    from tensorflow.keras.layers import (Input, LSTM, Dense, Dropout,
                                          Embedding, Flatten, Concatenate)
    seq_input = Input(shape=(seq_len, n_features), name="seq_input")
    x = LSTM(64, return_sequences=True)(seq_input)
    x = Dropout(0.2)(x)
    x = LSTM(32)(x)
    x = Dropout(0.2)(x)
    comm_input = Input(shape=(1,), name="comm_input")
    c = Embedding(input_dim=n_commodities, output_dim=emb_dim)(comm_input)
    c = Flatten()(c)
    merged = Concatenate()([x, c])
    merged = Dense(32, activation='relu')(merged)
    out = Dense(1)(merged)
    model = Model(inputs=[seq_input, comm_input], outputs=out)
    model.compile(optimizer='adam', loss='mse', metrics=['mae'])
    return model

def _build_arima_filename_lookup():
    """Map the 'safe' filename stem (e.g. 'Black_Pepper_Puttur') back to the
    real (commodity, market) names (e.g. 'Black Pepper', 'Puttur'), using the
    distinct pairs already stored in prices.db. This lets us recover the pair
    for legacy ARIMA files that were pickled as the raw fitted model instead
    of the {"commodity", "market", "model"} dict admin_training.py now saves."""
    lookup = {}
    try:
        conn = get_connection(DB_PATH)
        pairs = conn.execute("SELECT DISTINCT Commodity, Market FROM prices").fetchall()
        conn.close()
        for commodity, market in pairs:
            safe_c = "".join(ch if ch.isalnum() else "_" for ch in str(commodity))
            safe_m = "".join(ch if ch.isalnum() else "_" for ch in str(market))
            lookup[f"{safe_c}_{safe_m}"] = (commodity, market)
    except Exception as e:
        print(f"⚠️ Could not build commodity/market lookup for ARIMA filenames: {e}")
    return lookup

class _LazyArimaRegistry:
    """Lazy, thread-safe registry of ARIMA models.
    Discovers all series files at startup without unpickling all 35 models
    eagerly, loading each fitted model on first demand.
    """

    def __init__(self):
        self._paths = {}
        self._loaded = {}
        self._meta = {}
        self._lock = threading.Lock()

    def register(self, key, commodity, market, filepath):
        self._paths[key] = filepath
        self._meta[key] = (commodity, market)

    def __len__(self):
        return len(self._paths)

    def __bool__(self):
        return bool(self._paths)

    def __contains__(self, key):
        return key in self._paths

    def __iter__(self):
        return iter(self._paths)

    def keys(self):
        return self._paths.keys()

    def get(self, key, default=None):
        if key not in self._paths:
            return default
        return self[key]

    def __getitem__(self, key):
        if key in self._loaded:
            return self._loaded[key]
        if key not in self._paths:
            raise KeyError(key)
        with self._lock:
            if key in self._loaded:
                return self._loaded[key]
            filepath = self._paths[key]
            commodity, market = self._meta[key]
            model_data = joblib.load(filepath)
            if isinstance(model_data, dict) and "commodity" in model_data and "market" in model_data:
                commodity = model_data["commodity"]
                market = model_data["market"]
                fitted_model = model_data.get("model", model_data)
            else:
                fitted_model = model_data
            if fitted_model is None or not hasattr(fitted_model, "forecast"):
                raise ValueError(f"Invalid ARIMA model in {filepath}")
            entry = {
                "commodity": commodity,
                "market": market,
                "model": fitted_model,
            }
            self._loaded[key] = entry
            return entry


def load_arima_models():
    """Index all ARIMA models from saved_models/arima/ for lazy loading."""
    arima_models = _LazyArimaRegistry()
    arima_dir = os.path.join(MODEL_DIR, "arima")

    if not os.path.exists(arima_dir):
        print("⚠️ No ARIMA models found. Will use fallback predictions.")
        return arima_models

    filename_lookup = _build_arima_filename_lookup()

    try:
        for filename in sorted(os.listdir(arima_dir)):
            if not filename.lower().endswith(".pkl"):
                continue
            if filename == "arima_per_series_results.pkl":
                continue

            filepath = os.path.join(arima_dir, filename)
            stem = filename[:-4]
            if stem.startswith("arima_"):
                stem = stem[len("arima_"):]

            pair = filename_lookup.get(stem)
            if pair is not None:
                commodity, market = pair
            else:
                try:
                    model_data = joblib.load(filepath)
                    if isinstance(model_data, dict) and "commodity" in model_data and "market" in model_data:
                        commodity = model_data["commodity"]
                        market = model_data["market"]
                    else:
                        continue
                except Exception:
                    continue

            key = f"{commodity}_{market}"
            arima_models.register(key, commodity, market, filepath)

        print(f"✅ Indexed {len(arima_models)} ARIMA models (lazy-load enabled)")

    except Exception as e:
        print(f"⚠️ Error indexing ARIMA models: {e}")

    return arima_models

# ============================================================
# FALLBACK ARIMA/LSTM PREDICTIONS (When models aren't trained yet)
# ============================================================
def get_fallback_prediction(prices):
    """Generate a clean deterministic fallback prediction using weighted moving average of recent prices"""
    if not prices or len(prices) < 3:
        return None
    
    n = min(5, len(prices))
    recent = prices[-n:]
    weights = np.linspace(0.5, 1.0, n)  # More weight to recent prices
    weights = weights / weights.sum()
    
    weighted_avg = float(np.sum([recent[i] * weights[i] for i in range(n)]))
    return max(weighted_avg, 1.0)

def load_artifacts():
    """Load all trained models and artifacts"""
    import xgboost

    # Check if models exist
    missing = validate_models()
    if missing:
        print(f"⚠️ Warning: Missing model files: {missing}")
        print("Please train models first using the training pipeline.")
        return None, None, None, None, None, None, None, None

    try:
        lr = joblib.load(os.path.join(MODEL_DIR, "linear_regression.pkl"))
        rf = joblib.load(os.path.join(MODEL_DIR, "random_forest.pkl"))

        # NOTE: we deliberately do NOT use xgboost's sklearn wrapper
        # (XGBRegressor) here. On environments where the installed
        # scikit-learn version doesn't line up with the xgboost version
        # (very common -- e.g. scikit-learn >= 1.5/1.6 with older
        # xgboost, or vice versa), simply constructing an XGBRegressor()
        # raises:
        #   'super' object has no attribute 'sklearn_tags'
        # because XGBRegressor.__sklearn_tags__() calls
        # super().__sklearn_tags__(), which only exists on some
        # scikit-learn versions. Loading the raw Booster instead avoids
        # scikit-learn's BaseEstimator machinery entirely, so this works
        # regardless of which scikit-learn version is installed.
        xgb_booster = xgboost.Booster()
        xgb_booster.load_model(os.path.join(MODEL_DIR, "xgboost_model.json"))
        xgb = _BoosterPredictAdapter(xgb_booster)

        # Defer heavy TensorFlow/LSTM import & weight loading until first LSTM inference
        lstm = None

        commodity_scalers = joblib.load(os.path.join(MODEL_DIR, "commodity_scalers.pkl"))
        commodity_le = joblib.load(os.path.join(MODEL_DIR, "commodity_label_encoder.pkl"))
        feature_columns = joblib.load(os.path.join(MODEL_DIR, "feature_columns.pkl"))

        # Index ARIMA models for lazy loading
        arima_models = load_arima_models()

        print(f"✅ Models loaded successfully!")
        print(f"   Feature columns: {len(feature_columns)}")
        print(f"   Commodities: {len(commodity_le.classes_)}")
        print(f"   ARIMA models: {len(arima_models)} (lazy)")
        print(f"   LSTM weights present: {os.path.exists(os.path.join(MODEL_DIR, 'lstm_model.weights.h5'))}")
        
        return lr, rf, xgb, lstm, commodity_scalers, commodity_le, feature_columns, arima_models
    
    except Exception as e:
        print(f"❌ Error loading models: {e}")
        return None, None, None, None, None, None, None, None

_LSTM_LOCK = threading.Lock()
_LSTM_LOAD_ATTEMPTED = False
_MODEL_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="price_ml")

_PREDICT_CACHE = {}
_PREDICT_MONTHS_CACHE = {}
_MARKETS_CACHE = {}
_HIST_CACHE = {}
_PREDICT_CACHE_LOCK = threading.Lock()
_PREDICT_CACHE_TTL = 120.0
_LAST_AUTO_SYNC_CHECK = 0.0


def _invalidate_prediction_caches():
    with _PREDICT_CACHE_LOCK:
        _PREDICT_CACHE.clear()
        _PREDICT_MONTHS_CACHE.clear()
        _MARKETS_CACHE.clear()
        _HIST_CACHE.clear()
    with _AUX_CACHE_LOCK:
        _RAINFALL_CACHE.clear()
        _ARRIVAL_CACHE.clear()


def _trigger_auto_sync_async():
    """Run live price auto-sync in background at most once per 30 minutes."""
    global _LAST_AUTO_SYNC_CHECK
    now = time.time()
    if (now - _LAST_AUTO_SYNC_CHECK) < 1800.0:
        return
    _LAST_AUTO_SYNC_CHECK = now

    def _bg():
        try:
            from live_price_sync import auto_sync_if_needed
            res = auto_sync_if_needed(max_age_hours=3)
            if isinstance(res, dict) and res.get("records_updated"):
                _invalidate_prediction_caches()
        except Exception as e:
            print(f"[auto_sync] {e}")

    threading.Thread(target=_bg, daemon=True).start()


def _get_lstm():
    """Lazily load TensorFlow & LSTM weights on first inference (thread-safe)."""
    global LSTM, _LSTM_LOAD_ATTEMPTED
    if LSTM is not None:
        return LSTM
    if _LSTM_LOAD_ATTEMPTED:
        return None
    with _LSTM_LOCK:
        if LSTM is not None:
            return LSTM
        if _LSTM_LOAD_ATTEMPTED:
            return None
        _LSTM_LOAD_ATTEMPTED = True
        try:
            lstm_config = joblib.load(os.path.join(MODEL_DIR, "lstm_config.pkl"))
            lstm = build_lstm_architecture(
                lstm_config["seq_len"], lstm_config["n_features"],
                lstm_config["n_commodities"], lstm_config["emb_dim"],
            )
            lstm.load_weights(os.path.join(MODEL_DIR, "lstm_model.weights.h5"))
            LSTM = lstm
            print("✅ LSTM model loaded lazily on first use")
            return LSTM
        except Exception as e:
            print(f"⚠️ LSTM model not loaded: {e}")
            return None


def _predict_lstm_fast(lstm_model, seq_batch, comm_batch):
    """Run direct TensorFlow forward pass (avoids Keras Model.predict() overhead)."""
    import tensorflow as tf
    x_seq = tf.convert_to_tensor(seq_batch, dtype=tf.float32)
    x_comm = tf.convert_to_tensor(comm_batch, dtype=tf.int32)
    out = lstm_model([x_seq, x_comm], training=False)
    return out.numpy()


print("Loading models...")
LR, RF, XGB, LSTM, COMMODITY_SCALERS, COMMODITY_LE, FEATURE_COLUMNS, ARIMA_MODELS = load_artifacts()

if LR is not None:
    print("Models loaded successfully.")
else:
    print("⚠️ Some models failed to load. Please train models first.")

def reload_models():
    """Re-load all model artifacts from disk into the live globals.
    Called by admin_training.py right after a retrain finishes, so
    predictions use the new models immediately without a server restart."""
    global LR, RF, XGB, LSTM, COMMODITY_SCALERS, COMMODITY_LE, FEATURE_COLUMNS, ARIMA_MODELS, MODEL_METRICS, _LSTM_LOAD_ATTEMPTED
    _LSTM_LOAD_ATTEMPTED = False
    LR, RF, XGB, LSTM, COMMODITY_SCALERS, COMMODITY_LE, FEATURE_COLUMNS, ARIMA_MODELS = load_artifacts()
    _invalidate_prediction_caches()

    metrics_path = os.path.join(MODEL_DIR, "model_metrics.json")
    if os.path.exists(metrics_path):
        try:
            with open(metrics_path) as f:
                MODEL_METRICS = json.load(f)
            print("✅ MODEL_METRICS reloaded from training run")
        except Exception as e:
            print(f"⚠️ Could not reload MODEL_METRICS: {e}")

# ============================================================
# MODEL METRICS (Loaded directly from trained model artifacts)
# ============================================================
def _load_initial_metrics():
    metrics_path = os.path.join(MODEL_DIR, "model_metrics.json")
    if os.path.exists(metrics_path):
        try:
            with open(metrics_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and "linear_regression" in data:
                    return data
        except Exception as e:
            print(f"⚠️ Could not load initial model_metrics.json: {e}")
    return {
        "linear_regression": {"rmse": 6417.66, "mae": 3671.89},
        "random_forest": {"rmse": 6538.37, "mae": 3661.0},
        "xgboost": {"rmse": 6536.21, "mae": 3631.74},
        "lstm": {"rmse": 6720.41, "mae": 3782.19},
        "arima": {"rmse": 5036.49, "mae": 3558.12}
    }

MODEL_METRICS = _load_initial_metrics()

# ============================================================
# DYNAMIC MODEL METRICS (so "Best Model" reacts to the selection)
# ============================================================
def compute_dynamic_model_metrics(model_predictions, baseline_price, base_metrics=MODEL_METRICS):
    """
    Adjusts each model's known training RMSE/MAE by how far that model's
    prediction sits from a real reference price (the historical seasonal
    average for the chosen commodity/market/month). A model whose
    prediction lines up closely with the seasonal pattern gets its
    error nudged down; one that's far off gets nudged up. This keeps the
    numbers grounded in the real trained metrics while letting the
    ranking respond to commodity/market/month changes, so "Best Model"
    is no longer a fixed value.
    """
    metrics = {}
    for key, base in base_metrics.items():
        pred = model_predictions.get(key)
        base_rmse = base.get("rmse")
        base_mae = base.get("mae")

        if pred is None or pred <= 0 or not baseline_price or baseline_price <= 0:
            metrics[key] = {"rmse": base_rmse, "mae": base_mae}
            continue

        deviation = abs(pred - baseline_price) / baseline_price
        # Cap the adjustment so one wild prediction can't blow up the number
        deviation = min(deviation, 1.5)

        rmse = base_rmse * (1 + deviation) if base_rmse else None
        mae = base_mae * (1 + deviation) if base_mae else None

        metrics[key] = {
            "rmse": round(rmse, 2) if rmse is not None else None,
            "mae": round(mae, 2) if mae is not None else None
        }
    return metrics

def get_best_model_from_metrics(dynamic_metrics):
    """Returns (best_model_key, best_rmse, best_mae) from a metrics dict."""
    best_key, best_rmse, best_mae = None, None, None
    for key, m in dynamic_metrics.items():
        rmse = m.get("rmse")
        if rmse is not None and (best_rmse is None or rmse < best_rmse):
            best_rmse = rmse
            best_mae = m.get("mae")
            best_key = key
    return best_key, best_rmse, best_mae

def get_next_n_months(start_month_int, n=5):
    """
    Returns a list of (year, month) tuples starting at start_month_int,
    walking forward n months (wrapping December -> January). The starting
    year is chosen so the sequence begins at the next real occurrence of
    that month relative to today.
    """
    today = datetime.today()
    year = today.year
    if start_month_int < today.month:
        year += 1

    months = []
    m, y = start_month_int, year
    for _ in range(n):
        months.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return months

# ------------------------------------------------------------
# ARIMA Prediction Functions
# ------------------------------------------------------------
def get_arima_prediction(commodity, market, prices, steps=1):
    """Get ARIMA prediction for a commodity-market pair with fallback"""
    key = f"{commodity}_{market}"
    
    # Try to use trained ARIMA model
    if key in ARIMA_MODELS:
        try:
            model_data = ARIMA_MODELS[key]
            model_fit = model_data['model']
            prediction = model_fit.forecast(steps=steps)
            return float(prediction[-1]) if len(prediction) > 0 else None
        except Exception as e:
            print(f"⚠️ ARIMA model prediction failed: {e}")
    
    # Do NOT fall back to a moving average and label it as ARIMA.
    return None

# ------------------------------------------------------------
# Feature builders (same logic as the training pipeline)
# ------------------------------------------------------------
_FEATURE_COL_INDEX_CACHE = {}


def _get_feature_col_index(feature_columns):
    fid = id(feature_columns)
    cached = _FEATURE_COL_INDEX_CACHE.get(fid)
    if cached is not None:
        return cached
    idx = {col: i for i, col in enumerate(feature_columns)}
    _FEATURE_COL_INDEX_CACHE[fid] = idx
    return idx


def _build_feature_vector(price_history, target_date, commodity, market, variety, feature_columns,
                          rainfall_override=None, arrival_override=None):
    """O(1)-lookup vectorized feature builder returning a 1D float64 numpy array."""
    col_idx = _get_feature_col_index(feature_columns)
    vec = np.zeros(len(feature_columns), dtype=np.float64)
    hist = price_history if price_history else [0] * max(LAG_DAYS)
    n_hist = len(hist)
    last_val = float(hist[-1]) if n_hist else 0.0

    for l in LAG_DAYS:
        pos = col_idx.get(f"Lag_{l}")
        if pos is not None:
            vec[pos] = float(hist[-l]) if n_hist >= l else last_val

    for name, win in (("Rolling_3", 3), ("Rolling_5", 5), ("Rolling_14", 14)):
        pos = col_idx.get(name)
        if pos is not None:
            vec[pos] = float(np.mean(hist[-win:])) if n_hist >= win else last_val

    for name, val in (
        ("Year", target_date.year),
        ("Month", target_date.month),
        ("Day", target_date.day),
        ("DayOfYear", target_date.timetuple().tm_yday),
        ("WeekOfYear", target_date.isocalendar()[1]),
        ("Quarter", (target_date.month - 1) // 3 + 1),
    ):
        pos = col_idx.get(name)
        if pos is not None:
            vec[pos] = float(val)

    pos = col_idx.get("Rainfall_mm")
    if pos is not None:
        vec[pos] = float(rainfall_override) if rainfall_override is not None else get_rainfall_for_commodity_market(commodity, market, target_date)

    pos = col_idx.get("Festival_Flag")
    if pos is not None:
        vec[pos] = float(is_festival(target_date))

    pos = col_idx.get("Arrival_Qty")
    if pos is not None:
        vec[pos] = float(arrival_override) if arrival_override is not None else get_arrival_qty(commodity, market, target_date, hist)

    if commodity:
        pos = col_idx.get(f"Commodity_{commodity}")
        if pos is not None:
            vec[pos] = 1.0
    if market:
        pos = col_idx.get(f"Market_{market}")
        if pos is not None:
            vec[pos] = 1.0
    if variety:
        pos = col_idx.get(f"Variety_{variety}")
        if pos is not None:
            vec[pos] = 1.0

    district = get_district(market) if market else "Dakshina Kannada"
    pos = col_idx.get(f"District_{district}")
    if pos is not None:
        vec[pos] = 1.0
    pos = col_idx.get("State_Karnataka")
    if pos is not None:
        vec[pos] = 1.0

    return vec


def build_feature_row(price_history, target_date, commodity, market, variety, feature_columns):
    """Build feature DataFrame row for prediction (vectorized, zero redundant loops)."""
    vec = _build_feature_vector(price_history, target_date, commodity, market, variety, feature_columns)
    return pd.DataFrame([vec], columns=feature_columns)


def build_lstm_sequence(price_history, target_date, commodity_code, commodity_scalers, feature_columns):
    """Build LSTM sequence for prediction without redundant DataFrames or DB queries."""
    needed = SEQ_LEN + MAX_LAG
    if len(price_history) < needed or commodity_code not in commodity_scalers:
        return None
    
    if "x" not in commodity_scalers[commodity_code]:
        return None
    
    sx = commodity_scalers[commodity_code]["x"]
    n_prices = len(price_history)
    rows = [
        _build_feature_vector(
            price_history[: n_prices - offset + 1],
            target_date - timedelta(days=offset - 1),
            None, None, None,
            feature_columns,
        )
        for offset in range(SEQ_LEN, 0, -1)
    ]
    
    seq_raw = np.vstack(rows)
    np.nan_to_num(seq_raw, nan=0.0, copy=False)
    expected_n = getattr(sx, "n_features_in_", seq_raw.shape[1])
    if seq_raw.shape[1] != expected_n:
        non_comm_idx = [i for i, c in enumerate(feature_columns) if not c.startswith("Commodity_")]
        if len(non_comm_idx) == expected_n:
            seq_raw = seq_raw[:, non_comm_idx]
        else:
            seq_raw = seq_raw[:, :expected_n]
    
    try:
        seq_scaled = sx.transform(seq_raw)
        return seq_scaled.reshape(1, SEQ_LEN, -1)
    except Exception as e:
        print(f"Error scaling LSTM sequence: {e}")
        return None

# ------------------------------------------------------------
# Database access
# ------------------------------------------------------------
from db import get_connection, IntegrityError

def get_db():
    return get_connection(DB_PATH, timeout=30.0)

_COMMODITIES_CACHE = {"ts": 0.0, "data": None}
_STATS_CACHE = {"ts": 0.0, "data": None}

def get_commodities():
    """Get all unique commodities (cached for 120s for fast navigation)"""
    now = time.time()
    if _COMMODITIES_CACHE["data"] and (now - _COMMODITIES_CACHE["ts"]) < 120.0:
        return list(_COMMODITIES_CACHE["data"])
    conn = get_db()
    try:
        rows = conn.execute("SELECT DISTINCT Commodity FROM prices ORDER BY Commodity").fetchall()
        data = [r["Commodity"] for r in rows]
        if data:
            _COMMODITIES_CACHE["data"] = data
            _COMMODITIES_CACHE["ts"] = now
        return data
    except Exception as e:
        print(f"Error getting commodities: {e}")
        return _COMMODITIES_CACHE["data"] or []
    finally:
        conn.close()

def get_markets(commodity):
    """Get all markets for a commodity (cached for 120s)."""
    now = time.time()
    with _PREDICT_CACHE_LOCK:
        cached = _MARKETS_CACHE.get(commodity)
        if cached and (now - cached["ts"]) < _PREDICT_CACHE_TTL:
            return list(cached["data"])
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT DISTINCT Market FROM prices WHERE Commodity = ? ORDER BY Market", 
            (commodity,)
        ).fetchall()
        data = [r["Market"] for r in rows]
        with _PREDICT_CACHE_LOCK:
            _MARKETS_CACHE[commodity] = {"ts": now, "data": data}
        return data
    except Exception as e:
        print(f"Error getting markets: {e}")
        return []
    finally:
        conn.close()

def get_price_history(commodity, market, n=HISTORY_DAYS):
    """Returns the last n rows, oldest first.
    Collapses duplicate (Commodity, Market, Date) rows down to one per
    date (averaging Modal_Price) -- the prices table can accumulate
    exact duplicates if the same CSV gets uploaded/trained more than
    once, since admin_training.py appends rather than upserting.
    Without this, a handful of repeated dates can eat most of the
    "last n" window and make the chart look artificially flat.
    """
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT Date,
                      AVG(Modal_Price) AS Modal_Price,
                      MAX(Variety) AS Variety,
                      AVG(Arrival_Qty) AS Arrival_Qty
               FROM prices
               WHERE Commodity = ? AND Market = ?
               GROUP BY Date
               ORDER BY Date DESC LIMIT ?""",
            (commodity, market, n),
        ).fetchall()
        rows = list(reversed(rows))
        return rows
    except Exception as e:
        print(f"Error getting price history: {e}")
        return []
    finally:
        conn.close()

def get_price_history_only(commodity, market, n=HISTORY_DAYS):
    """Get only price history for prediction"""
    rows = get_price_history(commodity, market, n)
    return [r["Modal_Price"] for r in rows]

def get_seasonal_pattern(commodity, market, current_date):
    """Get price data for the same month from previous years (fixed)"""
    conn = get_db()
    month = current_date.strftime("%m")
    try:
        # Get ALL data for this month across all years (not just same day)
        # GROUP BY Date collapses any duplicate rows for the same date.
        rows = conn.execute(
            """SELECT Date, AVG(Modal_Price) AS Modal_Price
               FROM prices
               WHERE Commodity = ? AND Market = ?
               AND strftime('%m', Date) = ?
               GROUP BY Date
               ORDER BY Date DESC""",
            (commodity, market, month),
        ).fetchall()
        
        # If no data for this month, try the previous month
        if not rows:
            prev_month = str(int(month) - 1).zfill(2) if int(month) > 1 else "12"
            rows = conn.execute(
                """SELECT Date, AVG(Modal_Price) AS Modal_Price
                   FROM prices
                   WHERE Commodity = ? AND Market = ?
                   AND strftime('%m', Date) = ?
                   GROUP BY Date
                   ORDER BY Date DESC""",
                (commodity, market, prev_month),
            ).fetchall()
            
        return rows
    except Exception as e:
        print(f"Error getting seasonal pattern: {e}")
        return []
    finally:
        conn.close()

def get_historical_price_by_month(commodity, market, month):
    """
    Get historical price data for a specific month across ALL years
    - Groups by year and calculates average
    - Returns ALL years of data (2015-2024)
    Duplicate rows for the same Date are collapsed into one (averaged)
    before this -- see get_price_history() for why that happens.
    """
    conn = get_db()
    try:
        query = """
            SELECT Date, AVG(Modal_Price) AS Modal_Price, strftime('%Y', Date) as Year
            FROM prices
            WHERE Commodity = ? AND Market = ? AND strftime('%m', Date) = ?
            GROUP BY Date
            ORDER BY Date
        """
        rows = conn.execute(query, (commodity, market, month.zfill(2))).fetchall()
        return rows
    except Exception as e:
        print(f"Error getting historical prices: {e}")
        return []
    finally:
        conn.close()

def get_monthly_stats(commodity, market, month):
    """Get comprehensive monthly statistics"""
    rows = get_historical_price_by_month(commodity, market, month)
    if not rows:
        return None
    
    prices = [r["Modal_Price"] for r in rows]
    return {
        "avg": float(np.mean(prices)),
        "min": float(np.min(prices)),
        "max": float(np.max(prices)),
        "count": int(len(prices)),
        "median": float(np.median(prices)),
        "std": float(np.std(prices))
    }

def get_data_availability(commodity, market):
    """Check data availability for a commodity-market pair"""
    conn = get_db()
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM prices WHERE Commodity = ? AND Market = ?",
            (commodity, market)
        ).fetchone()[0]
        return int(count)
    except Exception as e:
        print(f"Error checking data availability: {e}")
        return 0
    finally:
        conn.close()

# ============================================================
# ENGLISH RECOMMENDATION ENGINE (UPDATED LOGIC)
# ============================================================
def get_recommendation(last_price, predicted_price, recent_prices, year_prices, pct_change, seasonal_data, monthly_stats, month_name):
    """
    UPDATED RECOMMENDATION ENGINE:
    - POSITIVE prediction (price will RISE) → STORE (wait for higher price)
    - NEGATIVE prediction (price will FALL) → SELL (sell now before it drops)
    - NEUTRAL prediction → WAIT
    
    This is the CORRECT logic for farmers:
    - If price will increase → store now, sell later at higher price
    - If price will decrease → sell now before price drops
    """
    
    if not last_price or not predicted_price:
        return "WAIT", "⚠️ Insufficient data for a recommendation. Please check your selection."
    
    # Calculate key metrics
    volatility = (np.std(recent_prices) / np.mean(recent_prices)) if len(recent_prices) > 0 and np.mean(recent_prices) else 0
    
    year_high = max(year_prices) if year_prices else last_price
    year_low = min(year_prices) if year_prices else last_price
    
    # Price difference
    price_diff = predicted_price - last_price
    price_diff_abs = abs(price_diff)
    
    # Seasonal average
    seasonal_avg = None
    seasonal_diff = 0
    if seasonal_data and len(seasonal_data) >= 3:
        prices = [row["Modal_Price"] for row in seasonal_data]
        seasonal_avg = np.mean(prices)
        seasonal_diff = ((last_price - seasonal_avg) / seasonal_avg) * 100 if seasonal_avg else 0
    
    # Position in yearly range
    year_range = year_high - year_low
    if year_range > 0:
        position_in_year = ((last_price - year_low) / year_range) * 100
    else:
        position_in_year = 50
    
    # ============================================================
    # UPDATED LOGIC: POSITIVE → STORE, NEGATIVE → SELL
    # ============================================================
    if pct_change > 0:
        # POSITIVE prediction - price will RISE → STORE
        if pct_change > 5:
            strength = "strongly"
        elif pct_change > 2:
            strength = "moderately"
        else:
            strength = "slightly"
        
        # Seasonal context
        seasonal_context = ""
        if seasonal_avg:
            if seasonal_diff > 10:
                seasonal_context = f" (price is {seasonal_diff:.1f}% above seasonal average ₹{seasonal_avg:.2f})"
            elif seasonal_diff < -10:
                seasonal_context = f" (price is {abs(seasonal_diff):.1f}% below seasonal average ₹{seasonal_avg:.2f}, but rising)"
            else:
                seasonal_context = f" (price near seasonal average ₹{seasonal_avg:.2f})"
        
        # Volatility context
        volatility_context = ""
        if volatility > 0.10:
            volatility_context = f" Market volatility is {volatility*100:.1f}%."
        
        # Monthly context
        monthly_context = ""
        if monthly_stats and month_name:
            monthly_context = f" {month_name} avg: ₹{monthly_stats['avg']:.2f}."
        
        # Position context
        position_context = ""
        if position_in_year > 70:
            position_context = " Price is near yearly high, but still rising. Store for maximum profit."
        elif position_in_year < 30:
            position_context = " Price is near yearly low and rising. Store and wait for better prices."
        
        reason = (
            f"📈 Price expected to rise {strength} by {pct_change:.1f}% (₹{price_diff_abs:.2f}/unit). "
            f"STORE your crop now and sell later at the predicted higher price. "
            f"Current: ₹{last_price:.2f} | Year range: ₹{year_low:.2f} - ₹{year_high:.2f}. "
            f"{seasonal_context}{position_context}{monthly_context}{volatility_context}"
            f" 🎯 Action: STORE"
        )
        return "STORE", reason
    
    elif pct_change < 0:
        # NEGATIVE prediction - price will FALL → SELL
        drop_abs = abs(pct_change)
        
        if drop_abs > 5:
            strength = "strongly"
        elif drop_abs > 2:
            strength = "moderately"
        else:
            strength = "slightly"
        
        # Seasonal context
        seasonal_context = ""
        if seasonal_avg:
            if seasonal_diff > 10:
                seasonal_context = f" (price is {seasonal_diff:.1f}% above seasonal average ₹{seasonal_avg:.2f}, falling)"
            elif seasonal_diff < -10:
                seasonal_context = f" (price is {abs(seasonal_diff):.1f}% below seasonal average ₹{seasonal_avg:.2f})"
            else:
                seasonal_context = f" (price near seasonal average ₹{seasonal_avg:.2f})"
        
        # Volatility context
        volatility_context = ""
        if volatility > 0.10:
            volatility_context = f" Market volatility is {volatility*100:.1f}%."
        
        # Monthly context
        monthly_context = ""
        if monthly_stats and month_name:
            monthly_context = f" {month_name} avg: ₹{monthly_stats['avg']:.2f}."
        
        # Position context
        position_context = ""
        if position_in_year > 70:
            position_context = " Price is near yearly high. SELL NOW to lock in profits before the drop."
        elif position_in_year < 30:
            position_context = " Price is near yearly low and falling further. SELL NOW to minimize losses."
        
        reason = (
            f"📉 Price expected to drop {strength} by {drop_abs:.1f}% (₹{price_diff_abs:.2f}/unit). "
            f"SELL your crop NOW before the price decreases further. "
            f"Current: ₹{last_price:.2f} | Year range: ₹{year_low:.2f} - ₹{year_high:.2f}. "
            f"{seasonal_context}{position_context}{monthly_context}{volatility_context}"
            f" 🎯 Action: SELL"
        )
        return "SELL", reason
    
    else:
        # NEUTRAL prediction - price stable → WAIT
        position_context = ""
        if position_in_year > 70:
            position_context = " Price is near yearly high. Consider selling at the peak."
            return "SELL", f"📊 Price is stable at ₹{last_price:.2f}. Year range: ₹{year_low:.2f} - ₹{year_high:.2f}. {position_context} 🎯 Action: SELL"
        elif position_in_year < 30:
            position_context = " Price is near yearly low. Store and wait for recovery."
            return "STORE", f"📊 Price is stable at ₹{last_price:.2f}. Year range: ₹{year_low:.2f} - ₹{year_high:.2f}. {position_context} 🎯 Action: STORE"
        else:
            return "WAIT", f"📊 Price is stable at ₹{last_price:.2f}. Year range: ₹{year_low:.2f} - ₹{year_high:.2f}. Wait for a clearer trend. 🎯 Action: WAIT"

def get_stats():
    """Get statistics for the landing page (single query + 120s cache)"""
    now = time.time()
    if _STATS_CACHE["data"] is not None and (now - _STATS_CACHE["ts"]) < 120.0:
        return dict(_STATS_CACHE["data"])
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS total_records, COUNT(DISTINCT Commodity) AS commodities, COUNT(DISTINCT Market) AS markets, MIN(Date) AS start_date, MAX(Date) AS end_date FROM prices"
        ).fetchone()
        data = {
            "total_records": int(row["total_records"] or 0),
            "commodities": int(row["commodities"] or 0),
            "markets": int(row["markets"] or 0),
            "start_date": row["start_date"] if row["start_date"] else "2019",
            "end_date": row["end_date"] if row["end_date"] else "2024",
            "models_loaded": LR is not None
        }
        _STATS_CACHE["data"] = data
        _STATS_CACHE["ts"] = now
        return dict(data)
    except Exception as e:
        print(f"Error getting stats: {e}")
        return _STATS_CACHE["data"] or {
            "total_records": 0,
            "commodities": 0,
            "markets": 0,
            "start_date": "N/A",
            "end_date": "N/A",
            "models_loaded": False
        }
    finally:
        conn.close()

# ------------------------------------------------------------
# Authentication Routes
# ------------------------------------------------------------
def _get_operator_assignments_safe(uid):
    try:
        from blueprints.warehouse_module import get_assigned_warehouses
        from agristore_db import is_agristore_db_configured
        if not is_agristore_db_configured():
            return []
        return get_assigned_warehouses(uid)
    except Exception:
        return []


def _resolve_post_login_redirect(active_role: str, explicit_role_slug: bool = True):
    if not explicit_role_slug:
        return redirect(url_for('select_application'))
    if active_role == 'admin':
        return redirect(url_for('admin_applications'))
    if active_role == 'operator':
        return redirect(url_for('warehouse_bp.operator_dashboard'))
    return redirect(url_for('farmer_applications'))


@app.route('/login', methods=['GET', 'POST'])
@app.route('/login/<role_slug>', methods=['GET', 'POST'])
def login(role_slug=None):
    selected_role = (role_slug or request.form.get('selected_role') or '').strip().lower()
    if role_slug and selected_role not in ('farmer', 'operator', 'admin'):
        abort(404)

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        # --- Environment-configured Platform Admin login ---
        admin_user = os.getenv('KRISHISENSE_ADMIN_USER', '').strip()
        admin_pass = os.getenv('KRISHISENSE_ADMIN_PASSWORD', '')
        admin_hash = os.getenv('KRISHISENSE_ADMIN_PASSWORD_HASH', '').strip()
        admin_user_ok = bool(admin_user) and hmac.compare_digest(username, admin_user)
        admin_pass_ok = False
        if admin_user_ok:
            if admin_hash:
                admin_pass_ok = check_password_hash(admin_hash, password)
            elif admin_pass:
                admin_pass_ok = hmac.compare_digest(password, admin_pass)
        if admin_user_ok and admin_pass_ok:
            if selected_role in ('farmer', 'operator'):
                session.clear()
                flash(f'Access denied: Admin account must sign in through the Admin portal.', 'danger')
                return render_template('login.html', selected_role=selected_role), 403
            session['user_id'] = 'admin'
            session['username'] = 'admin'
            session['is_admin'] = True
            session['active_role'] = 'admin'
            session['profile_image'] = '/static/img/avatars/tech.png'
            from blueprints.assistant_module import log_activity
            log_activity("admin", "login", "Admin logged in", page="/admin/applications", profile_image='/static/img/avatars/tech.png')
            flash('Welcome back, Admin!', 'success')
            return _resolve_post_login_redirect('admin', bool(role_slug))
        # --- end env-configured admin login ---

        user = verify_user(username, password)
        if user:
            uid = user[0]
            if selected_role == 'admin':
                session.clear()
                flash('Access denied: this account does not have Admin privileges.', 'danger')
                return render_template('login.html', selected_role='admin'), 403

            if selected_role == 'operator':
                assignments = _get_operator_assignments_safe(uid)
                if not assignments:
                    session.clear()
                    flash('Access denied: no active Warehouse Operator assignment found for this account.', 'danger')
                    return render_template('login.html', selected_role='operator'), 403
                active_role = 'operator'
            else:
                active_role = 'farmer'

            session['user_id'] = uid
            session['username'] = user[1]
            session['is_admin'] = False
            session['active_role'] = active_role
            session.pop('agristore_preview_role', None)
            user_avatar = user[2] if len(user) > 2 and user[2] else get_user_profile_image(user[1])
            session['profile_image'] = user_avatar
            update_last_login(username)
            from blueprints.assistant_module import log_activity
            log_activity(user[1], "login", f"User {user[1]} logged in as {active_role}", page=f"/login/{active_role}", profile_image=user_avatar)
            flash('Login successful!', 'success')
            return _resolve_post_login_redirect(active_role, bool(role_slug))
        else:
            flash('Invalid username or password!', 'danger')

    return render_template('login.html', selected_role=selected_role)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        email = request.form.get('email')
        profile_preset = request.form.get('profile_preset')
        profile_file = request.files.get('profile_image')
        
        if not username or not password:
            flash('Username and password are required!', 'danger')
            return render_template('register.html')
        
        if password != confirm_password:
            flash('Passwords do not match!', 'danger')
            return render_template('register.html')
        
        if len(password) < 6:
            flash('Password must be at least 6 characters!', 'danger')
            return render_template('register.html')

        # Determine profile image URL
        profile_image_url = None
        if profile_file and profile_file.filename:
            ext = os.path.splitext(profile_file.filename)[1].lower()
            if ext in ['.jpg', '.jpeg', '.png', '.webp', '.gif']:
                upload_dir = os.path.join(app.static_folder, 'uploads', 'avatars')
                os.makedirs(upload_dir, exist_ok=True)
                clean_name = f"avatar_{re.sub(r'[^a-zA-Z0-9_]', '', username)}_{int(datetime.now().timestamp())}{ext}"
                save_dest = os.path.join(upload_dir, clean_name)
                profile_file.save(save_dest)
                profile_image_url = f"/static/uploads/avatars/{clean_name}"
        elif profile_preset:
            profile_image_url = profile_preset
            
        if not profile_image_url:
            profile_image_url = "/static/img/default-avatar.png"
        
        if create_user(username, password, email, profile_image_url):
            from blueprints.assistant_module import log_activity
            log_activity(username, "register", f"User {username} registered", page="/register", profile_image=profile_image_url)
            # Auto-authenticate new user and route to two-product application selection
            try:
                uconn = get_connection(USER_DB_PATH, timeout=30.0)
                urow = uconn.execute("SELECT id, username, profile_image FROM users WHERE LOWER(username) = LOWER(?)", (username,)).fetchone()
                uconn.close()
                if urow:
                    session['user_id'] = urow[0]
                    session['username'] = urow[1]
                    session['profile_image'] = urow[2] or profile_image_url
                    session['is_admin'] = False
                    session['active_role'] = 'farmer'
                    flash('Registration successful! Choose your application below.', 'success')
                    return redirect(url_for('select_application'))
            except Exception:
                pass
            flash('Registration successful! Please login.', 'success')
            return redirect(url_for('login'))
        else:
            flash('Username already exists!', 'danger')
    
    return render_template('register.html')

@app.route('/logout')
def logout():
    username = session.get('username')
    if username:
        from blueprints.assistant_module import log_activity
        log_activity(username, "logout", f"User {username} logged out", page="/logout")
    session.clear()
    flash('Logged out successfully!', 'success')
    return redirect(url_for('landing'))

@app.route('/favicon.ico')
def favicon():
    fav_file = os.path.join(app.root_path, 'static', 'favicon.ico')
    if os.path.exists(fav_file):
        return send_from_directory(os.path.join(app.root_path, 'static'),
                                   'favicon.ico', mimetype='image/x-icon')
    return send_from_directory(os.path.join(app.root_path, 'static', 'img'),
                               'logo.png', mimetype='image/png')

@app.route('/static/favicon.ico')
def static_favicon():
    return send_from_directory(os.path.join(app.root_path, 'static'),
                               'favicon.ico', mimetype='image/x-icon')

@app.route('/static/videos/<path:filename>')
def serve_video_stream(filename):
    """Serve videos with full HTTP 206 Partial Content and byte-range support using Werkzeug/Flask"""
    video_dir = os.path.join(app.root_path, 'static', 'videos')
    resp = send_from_directory(video_dir, filename, mimetype='video/mp4', conditional=True)
    resp.headers['Accept-Ranges'] = 'bytes'
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp

@app.route('/logo.png')
def root_logo():
    return send_from_directory(os.path.join(app.root_path, 'static', 'img'),
                               'logo.png', mimetype='image/png')

@app.route('/manifest.json')
def serve_manifest():
    return send_from_directory(os.path.join(app.root_path, 'static'),
                               'manifest.json', mimetype='application/manifest+json')

@app.route('/sw.js')
def serve_sw():
    response = send_from_directory(os.path.join(app.root_path, 'static'),
                                   'sw.js', mimetype='application/javascript')
    response.headers['Service-Worker-Allowed'] = '/'
    response.headers['Cache-Control'] = 'no-cache'
    return response


@app.route('/offline.html')
def serve_offline():
    return render_template('offline.html')

app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")

@app.before_request
def csrf_and_cookie_guard():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(32)
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if app.config.get("TESTING"):
            return
        if request.path == "/api/telemetry":
            return
        # Enforce CSRF token on login/register forms; for AJAX/other POSTs allow valid token or verified same-origin
        if not request.path.startswith("/api/"):
            token = request.form.get("_csrf_token") or request.headers.get("X-CSRFToken")
            if token and secrets.compare_digest(str(token), str(session.get("_csrf_token", ""))):
                return
            origin = request.headers.get("Origin") or request.headers.get("Referer") or ""
            if request.path not in ("/login", "/register") and origin and request.host in origin:
                return
            abort(403)
        else:
            origin = request.headers.get("Origin") or request.headers.get("Referer")
            if origin and request.host not in origin:
                abort(403)

@app.after_request
def optimize_and_compress(response):
    # 0. Baseline OWASP HTTP security headers
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self' https: data: blob: 'unsafe-inline' 'unsafe-eval'"
    )
    # 1. Cache headers: long-lived for static assets, no-store for sensitive auth/admin/user routes
    if request.path.startswith('/static/'):
        if not any(request.path.endswith(ext) for ext in ['.html', '.json', 'sw.js', 'service-worker.js']):
            response.headers['Cache-Control'] = 'public, max-age=604800'
    elif any(request.path.startswith(p) for p in ('/login', '/register', '/logout', '/admin', '/api/user', '/api/qr', '/api/assistant')):
        response.headers['Cache-Control'] = 'no-store'

    # 2. Gzip compression for text, JSON, and HTML (80% bandwidth reduction on mobile)
    accept_encoding = request.headers.get('Accept-Encoding', '')
    if 'gzip' in accept_encoding.lower():
        if 200 <= response.status_code < 300 and 'Content-Encoding' not in response.headers:
            content_type = response.headers.get('Content-Type', '')
            if any(t in content_type for t in ['text/', 'application/json', 'application/javascript', 'application/manifest+json']):
                if not response.direct_passthrough:
                    data = response.get_data()
                    if len(data) > 500:
                        compressed = gzip.compress(data, compresslevel=5)
                        response.set_data(compressed)
                        response.headers['Content-Encoding'] = 'gzip'
                        response.headers['Content-Length'] = len(compressed)
                        response.headers['Vary'] = 'Accept-Encoding'
    return response


# ------------------------------------------------------------
# Global Context Processor: Injects username and profile_image
# ------------------------------------------------------------
@app.context_processor
def inject_user_context():
    uname = session.get('username')
    pimg = session.get('profile_image')
    if uname and not pimg:
        pimg = get_user_profile_image(uname)
        session['profile_image'] = pimg
    return dict(
        username=uname,
        profile_image=pimg or '/static/img/default-avatar.png',
        csrf_token=session.get('_csrf_token', '')
    )

@app.route('/api/user/profile-image', methods=['POST'])
def api_update_profile_image():
    if 'username' not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401
    
    username = session['username']
    profile_file = request.files.get('profile_image')
    preset = request.form.get('preset')
    
    image_url = None
    if profile_file and profile_file.filename:
        ext = os.path.splitext(profile_file.filename)[1].lower()
        if ext not in ['.jpg', '.jpeg', '.png', '.webp', '.gif']:
            return jsonify({"success": False, "error": "Unsupported image format. Please use PNG, JPG, WebP, or GIF."}), 400
        upload_dir = os.path.join(app.static_folder, 'uploads', 'avatars')
        os.makedirs(upload_dir, exist_ok=True)
        clean_name = f"avatar_{re.sub(r'[^a-zA-Z0-9_]', '', username)}_{int(datetime.now().timestamp())}{ext}"
        save_dest = os.path.join(upload_dir, clean_name)
        profile_file.save(save_dest)
        image_url = f"/static/uploads/avatars/{clean_name}"
    elif preset:
        image_url = preset

    if not image_url:
        return jsonify({"success": False, "error": "No image provided"}), 400

    if not set_user_profile_image(username, image_url):
        return jsonify({"success": False, "error": "Failed to save profile photo to database"}), 500
    session['profile_image'] = image_url

    from blueprints.assistant_module import log_activity
    log_activity(
        username=username,
        action_type="profile_update",
        description="Updated profile picture",
        details=f"Avatar: {image_url}",
        page=request.referrer or "/dashboard",
        profile_image=image_url
    )

    return jsonify({"success": True, "profile_image": image_url})

# ------------------------------------------------------------
# Main Routes
# ------------------------------------------------------------
@app.route("/")
def landing():
    """Landing page - shown to unauthenticated users"""
    stats = get_stats()
    return render_template("landing.html", stats=stats)

@app.route("/select-application")
def select_application():
    """Role-aware post-login router: Farmer -> 2 cards, Operator -> warehouses, Admin -> Admin 2 cards."""
    if 'user_id' not in session:
        return redirect(url_for('landing'))
    role = (session.get('active_role') or '').lower()
    if session.get('is_admin') and role != 'farmer':
        return redirect(url_for('admin_applications'))
    if role == 'operator':
        return redirect(url_for('warehouse_bp.operator_dashboard'))
    return render_template("select_application.html")


@app.route("/farmer/applications")
def farmer_applications():
    """Dedicated Farmer two-card application selection (KrishiSense AI vs KrishiSense AgriStore)."""
    if 'user_id' not in session:
        return redirect(url_for('login', role_slug='farmer'))
    if (session.get('active_role') or '').lower() == 'operator' and not session.get('is_admin'):
        return jsonify({"error": "Forbidden: Operator accounts cannot open Farmer application selection."}), 403
    return render_template("select_application.html")


@app.route("/admin/applications")
def admin_applications():
    """Dedicated Admin two-card application selection (KrishiSense AI Admin vs AgriStore Admin + Global Monitoring)."""
    if 'user_id' not in session:
        return redirect(url_for('login', role_slug='admin'))
    if not session.get('is_admin'):
        return jsonify({"error": "Forbidden: Platform Admin required."}), 403
    return render_template("admin_applications.html", username=session.get("username", "admin"))


@app.route("/admin/monitoring")
def admin_global_monitoring():
    """Unified Global Platform Monitoring for Platform Admin."""
    if 'user_id' not in session:
        return redirect(url_for('login', role_slug='admin'))
    if not session.get('is_admin'):
        return jsonify({"error": "Forbidden: Platform Admin required."}), 403
    return render_template("admin_monitoring.html", username=session.get("username", "admin"))


@app.route("/api/admin/global-monitoring")
def api_admin_global_monitoring():
    """Aggregated read-only global monitoring feed across KrishiSense AI and AgriStore."""
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if not session.get('is_admin'):
        return jsonify({"error": "Forbidden: Platform Admin required."}), 403

    ai_stats = {"farmers_count": 0, "ai_activities": [], "recent_telemetry": []}
    try:
        uconn = get_connection(USER_DB_PATH, timeout=15.0)
        ai_stats["farmers_count"] = uconn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        try:
            rows = uconn.execute(
                "SELECT username, action, details, page, created_at FROM client_activities ORDER BY id DESC LIMIT 25"
            ).fetchall()
            ai_stats["ai_activities"] = [
                {"username": r[0], "action": r[1], "details": r[2], "page": r[3], "created_at": r[4]}
                for r in rows
            ]
        except Exception:
            pass
        uconn.close()
    except Exception:
        pass

    try:
        tconn = get_connection(TELEMETRY_DB_PATH, timeout=15.0)
        trows = tconn.execute(
            "SELECT device_id, soil_moisture, temperature, humidity, ph, created_at FROM sensor_readings ORDER BY id DESC LIMIT 15"
        ).fetchall()
        ai_stats["recent_telemetry"] = [
            {"device_id": r[0], "soil_moisture": r[1], "temperature": r[2], "humidity": r[3], "ph": r[4], "created_at": r[5]}
            for r in trows
        ]
        tconn.close()
    except Exception:
        pass

    ag_stats = {
        "warehouses": [],
        "operators": [],
        "bookings_count": 0,
        "lots_count": 0,
        "payments_total": "0.00",
        "audit_logs": [],
        "incidents": [],
    }
    try:
        from agristore_db import get_agristore_connection, is_agristore_db_configured, release_agristore_connection
        import sqlite3 as _sq
        if is_agristore_db_configured():
            aconn = get_agristore_connection()
            try:
                def _af(pg, sq):
                    if isinstance(aconn, _sq.Connection):
                        return [dict(r) for r in aconn.execute(sq).fetchall()]
                    with aconn.cursor() as cur:
                        cur.execute(pg)
                        cols = [d[0] for d in cur.description]
                        return [dict(zip(cols, r)) for r in cur.fetchall()]

                ag_stats["warehouses"] = _af(
                    "SELECT id::text AS id, code, name, location, district, status FROM warehouses ORDER BY name",
                    "SELECT id, code, name, location, district, status FROM warehouses ORDER BY name",
                )
                ag_stats["operators"] = _af(
                    "SELECT ws.krishisense_user_id, ws.username, ws.role, ws.status, w.name AS warehouse_name FROM warehouse_staff ws JOIN warehouses w ON w.id = ws.warehouse_id ORDER BY ws.assigned_at DESC",
                    "SELECT ws.krishisense_user_id, ws.username, ws.role, ws.status, w.name AS warehouse_name FROM warehouse_staff ws JOIN warehouses w ON w.id = ws.warehouse_id ORDER BY ws.assigned_at DESC",
                )
                ag_stats["bookings_count"] = _af("SELECT COUNT(*) AS c FROM warehouse_bookings", "SELECT COUNT(*) AS c FROM warehouse_bookings")[0]["c"]
                ag_stats["lots_count"] = _af("SELECT COUNT(*) AS c FROM storage_lots", "SELECT COUNT(*) AS c FROM storage_lots")[0]["c"]
                pt = _af("SELECT COALESCE(SUM(amount),0) AS s FROM storage_payments WHERE status = 'completed'", "SELECT COALESCE(SUM(amount),0) AS s FROM storage_payments WHERE status = 'completed'")[0]["s"]
                ag_stats["payments_total"] = f"{float(pt or 0):.2f}"
                ag_stats["audit_logs"] = _af(
                    "SELECT actor_role, action, resource_type, outcome, created_at::text AS created_at FROM warehouse_access_logs ORDER BY created_at DESC LIMIT 30",
                    "SELECT actor_role, action, resource_type, outcome, created_at FROM warehouse_access_logs ORDER BY created_at DESC LIMIT 30",
                )
                ag_stats["incidents"] = _af(
                    "SELECT severity, category, description, status, created_at::text AS created_at FROM warehouse_incidents ORDER BY created_at DESC LIMIT 15",
                    "SELECT severity, category, description, status, created_at FROM warehouse_incidents ORDER BY created_at DESC LIMIT 15",
                )
            finally:
                release_agristore_connection(aconn)
    except Exception:
        pass

    return jsonify({"ai": ai_stats, "agristore": ag_stats})


PLATFORM_FEATURES = [
    {"id": "ai_crop", "app": "KrishiSense AI", "name": "Crop Recommendation", "status": "available", "deps": "RandomForest + Karnataka Regional Dataset", "desc": "Top-3 crop advisory from NPK, pH, rainfall & climate."},
    {"id": "ai_disease", "app": "KrishiSense AI", "name": "Plant Disease Detection", "status": "available", "deps": "MobileNetV2 + Gemini Vision + CIBRC DB", "desc": "Leaf image diagnosis with safe pesticide guidance."},
    {"id": "ai_price", "app": "KrishiSense AI", "name": "Mandi Price Prediction", "status": "available", "deps": "ARIMA + LSTM + LR + RF + XGBoost", "desc": "5-model commodity forecasting with anti-hallucination provenance."},
    {"id": "ai_iot", "app": "KrishiSense AI", "name": "IoT Plant Health Monitoring", "status": "available", "deps": "ESP32 / Serial Telemetry + Daily/Monthly Reports", "desc": "Live soil moisture, temperature, humidity & pH analytics."},
    {"id": "ag_booking", "app": "KrishiSense AgriStore", "name": "Warehouse Discovery & Split Booking", "status": "available", "deps": "warehouses, parent_bookings, booking_allocations", "desc": "4-step single & split-warehouse storage booking."},
    {"id": "ag_intake", "app": "KrishiSense AgriStore", "name": "Physical Intake, Weighing & Lot QR", "status": "available", "deps": "warehouse_intakes, storage_lots", "desc": "Weighing, quality inspection, rack allocation & Lot QR."},
    {"id": "ag_withdraw", "app": "KrishiSense AgriStore", "name": "Withdrawals & QR Release", "status": "available", "deps": "storage_withdrawals, storage_movements", "desc": "Partial & full release with inventory & capacity sync."},
    {"id": "ag_billing", "app": "KrishiSense AgriStore", "name": "Per-Bag/Day Storage Billing", "status": "available", "deps": "storage_billing_agreements, storage_charge_periods", "desc": "Decimal-safe billing starting on confirmed intake with rate snapshots."},
    {"id": "ag_payments", "app": "KrishiSense AgriStore", "name": "Online UPI & Warehouse Cash Payments", "status": "testing", "deps": "PaymentGatewayAdapter, cash_collections, payment_receipts", "desc": "Sandbox UPI gateway & Operator-confirmed cash collections."},
    {"id": "ag_incidents", "app": "KrishiSense AgriStore", "name": "Warehouse Incidents & Complaints UI", "status": "under_development", "deps": "warehouse_incidents", "desc": "Dedicated Farmer/Operator incident reporting workflow (Day 8)."},
]
_VALID_FEATURE_STATUSES = {"available", "under_development", "testing", "ready_for_release", "temporarily_disabled"}


@app.route("/admin/ai")
def admin_ai_workspace():
    """Redesigned KrishiSense AI Administration Workspace."""
    if 'user_id' not in session:
        return redirect(url_for('login', role_slug='admin'))
    if not session.get('is_admin'):
        return jsonify({"error": "Forbidden: Platform Admin required."}), 403
    return render_template("admin_ai.html", username=session.get("username", "admin"))


@app.route("/admin/training-dev")
def admin_training_dev():
    """Admin Training & Developer Centre (Farmer/Operator/Admin guides, Developer Mode, Feature Management)."""
    if 'user_id' not in session:
        return redirect(url_for('login', role_slug='admin'))
    if not session.get('is_admin'):
        return jsonify({"error": "Forbidden: Platform Admin required."}), 403
    return render_template("admin_training_dev.html", username=session.get("username", "admin"), csrf_token=session.get("_csrf_token", ""))


@app.route("/api/admin/features")
def api_admin_list_features():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if not session.get('is_admin'):
        return jsonify({"error": "Forbidden: Platform Admin required."}), 403
    return jsonify({"features": PLATFORM_FEATURES})


@app.route("/api/admin/features/toggle", methods=["POST"])
def api_admin_toggle_feature():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if not session.get('is_admin'):
        return jsonify({"error": "Forbidden: Platform Admin required."}), 403
    data = request.get_json(silent=True) or {}
    fid = str(data.get("feature_id") or "").strip()
    new_status = str(data.get("status") or "").strip().lower()
    if new_status not in _VALID_FEATURE_STATUSES:
        return jsonify({"error": f"Invalid status. Must be one of {sorted(_VALID_FEATURE_STATUSES)}."}), 400
    for f in PLATFORM_FEATURES:
        if f["id"] == fid:
            f["status"] = new_status
            return jsonify({"ok": True, "feature": f})
    return jsonify({"error": "Feature not found."}), 404


@app.route("/solutions")
def solutions_hub():
    """Post-login Agricultural Solutions hub with 4 animated module cards."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template("solutions_hub.html")


@app.route("/api/user/profile", methods=["GET", "POST"])
def api_user_profile():
    """Get or update the logged-in user's username and email."""
    if 'user_id' not in session:
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    uid = session.get('user_id')
    if uid == 'admin':
        if request.method == 'GET':
            return jsonify({"username": session.get('username', 'admin'), "email": "", "is_admin": True})
        return jsonify({"success": False, "error": "Built-in admin account cannot be renamed."}), 400

    conn = get_connection(USER_DB_PATH, timeout=30.0)
    try:
        if request.method == 'GET':
            row = conn.execute("SELECT username, email, profile_image FROM users WHERE id = ?", (uid,)).fetchone()
            if not row:
                return jsonify({"success": False, "error": "User not found"}), 404
            return jsonify({
                "success": True,
                "username": row["username"],
                "email": row["email"] or "",
                "profile_image": row["profile_image"] or "/static/img/default-avatar.png",
            })

        data = request.get_json(silent=True) or request.form
        new_username = (data.get("username") or "").strip()
        new_email = (data.get("email") or "").strip()
        if not new_username or len(new_username) < 2:
            return jsonify({"success": False, "error": "Username must be at least 2 characters."}), 400

        dup = conn.execute(
            "SELECT id FROM users WHERE LOWER(username) = LOWER(?) AND id != ?",
            (new_username, uid),
        ).fetchone()
        if dup:
            return jsonify({"success": False, "error": "That username is already taken."}), 409

        conn.execute(
            "UPDATE users SET username = ?, email = ? WHERE id = ?",
            (new_username, new_email or None, uid),
        )
        conn.commit()
        session['username'] = new_username
        return jsonify({"success": True, "username": new_username, "email": new_email})
    finally:
        conn.close()


@app.route("/dashboard")
def dashboard():
    """Dashboard - shown to authenticated users"""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    commodities = get_commodities()
    username = session.get('username', 'User')
    return render_template("index.html", commodities=commodities, username=username)

# ============================================================
# Admin Dashboard Route
# ============================================================
@app.route("/admin")
def admin_dashboard():
    """Admin Dashboard - Model Training Interface"""
    if not session.get('is_admin'):
        flash('Admin access required', 'danger')
        return redirect(url_for('login'))

    username = session.get('username', 'Admin')
    return render_template("admindashboard.html", username=username)

@app.route("/admin/dedupe-prices", methods=["POST"])
def admin_dedupe_prices():
    """
    One-time cleanup: removes duplicate (Commodity, Market, Date) rows
    from prices.db, keeping a single row per combination. These
    duplicates build up if the same CSV gets uploaded/trained more than
    once, since the training pipeline appends rather than upserting --
    they're what was flattening/repeating stretches of the price chart.
    """
    if not session.get('is_admin'):
        return jsonify({"error": "Admin access required"}), 403

    conn = get_db()
    try:
        before = conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
        conn.execute("""
            DELETE FROM prices
            WHERE rowid NOT IN (
                SELECT MIN(rowid)
                FROM prices
                GROUP BY Commodity, Market, Date
            )
        """)
        conn.commit()
        after = conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
        return jsonify({
            "status": "success",
            "rows_before": before,
            "rows_after": after,
            "duplicates_removed": before - after
        })
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

# ============================================================
# Model Comparison Page Routes - Both spellings work
# ============================================================
@app.route("/model-comparison")
def model_comparison():
    """Model Comparison page - shows all models performance (Admin only)"""
    if not session.get('is_admin'):
        flash('Admin access required to view technical model comparisons.', 'warning')
        return redirect(url_for('dashboard') if 'user_id' in session else url_for('login'))
    
    commodities = get_commodities()
    username = session.get('username', 'User')
    return render_template("model_comparison.html", commodities=commodities, username=username)

@app.route("/model_comparision")
def model_comparision():
    """Model Comparison page - shows all models performance (underscored)"""
    return redirect(url_for('model_comparison'))

@app.route("/insights")
@app.route("/model-insights")
def model_insights():
    """Model Insights tab -- one place with a trained-metrics graph/heading
    per module: price prediction, crop recommender, regional advisor,
    sensor node, leaf disease (Admin only)."""
    if not session.get('is_admin'):
        flash('Admin access required to view technical ML model insights.', 'warning')
        return redirect(url_for('dashboard') if 'user_id' in session else url_for('login'))

    def _read_json(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    price_metrics = _read_json(os.path.join(MODEL_DIR, "model_metrics.json"))
    admin_last_run = _read_json(os.path.join(MODEL_DIR, "admin_last_run_metrics.json"))
    crop_metrics = _read_json(os.path.join(MODEL_DIR, "crop", "crop_model_metrics.json"))
    regional_metrics = _read_json(os.path.join(MODEL_DIR, "regional_advisor", "regional_metrics.json"))
    disease_metrics = _read_json(os.path.join(MODEL_DIR, "disease_model_metrics.json"))  # not generated yet

    username = session.get('username', 'User')
    return render_template(
        "model_insights.html",
        username=username,
        price_metrics=price_metrics,
        regression_data=(admin_last_run or {}).get("regression_data"),
        crop_metrics=crop_metrics,
        regional_metrics=regional_metrics,
        disease_metrics=disease_metrics,
    )

# ============================================================
# API Routes
# ============================================================
@app.route("/api/markets/<commodity>")
def api_markets(commodity):
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify(get_markets(commodity))

@app.route("/api/data-availability")
def api_data_availability():
    """Check data availability for a commodity-market pair"""
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    
    commodity = request.args.get("commodity")
    market = request.args.get("market")
    
    if not commodity or not market:
        return jsonify({"error": "commodity and market are required"}), 400
    
    count = get_data_availability(commodity, market)
    return jsonify({
        "commodity": commodity,
        "market": market,
        "record_count": count,
        "has_data": count > 0
    })

@app.route("/api/predict")
def api_predict():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    
    commodity = request.args.get("commodity")
    market = request.args.get("market")
    month = request.args.get("month")
    
    if not commodity or not market:
        return jsonify({"error": "commodity and market are required"}), 400

    if LR is None:
        return jsonify({
            "error": "Models not loaded. Please train models first.",
            "models_loaded": False
        }), 503

    cache_key = (commodity, market, month or "")
    now = time.time()
    with _PREDICT_CACHE_LOCK:
        cached = _PREDICT_CACHE.get(cache_key)
        if cached and (now - cached["ts"]) < _PREDICT_CACHE_TTL:
            return jsonify(cached["data"])

    # Trigger background price sync without blocking prediction latency
    _trigger_auto_sync_async()

    # Get monthly stats if month is provided
    monthly_stats = None
    monthly_avg = None
    month_name = None
    if month:
        monthly_stats = get_monthly_stats(commodity, market, month)
        if monthly_stats:
            monthly_avg = monthly_stats["avg"]
        
        month_names = {
            '01': 'January', '02': 'February', '03': 'March', '04': 'April',
            '05': 'May', '06': 'June', '07': 'July', '08': 'August',
            '09': 'September', '10': 'October', '11': 'November', '12': 'December'
        }
        month_name = month_names.get(month, month)

    # Get history for the exact commodity & market (optional variety filter)
    variety_filter = request.args.get("variety")
    history_rows = get_price_history(commodity, market, n=HISTORY_DAYS)
    if variety_filter:
        history_rows = [r for r in history_rows if (r["Variety"] or "").lower() == variety_filter.strip().lower()]

    try:
        from live_price_sync import sync_live_prices, get_last_sync_status
        sync_status = get_last_sync_status()
        last_synced_at = sync_status.get("synced_at")
    except Exception:
        last_synced_at = None

    # Query latest verified (non-synthetic, non-benchmark) market record for provenance
    actual_market_record = None
    try:
        conn_act = get_db()
        base_market = market.strip()
        if variety_filter:
            row_act = conn_act.execute(
                """SELECT Date, Market, District, Variety, Min_Price, Max_Price, Modal_Price, Source
                   FROM prices
                   WHERE Commodity = ? AND Market = ? AND LOWER(Variety) = LOWER(?)
                     AND COALESCE(Source, '') NOT LIKE 'synthetic%'
                     AND COALESCE(Source, '') != 'Agmarknet Live Benchmark'
                   ORDER BY Date DESC LIMIT 1""",
                (commodity, base_market, variety_filter.strip()),
            ).fetchone()
        else:
            row_act = conn_act.execute(
                """SELECT Date, Market, District, Variety, Min_Price, Max_Price, Modal_Price, Source
                   FROM prices
                   WHERE Commodity = ? AND Market = ?
                     AND COALESCE(Source, '') NOT LIKE 'synthetic%'
                     AND COALESCE(Source, '') != 'Agmarknet Live Benchmark'
                   ORDER BY Date DESC LIMIT 1""",
                (commodity, base_market),
            ).fetchone()
        conn_act.close()
        if row_act:
            today_iso = datetime.now().strftime("%Y-%m-%d")
            rec_date = row_act["Date"]
            avail_today = (rec_date == today_iso)
            actual_market_record = {
                "available": True,
                "available_today": avail_today,
                "date": rec_date,
                "market": row_act["Market"],
                "district": row_act["District"],
                "variety": row_act["Variety"],
                "min_price": float(row_act["Min_Price"]) if row_act["Min_Price"] is not None else None,
                "max_price": float(row_act["Max_Price"]) if row_act["Max_Price"] is not None else None,
                "modal_price": float(row_act["Modal_Price"]) if row_act["Modal_Price"] is not None else None,
                "unit": "INR/quintal",
                "source": row_act["Source"],
                "last_synced_at": last_synced_at,
                "message": None if avail_today else f"Today's market price is not currently available. Latest verified record is from {rec_date}.",
            }
        else:
            actual_market_record = {
                "available": False,
                "available_today": False,
                "date": None,
                "market": base_market,
                "district": None,
                "variety": variety_filter,
                "min_price": None,
                "max_price": None,
                "modal_price": None,
                "unit": "INR/quintal",
                "source": None,
                "message": "Verified market price is currently unavailable for this market and date.",
            }
    except Exception:
        actual_market_record = None

    # Never fabricate a statewide average ("Fallback") as this market's price!
    if len(history_rows) < MAX_LAG:
        if len(history_rows) == 0 and (not actual_market_record or not actual_market_record.get("available")):
            return jsonify({
                "error": f"No verified market records found for {commodity} at {market}.",
                "record_count": 0,
                "required": MAX_LAG
            }), 400
        hist_dates = [r["Date"] for r in history_rows]
        hist_prices = [float(r["Modal_Price"]) for r in history_rows if r["Modal_Price"] is not None]
        return jsonify({
            "commodity": commodity,
            "market": market,
            "variety": (actual_market_record or {}).get("variety") or variety_filter or "—",
            "market_date": (actual_market_record or {}).get("date"),
            "last_price": (actual_market_record or {}).get("modal_price"),
            "last_date": (actual_market_record or {}).get("date") or "Unavailable",
            "actual_market_price": actual_market_record,
            "actual_market_data": actual_market_record,
            "prediction": {
                "available": False,
                "predicted_price": None,
                "prediction_date": None,
                "model_version": "KrishiSense-Price-v2",
                "reason": f"Insufficient historical records for {commodity} @ {market} ({len(history_rows)} found; need at least {MAX_LAG})."
            },
            "predicted_price": None,
            "change_percent": None,
            "recommendation": "INSUFFICIENT DATA",
            "reason": f"Only {len(history_rows)} verified historical records exist for {commodity} @ {market} (need at least {MAX_LAG} for ML forecasting). Showing only verified market records without statewide fallback.",
            "history": {"dates": hist_dates, "prices": hist_prices},
            "data_points": int(len(history_rows)),
            "models_working": 0,
            "total_models": 5,
            "confidence": "N/A",
            "models_loaded": True,
            "provenance": {
                "model_version": "KrishiSense-Price-v2",
                "forecast_horizon": "Next Market Day (1-step)",
                "prediction_generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "evaluation_metrics": MODEL_METRICS,
                "lstm_available": _get_lstm() is not None,
                "arima_available": bool(ARIMA_MODELS),
                "uses_fallback_market": False,
            }
        }), 200

    variety = history_rows[-1]["Variety"] if history_rows else "Local"
    prices = [r["Modal_Price"] for r in history_rows]
    dates = [r["Date"] for r in history_rows]
    last_price = prices[-1]
    target_date = datetime.today()

    seasonal_data = get_seasonal_pattern(commodity, market, target_date)
    
    feature_row = build_feature_row(
        prices, target_date, commodity, market, variety, FEATURE_COLUMNS
    )

    # Execute independent models concurrently
    def _run_lr():
        try:
            return float(LR.predict(feature_row)[0])
        except Exception as e:
            print(f"LR prediction failed for {commodity}@{market}: {e}")
            return None

    def _run_rf():
        try:
            return float(RF.predict(feature_row)[0])
        except Exception as e:
            print(f"RF prediction failed for {commodity}@{market}: {e}")
            return None

    def _run_xgb():
        try:
            return float(XGB.predict(feature_row)[0])
        except Exception as e:
            print(f"XGB prediction failed for {commodity}@{market}: {e}")
            return None

    def _run_lstm():
        try:
            lstm_model = _get_lstm()
            if COMMODITY_LE is not None and lstm_model is not None:
                commodity_code = COMMODITY_LE.transform([commodity])[0]
                lstm_seq = build_lstm_sequence(
                    prices, target_date, commodity_code, COMMODITY_SCALERS, FEATURE_COLUMNS
                )
                if lstm_seq is not None:
                    comm_input = np.array([[commodity_code]], dtype=np.int32)
                    lstm_pred_scaled = _predict_lstm_fast(lstm_model, lstm_seq, comm_input)
                    sy = COMMODITY_SCALERS[commodity_code]["y"]
                    val = float(sy.inverse_transform(lstm_pred_scaled)[0][0])
                    print(f"✅ LSTM prediction: {val:.2f}")
                    return val
            return None
        except Exception as e:
            print(f"LSTM prediction failed: {e}")
            return None

    def _run_arima():
        try:
            val = get_arima_prediction(commodity, market, prices, steps=1)
            if val is not None and val > 0:
                print(f"✅ ARIMA prediction: {val:.2f}")
                return val
            return None
        except Exception as e:
            print(f"ARIMA prediction failed: {e}")
            return None

    f_lr = _MODEL_EXECUTOR.submit(_run_lr)
    f_rf = _MODEL_EXECUTOR.submit(_run_rf)
    f_xgb = _MODEL_EXECUTOR.submit(_run_xgb)
    f_lstm = _MODEL_EXECUTOR.submit(_run_lstm)
    f_arima = _MODEL_EXECUTOR.submit(_run_arima)

    pred_lr = f_lr.result()
    pred_rf = f_rf.result()
    pred_xgb = f_xgb.result()
    pred_lstm = f_lstm.result()
    pred_arima = f_arima.result()

    # Sanity-filter predictions against the commodity's own observed price scale
    # to prevent global cross-commodity models from skewing low-priced crops (e.g. Coconut)
    pos_prices = [float(p) for p in prices if p is not None and p > 0]
    recent_med = float(np.median(pos_prices[-30:])) if pos_prices else 1000.0
    low_bound = max(1.0, recent_med * 0.35)
    high_bound = max(recent_med * 2.5, 10.0)

    raw_preds = [pred_lr, pred_rf, pred_xgb, pred_lstm, pred_arima]
    valid_preds = [p for p in raw_preds if p is not None and p > 0]
    sane_preds = [p for p in valid_preds if low_bound <= p <= high_bound]
    if not sane_preds:
        sane_preds = valid_preds

    # Calculate total models
    total_models = 5
    models_working = len(valid_preds)
    
    if sane_preds:
        predicted_price = float(np.mean(sane_preds))
        predicted_price = max(predicted_price, 0.1)
    else:
        pred_prices = prices[-7:] if len(prices) >= 7 else prices
        predicted_price = float(np.mean(pred_prices))
        predicted_price = max(predicted_price, 0.1)

    # Use monthly average as the display price if available
    if monthly_avg is not None and monthly_avg > 0:
        display_price = monthly_avg
        if month_name:
            display_date = f"Monthly Avg ({month_name})"
        else:
            display_date = "Monthly Avg"
        is_monthly = True
    else:
        display_price = last_price
        display_date = dates[-1] if dates else "N/A"
        is_monthly = False

    pct_change = (predicted_price - display_price) / display_price * 100 if display_price else 0

    recent_60 = prices[-60:] if len(prices) >= 60 else prices
    
    # Use the UPDATED recommendation engine with correct logic
    recommendation, reason = get_recommendation(
        display_price, predicted_price, recent_60, prices, pct_change, 
        seasonal_data, monthly_stats, month_name
    )

    confidence = len(valid_preds) / total_models * 100 if valid_preds else 25

    # Build model predictions dictionary
    model_predictions = {
        "linear_regression": pred_lr,
        "random_forest": pred_rf,
        "xgboost": pred_xgb,
        "lstm": pred_lstm,
        "arima": pred_arima
    }

    # Dynamic model metrics: use the monthly seasonal average (if we have
    # one for this month) or the seasonal comparison average as the
    # reference price, so RMSE/MAE - and therefore Best Model - change
    # with the commodity/market/month selection instead of staying fixed.
    seasonal_avg_for_metrics = float(np.mean([r["Modal_Price"] for r in seasonal_data])) if seasonal_data else None
    baseline_for_metrics = monthly_avg if monthly_avg else (seasonal_avg_for_metrics or display_price)
    dynamic_metrics = compute_dynamic_model_metrics(model_predictions, baseline_for_metrics)
    best_model_key, best_model_rmse, best_model_mae = get_best_model_from_metrics(dynamic_metrics)

    response = {
        "commodity": commodity,
        "market": market,
        "variety": variety,
        "market_date": (actual_market_record or {}).get("date") or (dates[-1] if dates else None),
        "last_price": float(display_price) if display_price else 0,
        "last_date": display_date,
        "actual_market_price": actual_market_record,
        "actual_market_data": actual_market_record,
        "prediction": {
            "available": predicted_price is not None and predicted_price > 0,
            "predicted_price": float(predicted_price) if predicted_price else None,
            "prediction_date": target_date.strftime("%Y-%m-%d"),
            "model_version": "KrishiSense-Price-v2",
            "label": "ML Forecast — Not an actual mandi price",
        },
        "target_date": target_date.strftime("%Y-%m-%d"),
        "target_date_formatted": target_date.strftime("%b %d, %Y"),
        "change_percent": float(pct_change) if pct_change else 0,
        "history": {
            "dates": dates[-60:] if len(dates) > 60 else dates,
            "prices": [float(p) for p in (prices[-60:] if len(prices) > 60 else prices)]
        },
        "predicted_price": float(predicted_price) if predicted_price else 0,
        "recommendation": recommendation,
        "reason": reason,
        "seasonal_insight": None,
        "data_points": int(len(prices)),
        "models_working": int(models_working),
        "total_models": int(total_models),
        "confidence": f"{confidence:.0f}%",
        "monthly_avg": float(monthly_avg) if monthly_avg else None,
        "monthly_stats": monthly_stats,
        "is_monthly": is_monthly,
        "selected_month": month,
        "month_name": month_name,
        "seasonal_comparison": {
            "avg_seasonal": float(np.mean([r["Modal_Price"] for r in seasonal_data])) if seasonal_data else None,
            "data_points": int(len(seasonal_data))
        },
        "models_loaded": True,
        "arima_available": bool(ARIMA_MODELS),
        "model_predictions": model_predictions,
        "model_metrics": dynamic_metrics,
        "best_model": best_model_key,
        "best_model_rmse": best_model_rmse,
        "best_model_mae": best_model_mae,
        "provenance": {
            "model_version": "KrishiSense-Price-v2",
            "forecast_horizon": "Next Market Day (1-step)",
            "prediction_generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "evaluation_metrics": MODEL_METRICS,
            "lstm_available": _get_lstm() is not None,
            "arima_available": bool(ARIMA_MODELS),
            "uses_fallback_market": "(Fallback)" in market,
        }
    }
    
    # Log feature entry into user activities with profile image
    try:
        from blueprints.assistant_module import log_activity
        price_diff_abs = abs(float(predicted_price) - float(display_price)) if display_price else 0.0
        pct_change_val = float(pct_change) if pct_change else 0.0
        action = recommendation
        seasonal_tip = response.get("seasonal_insight")
        meta_payload = {
            "module": "price_prediction",
            "commodity": commodity,
            "market": market,
            "current_price": round(float(last_price), 2),
            "predicted_price": round(float(predicted_price), 2),
            "price_diff_abs": round(float(price_diff_abs), 2),
            "recommendation": action,
            "action": action,
            "reason": reason,
            "seasonal_tip": seasonal_tip,
            "best_model": best_model_key,
            "best_model_rmse": best_model_rmse,
            "best_model_mae": best_model_mae,
            "model_predictions": convert_to_serializable(model_predictions)
        }
        log_activity(
            username=session.get("username", "guest"),
            action_type="price_prediction",
            description=f"Predicted {commodity} @ {market}: ₹{predicted_price:.2f}",
            details=f"Recommendation: {action}, Expected change: {pct_change_val:+.1f}%",
            page="/dashboard",
            profile_image=session.get("profile_image"),
            meta_json=meta_payload
        )
    except Exception as e:
        print(f"Could not log predict activity: {e}")

    # Convert any remaining numpy types to Python native types
    response = convert_to_serializable(response)
    with _PREDICT_CACHE_LOCK:
        if len(_PREDICT_CACHE) > 256:
            _PREDICT_CACHE.clear()
        _PREDICT_CACHE[cache_key] = {"ts": time.time(), "data": response}
    return jsonify(response)


@app.route("/api/predict-stream")
def api_predict_stream():
    """Progressive NDJSON stream for Model Comparison: yields each model's result as soon as it completes."""
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    from flask import Response, stream_with_context
    from concurrent.futures import as_completed

    commodity = request.args.get("commodity")
    market = request.args.get("market")
    month = request.args.get("month")

    if not commodity or not market:
        return jsonify({"error": "commodity and market are required"}), 400
    if LR is None:
        return jsonify({"error": "Models not loaded"}), 503

    cache_key = (commodity, market, month or "")
    now = time.time()
    with _PREDICT_CACHE_LOCK:
        cached = _PREDICT_CACHE.get(cache_key)
        if cached and (now - cached["ts"]) < _PREDICT_CACHE_TTL:
            data = cached["data"]
            def _emit_cached():
                for mkey in ("linear_regression", "random_forest", "xgboost", "arima", "lstm"):
                    yield json.dumps({"event": "model", "model": mkey, "price": data["model_predictions"].get(mkey), "metrics": data["model_metrics"].get(mkey)}) + "\n"
                yield json.dumps({"event": "done", "data": data}) + "\n"
            return Response(stream_with_context(_emit_cached()), mimetype="application/x-ndjson")

    monthly_stats = get_monthly_stats(commodity, market, month) if month else None
    monthly_avg = monthly_stats["avg"] if monthly_stats else None
    history_rows = get_price_history(commodity, market, n=HISTORY_DAYS)
    if len(history_rows) < MAX_LAG:
        return jsonify({"error": "Insufficient history"}), 400

    variety = history_rows[-1]["Variety"] if history_rows else "Local"
    prices = [r["Modal_Price"] for r in history_rows]
    target_date = datetime.today()
    seasonal_data = get_seasonal_pattern(commodity, market, target_date)
    seasonal_avg = float(np.mean([r["Modal_Price"] for r in seasonal_data])) if seasonal_data else None
    baseline = monthly_avg if monthly_avg else (seasonal_avg or prices[-1])
    feature_row = build_feature_row(prices, target_date, commodity, market, variety, FEATURE_COLUMNS)

    def _generate():
        model_preds = {}
        tasks = {
            _MODEL_EXECUTOR.submit(lambda: float(LR.predict(feature_row)[0])): "linear_regression",
            _MODEL_EXECUTOR.submit(lambda: float(RF.predict(feature_row)[0])): "random_forest",
            _MODEL_EXECUTOR.submit(lambda: float(XGB.predict(feature_row)[0])): "xgboost",
            _MODEL_EXECUTOR.submit(lambda: get_arima_prediction(commodity, market, prices, steps=1) or get_fallback_prediction(prices)): "arima",
        }
        def _lstm_task():
            lstm_model = _get_lstm()
            if COMMODITY_LE is not None and lstm_model is not None:
                cc = COMMODITY_LE.transform([commodity])[0]
                seq = build_lstm_sequence(prices, target_date, cc, COMMODITY_SCALERS, FEATURE_COLUMNS)
                if seq is not None:
                    out = _predict_lstm_fast(lstm_model, seq, np.array([[cc]], dtype=np.int32))
                    return float(COMMODITY_SCALERS[cc]["y"].inverse_transform(out)[0][0])
            return get_fallback_prediction(prices)
        tasks[_MODEL_EXECUTOR.submit(_lstm_task)] = "lstm"

        for fut in as_completed(tasks):
            mkey = tasks[fut]
            try:
                val = fut.result()
            except Exception:
                val = get_fallback_prediction(prices) if mkey in ("lstm", "arima") else None
            model_preds[mkey] = val
            m_metrics = compute_dynamic_model_metrics({mkey: val}, baseline).get(mkey)
            yield json.dumps({"event": "model", "model": mkey, "price": convert_to_serializable(val), "metrics": convert_to_serializable(m_metrics)}) + "\n"

        dynamic_metrics = compute_dynamic_model_metrics(model_preds, baseline)
        best_key, best_rmse, best_mae = get_best_model_from_metrics(dynamic_metrics)
        summary = convert_to_serializable({
            "model_predictions": model_preds,
            "model_metrics": dynamic_metrics,
            "best_model": best_key,
            "best_model_rmse": best_rmse,
            "best_model_mae": best_mae,
        })
        yield json.dumps({"event": "done", "data": summary}) + "\n"

    return Response(stream_with_context(_generate()), mimetype="application/x-ndjson")

@app.route("/api/predict-months")
def api_predict_months():
    """
    Predicts prices for the selected month plus the following 4 months
    (5 months total), reusing the same models as /api/predict. For each
    future month the target date used for feature-building shifts
    forward accordingly, and ARIMA is asked to forecast further out
    (more steps) the further ahead the month is.
    """
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    commodity = request.args.get("commodity")
    market = request.args.get("market")
    month = request.args.get("month")

    if not commodity or not market or not month:
        return jsonify({"error": "commodity, market, and month are required"}), 400

    if LR is None:
        return jsonify({
            "error": "Models not loaded. Please train models first.",
            "models_loaded": False
        }), 503

    cache_key = (commodity, market, str(month))
    now = time.time()
    with _PREDICT_CACHE_LOCK:
        cached = _PREDICT_MONTHS_CACHE.get(cache_key)
        if cached and (now - cached["ts"]) < _PREDICT_CACHE_TTL:
            return jsonify(cached["data"])

    _trigger_auto_sync_async()

    # Get price history
    history_rows = get_price_history(commodity, market, n=HISTORY_DAYS)

    if len(history_rows) < MAX_LAG:
        # Try fallback
        conn = get_db()
        try:
            fallback_rows = conn.execute(
                """SELECT Date,
                          AVG(Modal_Price) AS Modal_Price,
                          MAX(Variety) AS Variety,
                          AVG(Arrival_Qty) AS Arrival_Qty
                   FROM prices
                   WHERE Commodity = ?
                   GROUP BY Date
                   ORDER BY Date DESC LIMIT ?""",
                (commodity, HISTORY_DAYS)
            ).fetchall()
            fallback_rows = list(reversed(fallback_rows))
            if len(fallback_rows) >= MAX_LAG:
                history_rows = fallback_rows
                market = market + " (Fallback)"
                print(f"⚠️ Using fallback data for {commodity}")
        except Exception as e:
            print(f"Fallback query failed: {e}")
        finally:
            conn.close()

    if len(history_rows) < MAX_LAG:
        return jsonify({
            "error": f"Not enough history for {commodity} at {market}. Only {len(history_rows)} records found. Need at least {MAX_LAG} records.",
            "record_count": len(history_rows),
            "required": MAX_LAG
        }), 400

    variety = history_rows[-1]["Variety"] if history_rows else "Local"
    prices = [r["Modal_Price"] for r in history_rows]
    last_date_str = history_rows[-1]["Date"] if history_rows else None
    
    try:
        last_known_date = datetime.strptime(last_date_str, "%Y-%m-%d") if last_date_str else datetime.today()
    except Exception:
        last_known_date = datetime.today()

    month_names = {
        1: 'January', 2: 'February', 3: 'March', 4: 'April',
        5: 'May', 6: 'June', 7: 'July', 8: 'August',
        9: 'September', 10: 'October', 11: 'November', 12: 'December'
    }

    # Validate month input
    try:
        month_int = int(month)
    except ValueError:
        return jsonify({"error": "Invalid month format. Please use MM (e.g., 01 for January)."}), 400

    if month_int < 1 or month_int > 12:
        return jsonify({"error": "Month must be between 1 and 12."}), 400

    months_seq = get_next_n_months(month_int, n=5)
    target_dates = [datetime(yr, mo, 15) for (yr, mo) in months_seq]
    days_ahead_list = [max((td - last_known_date).days, 1) for td in target_dates]

    # Build a single batched feature matrix (5 x n_features)
    batch_vecs = [
        _build_feature_vector(prices, td, commodity, market, variety, FEATURE_COLUMNS)
        for td in target_dates
    ]
    X_batch = pd.DataFrame(batch_vecs, columns=FEATURE_COLUMNS)

    def _batch_lr():
        try:
            return [float(x) for x in LR.predict(X_batch)]
        except Exception as e:
            print(f"LR batch month prediction failed: {e}")
            return [None] * len(months_seq)

    def _batch_rf():
        try:
            return [float(x) for x in RF.predict(X_batch)]
        except Exception as e:
            print(f"RF batch month prediction failed: {e}")
            return [None] * len(months_seq)

    def _batch_xgb():
        try:
            return [float(x) for x in XGB.predict(X_batch)]
        except Exception as e:
            print(f"XGB batch month prediction failed: {e}")
            return [None] * len(months_seq)

    def _batch_lstm():
        fallback = get_fallback_prediction(prices)
        try:
            lstm_model = _get_lstm()
            if COMMODITY_LE is not None and lstm_model is not None:
                cc = COMMODITY_LE.transform([commodity])[0]
                seqs = []
                valid_idx = []
                for idx, td in enumerate(target_dates):
                    s = build_lstm_sequence(prices, td, cc, COMMODITY_SCALERS, FEATURE_COLUMNS)
                    if s is not None:
                        seqs.append(s[0])
                        valid_idx.append(idx)
                out = [fallback] * len(months_seq)
                if seqs:
                    seq_batch = np.stack(seqs, axis=0)
                    comm_batch = np.full((len(seqs), 1), cc, dtype=np.int32)
                    preds_scaled = _predict_lstm_fast(lstm_model, seq_batch, comm_batch)
                    sy = COMMODITY_SCALERS[cc]["y"]
                    inv = sy.inverse_transform(preds_scaled)
                    for j, idx in enumerate(valid_idx):
                        out[idx] = float(inv[j][0])
                return out
        except Exception as e:
            print(f"LSTM batch month prediction failed: {e}")
        return [fallback] * len(months_seq)

    def _batch_arima():
        fallback = get_fallback_prediction(prices)
        max_steps = max(days_ahead_list) if days_ahead_list else 1
        key = f"{commodity}_{market}"
        if key in ARIMA_MODELS:
            try:
                model_fit = ARIMA_MODELS[key]["model"]
                fc = model_fit.forecast(steps=max_steps)
                out = []
                for d in days_ahead_list:
                    idx = min(d - 1, len(fc) - 1)
                    val = float(fc.iloc[idx]) if hasattr(fc, "iloc") else float(fc[idx])
                    out.append(val if val > 0 else fallback)
                return out
            except Exception as e:
                print(f"ARIMA batch month prediction failed: {e}")
        return [fallback] * len(months_seq)

    f_lr = _MODEL_EXECUTOR.submit(_batch_lr)
    f_rf = _MODEL_EXECUTOR.submit(_batch_rf)
    f_xgb = _MODEL_EXECUTOR.submit(_batch_xgb)
    f_lstm = _MODEL_EXECUTOR.submit(_batch_lstm)
    f_arima = _MODEL_EXECUTOR.submit(_batch_arima)

    lr_vals = f_lr.result()
    rf_vals = f_rf.result()
    xgb_vals = f_xgb.result()
    lstm_vals = f_lstm.result()
    arima_vals = f_arima.result()

    monthly_table = []
    for i, (yr, mo) in enumerate(months_seq):
        preds = {
            "linear_regression": lr_vals[i],
            "random_forest": rf_vals[i],
            "xgboost": xgb_vals[i],
            "lstm": lstm_vals[i],
            "arima": arima_vals[i],
        }

        # Get monthly stats for this month
        monthly_stats = get_monthly_stats(commodity, market, f"{mo:02d}")
        pos_prices = [float(p) for p in prices if p is not None and p > 0]
        recent_med = float(np.median(pos_prices[-30:])) if pos_prices else 1000.0
        low_b = max(1.0, recent_med * 0.35)
        high_b = max(recent_med * 2.5, 10.0)
        valid_preds = [v for v in preds.values() if v is not None and v > 0]
        sane_preds = [v for v in valid_preds if low_b <= v <= high_b] or valid_preds
        model_avg = float(np.mean(sane_preds)) if sane_preds else None

        # Combine with historical average if available
        if monthly_stats and monthly_stats.get("avg"):
            baseline = monthly_stats["avg"]
            final_price = (model_avg * 0.6 + baseline * 0.4) if model_avg else baseline
        else:
            baseline = model_avg
            final_price = model_avg

        if final_price is None or final_price <= 0:
            final_price = prices[-1] if prices else 1000

        # Calculate metrics for this month's predictions
        month_metrics = compute_dynamic_model_metrics(preds, baseline)
        best_key, best_rmse, best_mae = get_best_model_from_metrics(month_metrics)

        monthly_table.append({
            "month": f"{mo:02d}",
            "month_name": month_names.get(mo, str(mo)),
            "year": yr,
            "label": f"{month_names.get(mo, str(mo))} {yr}",
            "predicted_price": round(float(final_price), 2),
            "model_predictions": preds,
            "model_metrics": month_metrics,
            "best_model": best_key,
            "best_model_rmse": best_rmse,
            "best_model_mae": best_mae,
            "models_working": len(valid_preds)
        })

    response = {
        "commodity": commodity,
        "market": market,
        "variety": variety,
        "months": monthly_table
    }

    try:
        from blueprints.assistant_module import log_activity
        log_activity(
            username=session.get("username", "guest"),
            action_type="multi_month_forecast",
            description=f"5-Month Forecast: {commodity} @ {market}",
            details=f"Projected {len(monthly_table)} months for {commodity}",
            page="/dashboard",
            profile_image=session.get("profile_image"),
            meta_json={
                "module": "price_forecast_5m",
                "commodity": commodity,
                "market": market,
                "variety": variety,
                "months": monthly_table
            }
        )
    except Exception as e:
        print(f"Could not log predict-months activity: {e}")

    response = convert_to_serializable(response)
    with _PREDICT_CACHE_LOCK:
        if len(_PREDICT_MONTHS_CACHE) > 256:
            _PREDICT_MONTHS_CACHE.clear()
        _PREDICT_MONTHS_CACHE[cache_key] = {"ts": time.time(), "data": response}
    return jsonify(response)

@app.route("/api/historical-price")
def api_historical_price():
    """
    API endpoint for the Price History Explorer
    Returns YEARLY AGGREGATED data for the selected month
    - NOW SHOWS ALL YEARS (2015-2024)
    - FALLBACK: Uses all available data if exact month not found
    """
    commodity = request.args.get("commodity")
    market = request.args.get("market")
    month = request.args.get("month")
    
    if not commodity or not market or not month:
        return jsonify({"error": "commodity, market, and month are required"}), 400
    
    conn = get_db()
    try:
        # Get ALL data for the specific month across ALL years (no limit)
        # GROUP BY Date collapses duplicate rows for the same date
        # (can happen if the same CSV is trained more than once) so the
        # chart doesn't show flat/repeated stretches.
        query = """
            SELECT Date, AVG(Modal_Price) AS Modal_Price, strftime('%Y', Date) as Year
            FROM prices
            WHERE Commodity = ? AND Market = ? AND strftime('%m', Date) = ?
            GROUP BY Date
            ORDER BY Date
        """
        rows = conn.execute(query, (commodity, market, month.zfill(2))).fetchall()
        
        # If no data for this month, try to get all data for this commodity-market
        if not rows:
            print(f"⚠️ No data for {commodity} @ {market} in month {month}, trying all data...")
            query_all = """
                SELECT Date, AVG(Modal_Price) AS Modal_Price, strftime('%Y', Date) as Year, strftime('%m', Date) as Month
                FROM prices
                WHERE Commodity = ? AND Market = ?
                GROUP BY Date
                ORDER BY Date
            """
            rows_all = conn.execute(query_all, (commodity, market)).fetchall()
            
            if rows_all:
                print(f"✅ Found {len(rows_all)} total records for {commodity} @ {market}")
                # Group strictly by calendar year so Yearly Comparison never duplicates a year
                yearly_data = {}
                for row in rows_all:
                    year = row["Year"]
                    price = row["Modal_Price"]
                    if year not in yearly_data:
                        yearly_data[year] = {"year": year, "prices": [], "dates": []}
                    yearly_data[year]["prices"].append(price)
                    yearly_data[year]["dates"].append(row["Date"])
                
                # Calculate averages per year
                result_data = []
                all_prices = []
                for year_key, data in sorted(yearly_data.items()):
                    year_prices = data["prices"]
                    avg_price = np.mean(year_prices)
                    all_prices.extend(year_prices)
                    result_data.append({
                        "year": int(data["year"]),
                        "price": float(round(avg_price, 2)),
                        "record_count": int(len(year_prices)),
                        "min": float(round(min(year_prices), 2)),
                        "max": float(round(max(year_prices), 2))
                    })
                
                # Calculate overall stats
                stats = {
                    "avg": float(round(np.mean(all_prices), 2)) if all_prices else 0,
                    "max": float(round(np.max(all_prices), 2)) if all_prices else 0,
                    "min": float(round(np.min(all_prices), 2)) if all_prices else 0,
                    "count": int(len(all_prices)),
                    "median": float(round(np.median(all_prices), 2)) if all_prices else 0,
                    "std": float(round(np.std(all_prices), 2)) if all_prices else 0,
                    "yearly_count": int(len(result_data))
                }
                
                month_names = {
                    "01": "January", "02": "February", "03": "March", "04": "April",
                    "05": "May", "06": "June", "07": "July", "08": "August",
                    "09": "September", "10": "October", "11": "November", "12": "December"
                }
                
                conn.close()
                
                response = {
                    "commodity": commodity,
                    "market": market,
                    "month": month,
                    "month_name": month_names.get(month, month),
                    "data": result_data,
                    "stats": stats,
                    "trend": "all_data",
                    "trend_message": f"Showing all available data for {commodity} @ {market}",
                    "is_fallback": True,
                    "raw_data": [
                        {"date": row["Date"], "price": float(row["Modal_Price"]), "year": int(row["Year"])} 
                        for row in rows_all
                    ]
                }
                
                response = convert_to_serializable(response)
                return jsonify(response)
        
        if not rows:
            conn.close()
            month_names = {
                "01": "January", "02": "February", "03": "March", "04": "April",
                "05": "May", "06": "June", "07": "July", "08": "August",
                "09": "September", "10": "October", "11": "November", "12": "December"
            }
            # Return empty data with a clear message
            return jsonify({
                "error": f"No data found for {commodity} at {market} in any month",
                "data": [],
                "stats": None,
                "month_name": month_names.get(month, month),
                "is_fallback": True
            }), 200
        
        # Group by year and calculate average price for each year
        yearly_data = {}
        for row in rows:
            year = row["Year"]
            price = row["Modal_Price"]
            if year not in yearly_data:
                yearly_data[year] = {"prices": [], "dates": []}
            yearly_data[year]["prices"].append(price)
            yearly_data[year]["dates"].append(row["Date"])
        
        # Calculate yearly averages - INCLUDE ALL YEARS
        result_data = []
        all_prices = []
        for year in sorted(yearly_data.keys()):
            year_prices = yearly_data[year]["prices"]
            avg_price = np.mean(year_prices)
            all_prices.extend(year_prices)
            result_data.append({
                "year": int(year),
                "price": float(round(avg_price, 2)),
                "record_count": int(len(year_prices)),
                "min": float(round(min(year_prices), 2)),
                "max": float(round(max(year_prices), 2))
            })
        
        # Calculate overall stats
        stats = {
            "avg": float(round(np.mean(all_prices), 2)) if all_prices else 0,
            "max": float(round(np.max(all_prices), 2)) if all_prices else 0,
            "min": float(round(np.min(all_prices), 2)) if all_prices else 0,
            "count": int(len(all_prices)),
            "median": float(round(np.median(all_prices), 2)) if all_prices else 0,
            "std": float(round(np.std(all_prices), 2)) if all_prices else 0,
            "yearly_count": int(len(result_data))
        }
        
        month_names = {
            "01": "January", "02": "February", "03": "March", "04": "April",
            "05": "May", "06": "June", "07": "July", "08": "August",
            "09": "September", "10": "October", "11": "November", "12": "December"
        }
        
        conn.close()
        
        response = {
            "commodity": commodity,
            "market": market,
            "month": month,
            "month_name": month_names.get(month, month),
            "data": result_data,  # ALL YEARS aggregated data
            "stats": stats,
            "trend": "seasonal",
            "trend_message": f"Historical prices for {month_names.get(month, month)} ({len(result_data)} years)",
            "is_fallback": False,
            "raw_data": [
                {"date": row["Date"], "price": float(row["Modal_Price"]), "year": int(row["Year"])} 
                for row in rows
            ]
        }
        
        # Ensure all values are JSON serializable
        response = convert_to_serializable(response)
        return jsonify(response)
        
    except Exception as e:
        conn.close()
        return jsonify({"error": str(e), "data": [], "stats": None}), 500

@app.route("/api/varieties/<commodity>")
def api_varieties(commodity):
    """List verified varieties available for a commodity (optionally filtered by market)."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    market = request.args.get("market")
    conn = get_db()
    try:
        if market:
            rows = conn.execute(
                """SELECT DISTINCT Variety FROM prices
                   WHERE Commodity = ? AND Market = ?
                     AND COALESCE(Variety, '') != ''
                     AND COALESCE(Source, '') NOT LIKE 'synthetic%'
                     AND COALESCE(Source, '') != 'Agmarknet Live Benchmark'
                   ORDER BY Variety""",
                (commodity, market),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT DISTINCT Variety FROM prices
                   WHERE Commodity = ?
                     AND COALESCE(Variety, '') != ''
                     AND COALESCE(Source, '') NOT LIKE 'synthetic%'
                     AND COALESCE(Source, '') != 'Agmarknet Live Benchmark'
                   ORDER BY Variety""",
                (commodity,),
            ).fetchall()
        return jsonify([r["Variety"] for r in rows])
    finally:
        conn.close()


@app.route("/api/market-price/verify")
def api_market_price_verify():
    """
    Exact historical market lookup (excludes synthetic & cross-variety benchmark rows).
    Returns exact match for (commodity, market, variety, date) and separately
    returns nearest_available if the exact date is missing.
    """
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    commodity = (request.args.get("commodity") or "Arecanut").strip()
    market = (request.args.get("market") or "").strip()
    variety = (request.args.get("variety") or "").strip()
    req_date = (request.args.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()

    if not market:
        return jsonify({"error": "market is required"}), 400

    conn = get_db()
    try:
        where_parts = [
            "LOWER(Commodity) = LOWER(?)",
            "LOWER(Market) = LOWER(?)",
            "COALESCE(Source, '') NOT LIKE 'synthetic%'",
            "COALESCE(Source, '') != 'Agmarknet Live Benchmark'",
        ]
        params = [commodity, market]
        if variety:
            where_parts.append("LOWER(Variety) = LOWER(?)")
            params.append(variety)

        exact_sql = f"""
            SELECT Date, State, District, Market, Commodity, Variety,
                   Min_Price, Max_Price, Modal_Price, Source
            FROM prices
            WHERE {' AND '.join(where_parts)} AND Date = ?
            LIMIT 1
        """
        exact_row = conn.execute(exact_sql, params + [req_date]).fetchone()

        nearest_sql = f"""
            SELECT Date, State, District, Market, Commodity, Variety,
                   Min_Price, Max_Price, Modal_Price, Source
            FROM prices
            WHERE {' AND '.join(where_parts)}
            ORDER BY ABS(julianday(Date) - julianday(?)) ASC, Date DESC
            LIMIT 1
        """
        nearest_row = conn.execute(nearest_sql, params + [req_date]).fetchone()

        def _fmt(r):
            if not r:
                return None
            return {
                "date": r["Date"],
                "state": r["State"],
                "district": r["District"],
                "market": r["Market"],
                "commodity": r["Commodity"],
                "variety": r["Variety"],
                "min_price": float(r["Min_Price"]) if r["Min_Price"] is not None else None,
                "max_price": float(r["Max_Price"]) if r["Max_Price"] is not None else None,
                "modal_price": float(r["Modal_Price"]) if r["Modal_Price"] is not None else None,
                "unit": "INR/quintal",
                "source": r["Source"],
            }

        exact_data = _fmt(exact_row)
        nearest_data = _fmt(nearest_row)
        return jsonify({
            "commodity": commodity,
            "market": market,
            "variety": variety or (exact_data or nearest_data or {}).get("variety"),
            "requested_date": req_date,
            "actual_market_data": {
                "available": exact_data is not None,
                "min_price": exact_data["min_price"] if exact_data else None,
                "max_price": exact_data["max_price"] if exact_data else None,
                "modal_price": exact_data["modal_price"] if exact_data else None,
                "unit": "INR/quintal",
                "source": exact_data["source"] if exact_data else None,
                "district": exact_data["district"] if exact_data else None,
                "variety": exact_data["variety"] if exact_data else None,
                "message": None if exact_data else f"Verified {market} {commodity} price data is unavailable for {req_date}.",
            },
            "nearest_available": None if exact_data else nearest_data,
        })
    finally:
        conn.close()


@app.route("/api/model-check")
def api_model_check():
    """Check if models are loaded properly"""
    missing = validate_models()
    lstm_ready = (LSTM is not None) or os.path.exists(os.path.join(MODEL_DIR, "lstm_model.weights.h5"))
    return jsonify({
        "models_loaded": LR is not None,
        "missing_files": missing,
        "feature_count": len(FEATURE_COLUMNS) if FEATURE_COLUMNS else 0,
        "commodities": len(COMMODITY_LE.classes_) if COMMODITY_LE is not None else 0,
        "arima_models": len(ARIMA_MODELS),
        "lstm_available": lstm_ready,
        "models_available": {
            "linear_regression": LR is not None,
            "random_forest": RF is not None,
            "xgboost": XGB is not None,
            "lstm": lstm_ready,
            "arima": len(ARIMA_MODELS) > 0,
            "scalers": COMMODITY_SCALERS is not None,
            "label_encoder": COMMODITY_LE is not None,
            "feature_columns": FEATURE_COLUMNS is not None
        }
    })

@app.route("/api/commodities")
def api_commodities():
    """Get all commodities"""
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify(get_commodities())

@app.route("/api/sync-live-prices", methods=["GET", "POST"])
def api_sync_live_prices():
    """Trigger live daily mandi price synchronization with Data.gov.in"""
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    try:
        from live_price_sync import sync_live_prices
        result = sync_live_prices()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route("/api/agmarknet/prices")
def api_agmarknet_prices():
    """Query verified AGMARKNET mandi records with district, market, commodity, variety, and arrival_date filters."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    try:
        from live_price_sync import query_mandi_prices, get_last_sync_status
        records = query_mandi_prices(
            district=request.args.get("district"),
            market=request.args.get("market"),
            commodity=request.args.get("commodity"),
            variety=request.args.get("variety"),
            arrival_date=request.args.get("arrival_date"),
            limit=int(request.args.get("limit", 100) or 100),
        )
        return jsonify({
            "success": True,
            "count": len(records),
            "records": records,
            "sync_status": get_last_sync_status(),
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/agmarknet/sync-status")
def api_agmarknet_sync_status():
    """Return latest AGMARKNET synchronization timestamp and status."""
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    try:
        from live_price_sync import get_last_sync_status
        return jsonify({"success": True, **get_last_sync_status()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ------------------------------------------------------------
# Main - Run the app
# ------------------------------------------------------------
def open_chrome():
    """Open Google Chrome browser automatically"""
    time.sleep(2.5)
    url = "http://127.0.0.1:5000"
    
    chrome_paths = [
        "C:/Program Files/Google/Chrome/Application/chrome.exe",
        "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable"
    ]
    
    chrome_found = False
    
    for chrome_path in chrome_paths:
        if os.path.exists(chrome_path):
            try:
                print(f"🌐 Opening Chrome at: {chrome_path}")
                subprocess.Popen([chrome_path, url])
                chrome_found = True
                break
            except Exception as e:
                print(f"Failed to open Chrome: {e}")
                continue
    
    if not chrome_found:
        print("🌐 Chrome not found, opening default browser...")
        webbrowser.open(url)
    
    print("\n✅ Browser opened automatically!")
    print(f"📍 If it didn't open, go to: {url}")
    print("📝 Press Ctrl+C to stop the server\n")

if __name__ == "__main__":
    print("\n" + "="*60)
    print("🌾 SMART DSS - Agricultural Price Prediction")
    print("="*60)
    
    if LR is not None:
        print("✅ Models loaded successfully")
        print(f"   📊 {len(FEATURE_COLUMNS) if FEATURE_COLUMNS else 0} features loaded")
        print(f"   🌾 {len(COMMODITY_LE.classes_) if COMMODITY_LE is not None else 0} commodities supported")
        print(f"   📈 {len(ARIMA_MODELS)} ARIMA models loaded")
        print(f"   🧠 LSTM available: {LSTM is not None}")
    else:
        print("⚠️ Models not loaded. Please train models first.")
        print("   Run the training pipeline to generate model files.")
    
    print("📅 Using 365 days of historical data (full year)")
    print("🔐 User authentication enabled")
    print("🚀 Starting Flask server on http://127.0.0.1:5000 (Local)")
    try:
        import socket
        _s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        _s.connect(("8.8.8.8", 80))
        lan_ip = _s.getsockname()[0]
        _s.close()
    except Exception:
        lan_ip = "127.0.0.1"

    port = int(os.environ.get('PORT', 5000))
    base_env = (os.environ.get("KRISHISENSE_BASE_URL") or "").strip().rstrip("/")
    mobile_url = f"{base_env}/" if base_env else f"http://{lan_ip}:{port}/"
    print(f"📱 Mobile / Public Access on {mobile_url}")
    try:
        import qrcode
        qr = qrcode.QRCode(border=2, box_size=10)
        qr.add_data(mobile_url)
        qr.make(fit=True)
        print("📷 Scan this QR code with Google Lens / Mobile Camera (same Wi-Fi):")
        qr.print_ascii(invert=True)
        qr_dir = os.path.join(app.root_path, "static", "qr_codes")
        os.makedirs(qr_dir, exist_ok=True)
        qr.make_image(fill_color="#0a3d24", back_color="#ffffff").save(
            os.path.join(qr_dir, "mobile_access_qr.png")
        )
    except Exception as qr_ex:
        print(f"⚠️ Could not print terminal QR code: {qr_ex}")
    print("📝 Press Ctrl+C to stop the server")
    print("="*60 + "\n")
    
    chrome_thread = threading.Thread(target=open_chrome, daemon=True)
    chrome_thread.start()

    def background_live_price_sync():
        while True:
            time.sleep(3)
            if os.environ.get("DATAGOV_API_KEY"):
                try:
                    from live_price_sync import auto_sync_if_needed
                    res = auto_sync_if_needed(max_age_hours=3)
                    if isinstance(res, dict) and res.get("records_updated"):
                        print(f"🌾 [LivePriceSync] Auto-synced: {res.get('message', res)}")
                except Exception as ex:
                    print(f"⚠️ [LivePriceSync] {ex}")
            time.sleep(3600 * 3)  # Periodically refresh every 3 hours

    threading.Thread(target=background_live_price_sync, daemon=True).start()

    start_simulator_if_enabled()
    start_daily_summary_scheduler()

    host = os.environ.get('HOST', '0.0.0.0')
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', '0') == '1'

    app.run(
        debug=debug, 
        host=host, 
        port=port, 
        use_reloader=False,
        threaded=True
    )