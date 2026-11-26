"""
KrishiSense Database Inspector CLI
----------------------------------
Usage:
    python show_db.py              # Shows latest live sensor telemetry
    python show_db.py alerts       # Shows recent rule engine alerts
    python show_db.py users        # Shows registered users
    python show_db.py prices       # Shows latest mandi commodity records
"""
import sys
import sqlite3

def show_telemetry(limit=15):
    conn = sqlite3.connect("telemetry.db")
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    total = c.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
    dev = c.execute("SELECT * FROM devices WHERE name='pot-node-1'").fetchone()

    print("\n" + "=" * 78)
    print(f" 🌾 KRISHISENSE IOT TELEMETRY DATABASE (Total Readings: {total:,})")
    if dev:
        print(f" 📡 Node Device: {dev['name']} | Last Seen: {dev['last_seen']}")
    print("=" * 78)

    rows = c.execute(f"""
        SELECT id, ts, moisture_pct, air_temp_c, humidity_pct, ph, quarantined 
        FROM readings ORDER BY id DESC LIMIT {limit}
    """).fetchall()

    print(f"{'ID':>6} | {'Timestamp':^20} | {'Moisture %':>10} | {'Temp (°C)':>9} | {'Hum (%)':>7} | {'pH':>6} | {'Status':^8}")
    print("-" * 78)

    for r in rows:
        ts = r["ts"][:19].replace("T", " ") if r["ts"] else "--"
        m = f"{r['moisture_pct']:.1f}%" if r["moisture_pct"] is not None else "--"
        t = f"{r['air_temp_c']:.1f}°C" if r["air_temp_c"] is not None else "ERR"
        h = f"{r['humidity_pct']:.1f}%" if r["humidity_pct"] is not None else "ERR"
        p = f"{r['ph']:.2f}" if r["ph"] is not None else "--"
        q = "PASS" if not r["quarantined"] else "QUAR"

        print(f"{r['id']:>6} | {ts:^20} | {m:>10} | {t:>9} | {h:>7} | {p:>6} | {q:^8}")

    print("=" * 78)
    conn.close()

def show_alerts(limit=10):
    conn = sqlite3.connect("telemetry.db")
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    print("\n" + "=" * 78)
    print(" 🚨 RECENT ADVISORY ALERTS (M1 + M5)")
    print("=" * 78)
    rows = c.execute(f"SELECT * FROM alerts ORDER BY id DESC LIMIT {limit}").fetchall()
    if not rows:
        print(" No alerts logged.")
    else:
        for r in rows:
            cleared = "RESOLVED" if r["ts_cleared"] else "ACTIVE"
            print(f"[{r['id']}] {r['rule_key']} | {r['severity'].upper()} | {cleared}")
            print(f"    Message: {r['message']}")
            print(f"    Raised : {r['ts_raised']}")
            print("-" * 78)
    conn.close()

def show_users():
    conn = sqlite3.connect("users.db")
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    print("\n" + "=" * 78)
    print(" 👤 REGISTERED USERS")
    print("=" * 78)
    rows = c.execute("SELECT id, username, email, last_login FROM users").fetchall()
    for r in rows:
        print(f"ID: {r['id']} | Username: {r['username']} | Email: {r['email']} | Last Login: {r['last_login']}")
    print("=" * 78)
    conn.close()

def show_prices(limit=10):
    conn = sqlite3.connect("prices.db")
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    total = c.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
    print("\n" + "=" * 78)
    print(f" 📈 MANDI COMMODITY MARKET PRICES (Total Records: {total:,})")
    print("=" * 78)
    rows = c.execute(f"SELECT rowid, * FROM prices ORDER BY rowid DESC LIMIT {limit}").fetchall()
    print(f"{'#':>5} | {'Date':^12} | {'Commodity':<14} | {'Market':<14} | {'Modal Price':>12} | {'Source':<10}")
    print("-" * 78)
    for r in rows:
        price = f"₹{r['Modal_Price']:,}" if r['Modal_Price'] is not None else "--"
        print(f"{r['rowid']:>5} | {r['Date']:^12} | {r['Commodity']:<14} | {r['Market']:<14} | {price:>12} | {r['Source']}")
    print("=" * 78)
    conn.close()

if __name__ == "__main__":
    arg = sys.argv[1].lower() if len(sys.argv) > 1 else "telemetry"
    if arg == "alerts":
        show_alerts()
    elif arg == "users":
        show_users()
    elif arg == "prices":
        show_prices()
    else:
        show_telemetry()
