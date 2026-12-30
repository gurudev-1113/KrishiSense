"""
Unified database connection layer for KrishiSense.
- When DATABASE_URL is set (e.g. Supabase PostgreSQL), uses a threaded psycopg2
  connection pool and translates SQLite-style queries (?, PRAGMA, strftime,
  DATE('now'), INSERT OR IGNORE, etc.) transparently.
- When DATABASE_URL is not set, falls back to local SQLite3 files.
"""
import os
import re
import sqlite3
import threading
import time
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import psycopg2
    from psycopg2 import pool as pg_pool
    from psycopg2.extras import RealDictCursor
    HAS_PSYCOPG2 = True
    IntegrityError = (sqlite3.IntegrityError, psycopg2.IntegrityError)
except ImportError:
    psycopg2 = None
    pg_pool = None
    RealDictCursor = None
    HAS_PSYCOPG2 = False
    IntegrityError = sqlite3.IntegrityError

_POOL = None
_POOL_MAX = 20
_POOL_SEM = threading.BoundedSemaphore(_POOL_MAX)
_POOL_LOCK = threading.Lock()
_PG_COOLDOWN_UNTIL = 0.0

_PRICES_COLS = {
    "Date", "State", "District", "Market", "Commodity", "Variety",
    "Arrival_Qty", "Rainfall_mm", "Month", "Festival_Flag",
    "Min_Price", "Max_Price", "Modal_Price", "Source", "Month_Name",
}


def _normalize_db_url(url: str) -> str:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "sslmode" not in qs:
        qs["sslmode"] = ["require"]
    return urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))


def is_postgres_enabled() -> bool:
    return bool(os.environ.get("DATABASE_URL") and HAS_PSYCOPG2)


def _get_pool():
    global _POOL
    if _POOL is None:
        with _POOL_LOCK:
            if _POOL is None:
                dsn = _normalize_db_url(os.environ["DATABASE_URL"])
                _POOL = pg_pool.ThreadedConnectionPool(1, _POOL_MAX, dsn, connect_timeout=3)
    return _POOL


class _CompatRow:
    """Row matching sqlite3.Row: supports row['col'], row.get('col'), row[0], value unpacking, and dict(row)."""

    def __init__(self, mapping):
        self._data = dict(mapping)
        self._keys = list(self._data.keys())
        self._values = list(self._data.values())
        self._lower_map = {k.lower(): v for k, v in self._data.items()}

    def __getitem__(self, key):
        if isinstance(key, (int, slice)):
            return self._values[key]
        if key in self._data:
            return self._data[key]
        kl = key.lower()
        if kl in self._lower_map:
            return self._lower_map[kl]
        raise KeyError(key)

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def __contains__(self, key):
        return key in self._data or (isinstance(key, str) and key.lower() in self._lower_map)

    def keys(self):
        return self._keys

    def values(self):
        return self._values

    def items(self):
        return self._data.items()

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __repr__(self):
        return repr(self._data)


def _replace_qmarks(sql: str) -> str:
    """Replace ? placeholders with %s outside single/double-quoted literals."""
    out = []
    in_single = False
    in_double = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'" and not in_double:
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
            out.append(ch)
        elif ch == "?" and not in_single and not in_double:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _quote_prices_cols(sql: str) -> str:
    """Quote mixed-case prices columns outside string literals & double quotes."""
    if not re.search(r"\bprices\b", sql, re.IGNORECASE):
        return sql
    pattern = re.compile(r"('(?:''|[^'])*'|\"[^\"]*\"|\b(?:" + "|".join(_PRICES_COLS) + r")\b)")

    def _sub(m):
        tok = m.group(0)
        if tok.startswith("'") or tok.startswith('"'):
            return tok
        if tok in _PRICES_COLS:
            return f'"{tok}"'
        return tok

    return pattern.sub(_sub, sql)


def _translate_sql(sql: str) -> str:
    s = sql.strip()

    # PRAGMA table_info(table) -> information_schema query where col[1] is column_name
    m_pragma = re.match(r"^PRAGMA\s+table_info\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)\s*;?$", s, re.IGNORECASE)
    if m_pragma:
        tbl = m_pragma.group(1).lower()
        return (
            "SELECT ordinal_position - 1 AS cid, column_name AS name, data_type AS type, "
            "0 AS notnull, column_default AS dflt_value, 0 AS pk "
            f"FROM information_schema.columns WHERE table_schema = 'public' AND table_name = '{tbl}' "
            "ORDER BY ordinal_position"
        )

    # sqlite_master table lookup
    if "sqlite_master" in s:
        s = re.sub(
            r"SELECT\s+name\s+FROM\s+sqlite_master\s+WHERE\s+type\s*=\s*'table'\s+AND\s+name\s*=\s*([^\s;]+)",
            r"SELECT table_name AS name FROM information_schema.tables WHERE table_schema = 'public' AND table_name = \1",
            s,
            flags=re.IGNORECASE,
        )

    s = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "SERIAL PRIMARY KEY", s, flags=re.IGNORECASE)

    # INSERT OR IGNORE / REPLACE
    if re.match(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+devices\b", s, re.IGNORECASE):
        s = re.sub(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", "INSERT INTO ", s, flags=re.IGNORECASE)
        s = s.rstrip(";") + " ON CONFLICT (name) DO NOTHING"
    elif re.match(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+prices\b", s, re.IGNORECASE):
        s = re.sub(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", "INSERT INTO ", s, flags=re.IGNORECASE)
        s = s.rstrip(";") + ' ON CONFLICT ("Commodity", "Market", "Date") DO NOTHING'
    elif re.match(r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+prices\b", s, re.IGNORECASE):
        s = re.sub(r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+", "INSERT INTO ", s, flags=re.IGNORECASE)
        s = s.rstrip(";") + ' ON CONFLICT ("Commodity", "Market", "Date") DO UPDATE SET "Modal_Price" = EXCLUDED."Modal_Price", "Min_Price" = EXCLUDED."Min_Price", "Max_Price" = EXCLUDED."Max_Price", "Arrival_Qty" = EXCLUDED."Arrival_Qty", "Source" = EXCLUDED."Source"'

    # strftime translations
    s = re.sub(r"strftime\(\s*'%m'\s*,\s*([^)]+)\)", r"to_char((\1)::date, 'MM')", s, flags=re.IGNORECASE)
    s = re.sub(r"strftime\(\s*'%Y'\s*,\s*([^)]+)\)", r"to_char((\1)::date, 'YYYY')", s, flags=re.IGNORECASE)
    s = re.sub(
        r"strftime\(\s*'%Y-%m-%d %H:00'\s*,\s*([^)]+)\)",
        r"to_char((\1)::timestamp, 'YYYY-MM-DD HH24:00')",
        s,
        flags=re.IGNORECASE,
    )

    # DATE('now'), DATE('now', '-N days'), datetime('now', '-N hour(s)')
    s = re.sub(r"DATE\(\s*'now'\s*,\s*'-(\d+)\s+days?'\s*\)", r"(CURRENT_DATE - INTERVAL '\1 days')::date", s, flags=re.IGNORECASE)
    s = re.sub(r"DATE\(\s*'now'\s*\)", "CURRENT_DATE", s, flags=re.IGNORECASE)
    s = re.sub(
        r"datetime\(\s*'now'\s*,\s*'-(\d+)\s+hours?'\s*\)",
        r"""to_char((NOW() AT TIME ZONE 'UTC') - INTERVAL '\1 hours', 'YYYY-MM-DD"T"HH24:MI:SS')""",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"datetime\(\s*'now'\s*,\s*'-(\d+)\s+days?'\s*\)",
        r"""to_char((NOW() AT TIME ZONE 'UTC') - INTERVAL '\1 days', 'YYYY-MM-DD"T"HH24:MI:SS')""",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\bDATE\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)", r"(\1)::date", s, flags=re.IGNORECASE)

    s = _quote_prices_cols(s)
    s = _replace_qmarks(s)
    return s


class _PgCursorWrapper:
    def __init__(self, cur):
        self._cur = cur

    def execute(self, sql, params=None):
        tsql = _translate_sql(sql)
        if params is None:
            self._cur.execute(tsql)
        else:
            self._cur.execute(tsql, params)
        return self

    def executemany(self, sql, seq_of_params):
        tsql = _translate_sql(sql)
        self._cur.executemany(tsql, seq_of_params)
        return self

    def fetchone(self):
        row = self._cur.fetchone()
        return _CompatRow(row) if row is not None else None

    def fetchall(self):
        return [_CompatRow(r) for r in self._cur.fetchall()]

    @property
    def rowcount(self):
        return self._cur.rowcount

    @property
    def description(self):
        return self._cur.description

    def close(self):
        self._cur.close()


class _PgConnWrapper:
    def __init__(self, pool_obj, raw_conn, sem):
        self._pool = pool_obj
        self._conn = raw_conn
        self._sem = sem
        self.row_factory = None
        self._closed = False

    @property
    def raw_conn(self):
        return self._conn

    def cursor(self):
        return _PgCursorWrapper(self._conn.cursor(cursor_factory=RealDictCursor))

    def execute(self, sql, params=None):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def executemany(self, sql, seq_of_params):
        cur = self.cursor()
        cur.executemany(sql, seq_of_params)
        return cur

    def executescript(self, sql_script: str):
        cur = self.cursor()
        cur.execute(sql_script)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if not self._closed:
            self._closed = True
            try:
                if not self._conn.closed:
                    self._conn.rollback()
                    self._pool.putconn(self._conn)
                else:
                    self._pool.putconn(self._conn, close=True)
            except Exception:
                pass
            finally:
                try:
                    self._sem.release()
                except Exception:
                    pass

    def __del__(self):
        self.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            self.rollback()
        else:
            self.commit()
        self.close()


_WAL_INITIALIZED = set()
_WAL_LOCK = threading.Lock()


def get_connection(sqlite_path: str, timeout: float = 30.0):
    """Return a Postgres connection (via bounded pool) if DATABASE_URL is set, else SQLite."""
    global _PG_COOLDOWN_UNTIL
    if is_postgres_enabled() and time.time() >= _PG_COOLDOWN_UNTIL:
        if _POOL_SEM.acquire(timeout=5):
            raw = None
            p = None
            try:
                p = _get_pool()
                raw = p.getconn()
                try:
                    with raw.cursor() as c:
                        c.execute("SELECT 1")
                except Exception:
                    try:
                        p.putconn(raw, close=True)
                    except Exception:
                        pass
                    raw = p.getconn()
                return _PgConnWrapper(p, raw, _POOL_SEM)
            except Exception as e:
                _PG_COOLDOWN_UNTIL = time.time() + 30.0
                if raw is not None and p is not None:
                    try:
                        p.putconn(raw, close=True)
                    except Exception:
                        pass
                try:
                    _POOL_SEM.release()
                except Exception:
                    pass
                print(f"[db] Supabase pool fallback to SQLite ({sqlite_path}): {e}")
        else:
            print(f"[db] Supabase pool busy, falling back to SQLite ({sqlite_path})")

    conn = sqlite3.connect(sqlite_path, timeout=timeout)
    conn.row_factory = sqlite3.Row
    try:
        abs_path = os.path.abspath(sqlite_path) if sqlite_path != ":memory:" else sqlite_path
        if abs_path not in _WAL_INITIALIZED and sqlite_path != ":memory:":
            with _WAL_LOCK:
                if abs_path not in _WAL_INITIALIZED:
                    conn.execute("PRAGMA journal_mode=WAL")
                    _WAL_INITIALIZED.add(abs_path)
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=-16000")
        conn.execute("PRAGMA temp_store=MEMORY")
    except Exception:
        pass
    return conn
