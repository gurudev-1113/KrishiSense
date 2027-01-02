"""
Isolated test fixture helper for KrishiSense QA suite.
- Clears DATABASE_URL so tests never touch Supabase production data.
- Creates isolated temporary SQLite databases (users.db, telemetry.db, prices.db)
  in qa_tests/fixtures/ or tempfile so real .db files are never modified.
"""
import os
import shutil
import sqlite3
import tempfile

# Force offline isolated mode before importing app modules
os.environ["DATABASE_URL"] = ""
os.environ["KRISHISENSE_HARDWARE_MODE"] = "waiting"
os.environ["KRISHISENSE_SIMULATE"] = "0"
os.environ["GEMINI_API_KEY"] = ""
os.environ["DATAGOV_API_KEY"] = ""
os.environ["FLASK_DEBUG"] = "0"

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def create_isolated_env():
    """Create a temporary directory with isolated copies/schemas of the SQLite DBs."""
    tmp = tempfile.mkdtemp(prefix="krishi_qa_")
    users_db = os.path.join(tmp, "users.db")
    telemetry_db = os.path.join(tmp, "telemetry.db")
    prices_db = os.path.join(tmp, "prices.db")

    # Copy prices.db & cibrc_pesticides.db (read-only lookup data) into temp
    src_prices = os.path.join(ROOT_DIR, "prices.db")
    if os.path.exists(src_prices):
        shutil.copy2(src_prices, prices_db)
    else:
        sqlite3.connect(prices_db).close()

    # Create clean empty users.db and telemetry.db schemas
    uconn = sqlite3.connect(users_db)
    uconn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            email TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP,
            profile_image TEXT
        )
    """)
    uconn.execute("""
        CREATE TABLE IF NOT EXISTS user_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            action_type TEXT NOT NULL,
            description TEXT NOT NULL,
            details TEXT,
            page TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            profile_image TEXT,
            meta_json TEXT
        )
    """)
    uconn.commit()
    uconn.close()

    tconn = sqlite3.connect(telemetry_db)
    tconn.executescript("""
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
    """)
    tconn.commit()
    tconn.close()

    return tmp, users_db, telemetry_db, prices_db


def patch_app_dbs(tmp, users_db, telemetry_db, prices_db):
    """Point all app modules at the isolated temp databases."""
    os.environ["AGRISTORE_TEST_SQLITE_PATH"] = os.path.join(os.path.dirname(users_db), "agristore_isolated.db")
    os.environ.setdefault("KRISHISENSE_ADMIN_USER", "admin123")
    os.environ.setdefault("KRISHISENSE_ADMIN_PASSWORD", "admin123")
    import app as krishi_app
    import client_dashboard
    import blueprints.telemetry_module as tm
    import blueprints.assistant_module as am

    krishi_app.DB_PATH = prices_db
    krishi_app.USER_DB_PATH = users_db
    client_dashboard.USER_DB_PATH = users_db
    client_dashboard.TELEMETRY_DB = telemetry_db
    client_dashboard.PRICES_DB = prices_db
    tm.TELEMETRY_DB = telemetry_db
    am.USER_DB_PATH = users_db
    am.TELEMETRY_DB = telemetry_db
    am.PRICES_DB = prices_db

    # Ensure uploads don't pollute repo if possible
    krishi_app.app.config["TESTING"] = True
    return krishi_app.app
