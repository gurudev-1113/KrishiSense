"""
Live Price Sync Module for KrishiSense
---------------------------------------
Fetches real-time daily mandi/APMC prices from the official Indian Government
Open Data Platform (Data.gov.in - Directorate of Marketing & Inspection / Agmarknet).
Supports paginated fetching (offset/limit), multi-field filtering, non-destructive
historical preservation, duplicate prevention, and sync status logging.
"""

import os
import json
import time
import threading
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

API_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
API_BASE_URL = f"https://api.data.gov.in/resource/{API_RESOURCE_ID}"
DB_PATH = os.path.join(os.path.dirname(__file__), "prices.db")

COMMODITY_MAPPING = {
    "arecanut": "Arecanut",
    "betelnut": "Arecanut",
    "supari": "Arecanut",
    "banana": "Banana",
    "black pepper": "Black Pepper",
    "pepper": "Black Pepper",
    "cashew": "Cashew",
    "coconut": "Coconut",
}

TARGET_MARKETS = [
    "Bantwal", "Belthangady", "Mangalore", "Moodbidri",
    "Puttur", "Sullia", "Uppinangady",
]


def get_agmarknet_api_key(explicit_key=None):
    """Read AGMARKNET_API_KEY (or fallback DATAGOV_API_KEY) from environment."""
    if explicit_key and str(explicit_key).strip():
        return str(explicit_key).strip()
    return (
        os.environ.get("AGMARKNET_API_KEY", "").strip()
        or os.environ.get("DATAGOV_API_KEY", "").strip()
        or None
    )


def normalize_commodity(name):
    if not name:
        return None
    name_lower = name.lower()
    for key, normalized in COMMODITY_MAPPING.items():
        if key in name_lower:
            return normalized
    return None


def normalize_market(name):
    if not name:
        return None
    for m in TARGET_MARKETS:
        if m.lower() in name.lower():
            return m
    return name.replace(" APMC", "").replace(" Market", "").strip()


def _init_sync_log_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agmarknet_sync_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            synced_at TEXT NOT NULL,
            status TEXT NOT NULL,
            total_available INTEGER DEFAULT 0,
            records_fetched INTEGER DEFAULT 0,
            records_inserted INTEGER DEFAULT 0,
            latest_arrival_date TEXT,
            error_message TEXT
        )
    """)


def _record_sync_log(status, total_available=0, records_fetched=0, records_inserted=0, latest_arrival_date=None, error_message=None):
    try:
        from db import get_connection
        conn = get_connection(DB_PATH)
        _init_sync_log_table(conn)
        conn.execute(
            """INSERT INTO agmarknet_sync_log
               (synced_at, status, total_available, records_fetched, records_inserted, latest_arrival_date, error_message)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                status,
                int(total_available or 0),
                int(records_fetched or 0),
                int(records_inserted or 0),
                latest_arrival_date,
                error_message,
            ),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[live_price_sync] Sync log write error: {e}")


def get_last_sync_status():
    """Return the most recent AGMARKNET sync status and timestamp."""
    try:
        from db import get_connection
        conn = get_connection(DB_PATH)
        _init_sync_log_table(conn)
        row = conn.execute(
            """SELECT synced_at, status, total_available, records_fetched, records_inserted, latest_arrival_date, error_message
               FROM agmarknet_sync_log
               ORDER BY id DESC LIMIT 1"""
        ).fetchone()
        conn.close()
        if row:
            return {
                "synced_at": row[0],
                "status": row[1],
                "total_available": row[2],
                "records_fetched": row[3],
                "records_inserted": row[4],
                "latest_arrival_date": row[5],
                "error_message": row[6],
                "source": "AGMARKNET (data.gov.in)",
            }
    except Exception as e:
        print(f"[live_price_sync] Sync status read error: {e}")
    return {
        "synced_at": None,
        "status": "never_synced",
        "total_available": 0,
        "records_fetched": 0,
        "records_inserted": 0,
        "latest_arrival_date": None,
        "error_message": None,
        "source": "AGMARKNET (data.gov.in)",
    }


def fetch_live_mandi_data(
    api_key=None,
    state="Karnataka",
    district=None,
    market=None,
    commodity=None,
    variety=None,
    arrival_date=None,
    limit=500,
    max_pages=25,
):
    """
    Query data.gov.in AGMARKNET API with offset/limit pagination and optional filters.
    Returns all matching records across pages without fabricating missing records.
    """
    key = get_agmarknet_api_key(api_key)
    if not key:
        return {"success": False, "error": "No AGMARKNET_API_KEY configured in .env."}

    limit = max(1, min(int(limit or 500), 1000))
    all_records = []
    offset = 0
    total_reported = None
    pages_fetched = 0

    while pages_fetched < max_pages:
        query_params = {
            "api-key": key,
            "format": "json",
            "limit": str(limit),
            "offset": str(offset),
        }
        if state:
            query_params["filters[state]"] = state
        if district:
            query_params["filters[district]"] = district
        if market:
            query_params["filters[market]"] = market
        if commodity:
            query_params["filters[commodity]"] = commodity
        if variety:
            query_params["filters[variety]"] = variety
        if arrival_date:
            query_params["filters[arrival_date]"] = arrival_date

        url = f"{API_BASE_URL}?{urllib.parse.urlencode(query_params)}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KrishiSense/2.0"},
        )

        try:
            with urllib.request.urlopen(req, timeout=25) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return {"success": False, "error": f"HTTP Error {e.code}: {e.reason}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

        if not isinstance(data, dict) or "records" not in data:
            return {"success": False, "error": "Invalid AGMARKNET API response format."}

        page_records = data.get("records") or []
        if total_reported is None:
            total_reported = int(data.get("total", len(page_records)) or 0)

        all_records.extend(page_records)
        pages_fetched += 1

        if len(page_records) == 0 or len(page_records) < limit or len(all_records) >= total_reported:
            break
        offset += len(page_records)

    return {
        "success": True,
        "records": all_records,
        "total": total_reported if total_reported is not None else len(all_records),
        "pages_fetched": pages_fetched,
    }


def _parse_arrival_date(raw_date):
    if not raw_date:
        return None, None
    s = str(raw_date).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt, dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None, None


def sync_live_prices(
    api_key=None,
    state="Karnataka",
    district=None,
    market=None,
    commodity=None,
    variety=None,
    arrival_date=None,
):
    """
    Fetches paginated AGMARKNET data and inserts new records into prices.db
    without overwriting historical dates or creating duplicates.
    """
    res = fetch_live_mandi_data(
        api_key=api_key,
        state=state,
        district=district,
        market=market,
        commodity=commodity,
        variety=variety,
        arrival_date=arrival_date,
    )
    if not res.get("success"):
        _record_sync_log("error", error_message=res.get("error"))
        return res

    raw_records = res.get("records", [])
    total_available = res.get("total", len(raw_records))
    if not raw_records:
        _record_sync_log("success", total_available=total_available, records_fetched=0, records_inserted=0)
        return {
            "success": True,
            "message": "No Karnataka records found in the current live bulletin.",
            "records_fetched": 0,
            "records_updated": 0,
        }

    matched_by_crop = {}
    parsed_entries = []

    for r in raw_records:
        norm_crop = normalize_commodity(r.get("commodity"))
        if not norm_crop:
            continue

        norm_mkt = normalize_market(r.get("market", ""))
        if not norm_mkt:
            continue

        dt, iso_date = _parse_arrival_date(r.get("arrival_date"))
        if not dt or not iso_date:
            continue

        try:
            modal_price = float(r.get("modal_price", 0) or 0)
            min_price = float(r.get("min_price", 0) or modal_price)
            max_price = float(r.get("max_price", 0) or modal_price)
        except (ValueError, TypeError):
            continue

        if modal_price <= 0:
            continue

        entry = {
            "date": iso_date,
            "state": r.get("state") or "Karnataka",
            "district": r.get("district") or "",
            "market": norm_mkt,
            "commodity": norm_crop,
            "variety": (r.get("variety") or "Local").strip() or "Local",
            "arrival_qty": 50,
            "rainfall_mm": 0.0,
            "month": dt.month,
            "festival_flag": 0,
            "min_price": int(round(min_price)),
            "max_price": int(round(max_price)),
            "modal_price": int(round(modal_price)),
            "source": "Agmarknet Live API",
            "month_name": dt.strftime("%B"),
        }
        parsed_entries.append(entry)
        matched_by_crop.setdefault(norm_crop, []).append(entry)

    if not parsed_entries:
        _record_sync_log("success", total_available=total_available, records_fetched=len(raw_records), records_inserted=0)
        return {
            "success": True,
            "message": "No price updates found for target commodities (Arecanut, Banana, Coconut, Black Pepper, Cashew).",
            "records_fetched": len(raw_records),
            "records_updated": 0,
        }

    from db import get_connection
    conn = get_connection(DB_PATH)
    cur = conn.cursor()
    inserted_count = 0

    try:
        for entry in parsed_entries:
            # Preserve historical records and prevent duplicates without overwriting existing rows
            cur.execute(
                """SELECT COUNT(*) FROM prices
                   WHERE Date = ? AND Market = ? AND Commodity = ?""",
                (entry["date"], entry["market"], entry["commodity"]),
            )
            if cur.fetchone()[0] > 0:
                continue

            cur.execute(
                """INSERT OR IGNORE INTO prices (
                       Date, State, District, Market, Commodity, Variety,
                       Arrival_Qty, Rainfall_mm, Month, Festival_Flag,
                       Min_Price, Max_Price, Modal_Price, Source, Month_Name
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    entry["date"], entry["state"], entry["district"], entry["market"],
                    entry["commodity"], entry["variety"], entry["arrival_qty"],
                    entry["rainfall_mm"], entry["month"], entry["festival_flag"],
                    entry["min_price"], entry["max_price"], entry["modal_price"],
                    entry["source"], entry["month_name"],
                ),
            )
            if getattr(cur, "rowcount", 1) > 0:
                inserted_count += 1

        conn.commit()
    finally:
        conn.close()

    latest_date = max((e["date"] for e in parsed_entries), default=None)
    _record_sync_log(
        "success",
        total_available=total_available,
        records_fetched=len(raw_records),
        records_inserted=inserted_count,
        latest_arrival_date=latest_date,
    )

    return {
        "success": True,
        "total_available": total_available,
        "records_fetched": len(raw_records),
        "records_updated": inserted_count,
        "latest_date": latest_date,
        "crops_updated": list(matched_by_crop.keys()),
        "synced_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "message": f"Synced {inserted_count} new live mandi records (from {len(raw_records)} Karnataka AGMARKNET records).",
    }


def query_mandi_prices(district=None, market=None, commodity=None, variety=None, arrival_date=None, limit=200):
    """Query verified (non-synthetic, non-benchmark) mandi records with optional filters."""
    from db import get_connection
    conn = get_connection(DB_PATH)
    try:
        where = [
            "COALESCE(Source, '') NOT LIKE 'synthetic%'",
            "COALESCE(Source, '') != 'Agmarknet Live Benchmark'",
        ]
        params = []
        if district:
            where.append("LOWER(District) LIKE ?")
            params.append(f"%{district.strip().lower()}%")
        if market:
            where.append("LOWER(Market) LIKE ?")
            params.append(f"%{market.strip().lower()}%")
        if commodity:
            where.append("LOWER(Commodity) = LOWER(?)")
            params.append(commodity.strip())
        if variety:
            where.append("LOWER(Variety) LIKE ?")
            params.append(f"%{variety.strip().lower()}%")
        if arrival_date:
            _, iso_d = _parse_arrival_date(arrival_date)
            where.append("Date = ?")
            params.append(iso_d or arrival_date.strip())

        sql = f"""
            SELECT Date, State, District, Market, Commodity, Variety,
                   Min_Price, Max_Price, Modal_Price, Source
            FROM prices
            WHERE {' AND '.join(where)}
            ORDER BY Date DESC, Market ASC
            LIMIT ?
        """
        params.append(int(limit))
        rows = conn.execute(sql, params).fetchall()
        return [
            {
                "date": r[0],
                "state": r[1],
                "district": r[2],
                "market": r[3],
                "commodity": r[4],
                "variety": r[5],
                "min_price": float(r[6]) if r[6] is not None else None,
                "max_price": float(r[7]) if r[7] is not None else None,
                "modal_price": float(r[8]) if r[8] is not None else None,
                "unit": "INR/quintal",
                "source": r[9],
            }
            for r in rows
        ]
    finally:
        conn.close()


_last_sync_timestamp = 0
_sync_lock = threading.Lock()


def auto_sync_if_needed(max_age_hours=24):
    """
    Automatically synchronizes AGMARKNET records once daily (or if older than max_age_hours).
    Thread-safe and never fabricates fallback prices on failure.
    """
    global _last_sync_timestamp
    now = time.time()
    today_str = datetime.today().strftime("%Y-%m-%d")

    if (now - _last_sync_timestamp) < (max_age_hours * 3600):
        last_status = get_last_sync_status()
        if last_status.get("synced_at", "").startswith(today_str):
            return {"status": "fresh", "synced_at": last_status.get("synced_at")}

    acquired = _sync_lock.acquire(blocking=False)
    if not acquired:
        return {"status": "in_progress"}

    try:
        print("🌾 [AutoSync] Triggering daily AGMARKNET live price sync...")
        res = sync_live_prices()
        _last_sync_timestamp = time.time()
        print(f"🌾 [AutoSync] {res.get('message', res)}")
        return res
    except Exception as e:
        print(f"⚠️ [AutoSync] Auto-sync failed: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        _sync_lock.release()


if __name__ == "__main__":
    print("Testing paginated live price sync with AGMARKNET (data.gov.in)...")
    result = sync_live_prices()
    print("Result:", json.dumps(result, indent=2))
