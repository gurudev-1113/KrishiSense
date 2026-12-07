"""
Safe, read-only migration of KrishiSense local SQLite databases to Supabase (PostgreSQL).
- Reads local .db files in read-only mode (never modifies or erases local data).
- Creates tables/indexes in Supabase if they do not exist.
- Batch-inserts rows with ON CONFLICT DO NOTHING so re-runs are safe and idempotent.
- Resets PostgreSQL SERIAL sequences and verifies row counts.
"""
import os
import sqlite3
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import execute_values

load_dotenv()


def _normalize_db_url(url: str) -> str:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "sslmode" not in qs:
        qs["sslmode"] = ["require"]
    new_query = urlencode(qs, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS prices (
    "Date" TEXT,
    "State" TEXT,
    "District" TEXT,
    "Market" TEXT,
    "Commodity" TEXT,
    "Variety" TEXT,
    "Arrival_Qty" INTEGER,
    "Rainfall_mm" DOUBLE PRECISION,
    "Month" INTEGER,
    "Festival_Flag" INTEGER,
    "Min_Price" INTEGER,
    "Max_Price" INTEGER,
    "Modal_Price" INTEGER,
    "Source" TEXT,
    "Month_Name" TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uidx_commodity_market_date
    ON prices("Commodity", "Market", "Date");
CREATE INDEX IF NOT EXISTS idx_prices_date ON prices("Date");
CREATE INDEX IF NOT EXISTS idx_prices_comm_mkt ON prices("Commodity", "Market");

CREATE TABLE IF NOT EXISTS readings (
    id SERIAL PRIMARY KEY,
    device_id TEXT,
    ts TEXT,
    moisture_pct DOUBLE PRECISION,
    air_temp_c DOUBLE PRECISION,
    humidity_pct DOUBLE PRECISION,
    soil_temp_c DOUBLE PRECISION,
    ph DOUBLE PRECISION,
    quarantined INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings(ts DESC);

CREATE TABLE IF NOT EXISTS alerts (
    id SERIAL PRIMARY KEY,
    ts_raised TEXT,
    ts_cleared TEXT,
    rule_key TEXT,
    severity TEXT,
    message TEXT,
    acknowledged INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts_raised DESC);

CREATE TABLE IF NOT EXISTS disease_scans (
    id SERIAL PRIMARY KEY,
    ts TEXT,
    image_path TEXT,
    predicted_class TEXT,
    confidence DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS devices (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE,
    token_hash TEXT,
    last_seen TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    email TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP,
    profile_image TEXT
);

CREATE TABLE IF NOT EXISTS user_activities (
    id SERIAL PRIMARY KEY,
    username TEXT NOT NULL,
    action_type TEXT NOT NULL,
    description TEXT NOT NULL,
    details TEXT,
    page TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    profile_image TEXT,
    meta_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_activities_user ON user_activities(username, created_at DESC);

CREATE TABLE IF NOT EXISTS cibrc_products (
    id SERIAL PRIMARY KEY,
    crop TEXT NOT NULL,
    disease_keywords TEXT NOT NULL,
    disease_label TEXT NOT NULL,
    formulation TEXT NOT NULL,
    product_type TEXT NOT NULL,
    dosage TEXT NOT NULL,
    waiting_period_days INTEGER NOT NULL DEFAULT 0,
    cibrc_status TEXT NOT NULL,
    safety_note TEXT NOT NULL,
    source_url TEXT NOT NULL
);
"""


def _open_sqlite_ro(path: str) -> sqlite3.Connection:
    abs_path = os.path.abspath(path).replace("\\", "/")
    return sqlite3.connect(f"file:{abs_path}?mode=ro", uri=True)


def _copy_table(
    pg_cur,
    sqlite_path: str,
    table: str,
    columns: list[str],
    conflict_clause: str,
    quoted_cols: bool = False,
):
    if not os.path.exists(sqlite_path):
        print(f"  [skip] {sqlite_path} not found")
        return 0, 0

    sconn = _open_sqlite_ro(sqlite_path)
    try:
        cols_sql = ", ".join(f'"{c}"' for c in columns)
        rows = sconn.execute(f"SELECT {cols_sql} FROM {table}").fetchall()
    finally:
        sconn.close()

    if rows:
        pg_cols = ", ".join(f'"{c}"' if quoted_cols else c for c in columns)
        sql = f"INSERT INTO {table} ({pg_cols}) VALUES %s {conflict_clause}"
        execute_values(pg_cur, sql, rows, page_size=500)

    pg_cur.execute(f"SELECT COUNT(*) FROM {table}")
    pg_count = pg_cur.fetchone()[0]
    return len(rows), pg_count


def main():
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise SystemExit("DATABASE_URL is not set in .env")

    pg_conn = psycopg2.connect(_normalize_db_url(db_url))
    pg_conn.autocommit = False
    try:
        with pg_conn.cursor() as cur:
            print("Creating schema in Supabase...")
            cur.execute(SCHEMA_SQL)
            pg_conn.commit()

            jobs = [
                ("prices.db", "prices",
                 ["Date", "State", "District", "Market", "Commodity", "Variety",
                  "Arrival_Qty", "Rainfall_mm", "Month", "Festival_Flag",
                  "Min_Price", "Max_Price", "Modal_Price", "Source", "Month_Name"],
                 'ON CONFLICT ("Commodity", "Market", "Date") DO NOTHING', True),
                ("telemetry.db", "readings",
                 ["id", "device_id", "ts", "moisture_pct", "air_temp_c",
                  "humidity_pct", "soil_temp_c", "ph", "quarantined"],
                 "ON CONFLICT (id) DO NOTHING", False),
                ("telemetry.db", "alerts",
                 ["id", "ts_raised", "ts_cleared", "rule_key", "severity",
                  "message", "acknowledged"],
                 "ON CONFLICT (id) DO NOTHING", False),
                ("telemetry.db", "disease_scans",
                 ["id", "ts", "image_path", "predicted_class", "confidence"],
                 "ON CONFLICT (id) DO NOTHING", False),
                ("telemetry.db", "devices",
                 ["id", "name", "token_hash", "last_seen"],
                 "ON CONFLICT (id) DO NOTHING", False),
                ("users.db", "users",
                 ["id", "username", "password", "email", "created_at",
                  "last_login", "profile_image"],
                 "ON CONFLICT (id) DO NOTHING", False),
                ("users.db", "user_activities",
                 ["id", "username", "action_type", "description", "details",
                  "page", "created_at", "profile_image", "meta_json"],
                 "ON CONFLICT (id) DO NOTHING", False),
                (os.path.join("data", "cibrc_pesticides.db"), "cibrc_products",
                 ["id", "crop", "disease_keywords", "disease_label", "formulation",
                  "product_type", "dosage", "waiting_period_days", "cibrc_status",
                  "safety_note", "source_url"],
                 "ON CONFLICT (id) DO NOTHING", False),
            ]

            for db_file, table, cols, conflict, quoted in jobs:
                src_n, dst_n = _copy_table(cur, db_file, table, cols, conflict, quoted)
                print(f"  {table:18s} | local={src_n:6d} | supabase={dst_n:6d}")

            for seq_table in [
                "readings", "alerts", "disease_scans", "devices",
                "users", "user_activities", "cibrc_products"
            ]:
                cur.execute(
                    f"SELECT setval(pg_get_serial_sequence('{seq_table}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {seq_table}), 1), true)"
                )

            pg_conn.commit()
            print("Migration completed successfully. Local .db files were NOT modified.")
    finally:
        pg_conn.close()


if __name__ == "__main__":
    main()
