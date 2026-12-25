# KrishiSense AgriStore — Day 1 Architecture & Database Design

## 1. Existing KrishiSense Architecture Findings
- **Framework:** Flask (`app.py`) with modular Blueprints (`crop_bp`, `disease_bp`, `telemetry_bp`, `assistant_bp`, `qr_bp`, `admin_dashboard_bp`, `client_dashboard_bp`).
- **Database Layer (`db.py`):** Unified SQLite3 / PostgreSQL (Supabase) connection pool (`get_connection`, `is_postgres_enabled`, `_translate_sql`), translating `INTEGER PRIMARY KEY AUTOINCREMENT` -> `SERIAL PRIMARY KEY`, `?` -> `%s`, and `PRAGMA table_info` -> `information_schema.columns`.
- **Auth & RBAC:** Session-based (`session["user_id"]`, `session["username"]`, `session["is_admin"]`), salted `werkzeug.security` hashing, CSRF guard (`@app.before_request`), OWASP response headers (`@app.after_request`).
- **QR Separation:** `blueprints/qr_module.py` manages **Farmer Identity QR Codes** (`user_qr_codes` table, token-based `/qr/verify/<token>`). AgriStore keeps **Warehouse Storage Lot QR Codes** (`storage_lots.lot_qr_token`) completely separate so farmer identity and produce lot traceability never collide.

---

## 2. AgriStore Target Architecture (14 Core Capabilities)
Supports:
1. Multiple warehouses (`warehouses`)
2. Multiple farmers (`users` FK)
3. Multiple storage zones per warehouse (`warehouse_zones`)
4. Multiple storage lots per farmer (`storage_lots`)
5. Multiple agricultural commodities (`storage_items`)
6. Warehouse booking & reservations (`warehouse_bookings`)
7. Product intake, weighing & inspection (`storage_inspections`)
8. Unique storage lot IDs & separate lot QR tokens (`storage_lots.lot_code`, `lot_qr_token`)
9. Inventory management (`storage_items`, `storage_movements`)
10. Daily storage billing (`storage_charges`, `storage_payments`)
11. Product withdrawal & release (`storage_movements`, `storage_receipts`)
12. Warehouse staff management (`warehouse_staff`)
13. Warehouse IoT monitoring (`warehouse_devices`, `warehouse_readings`)
14. Incident & complaint management (`warehouse_incidents`, `warehouse_access_logs`)

```mermaid
flowchart TB
    UI["Farmer / Operator / Admin UI (agristore.html)"] --> GW["Flask Security & CSRF Gateway (app.py)"]
    GW --> BP["AgriStore Blueprint (blueprints/warehouse_module.py)"]
    BP --> RBAC["RBAC: Farmer | Warehouse Operator | Admin"]
    BP --> QR["Storage Lot QR (Separate from Farmer Identity QR)"]
    BP --> DB["Unified db.py Pool (SQLite3 <-> Supabase PostgreSQL)"]
    IOT["Warehouse IoT Nodes"] --> DB
```

---

## 3. Normalized 16-Table Database Design

| # | Table | Primary Key | Foreign Keys / Relationships | Purpose |
|---|---|---|---|---|
| 1 | `warehouses` | `id` | `owner_user_id -> users(id)` | Warehouse master & location |
| 2 | `warehouse_zones` | `id` | `warehouse_id -> warehouses(id)` | Cold/ambient/hermetic zones |
| 3 | `warehouse_staff` | `id` | `warehouse_id -> warehouses(id)`, `user_id -> users(id)` | Operator/manager/inspector roles |
| 4 | `warehouse_capacity` | `id` | `warehouse_id -> warehouses(id)`, `zone_id -> warehouse_zones(id)` | Total & available kg capacity |
| 5 | `warehouse_bookings` | `id` | `warehouse_id -> warehouses(id)`, `zone_id -> warehouse_zones(id)`, `farmer_user_id -> users(id)` | Space reservations |
| 6 | `storage_lots` | `id` | `warehouse_id -> warehouses(id)`, `zone_id -> warehouse_zones(id)`, `farmer_user_id -> users(id)`, `booking_id -> warehouse_bookings(id)` | Unique `lot_code` & `lot_qr_token` |
| 7 | `storage_items` | `id` | `lot_id -> storage_lots(id)` | Commodity, variety, weight, grade |
| 8 | `storage_movements` | `id` | `lot_id -> storage_lots(id)`, `actor_user_id -> users(id)` | `IN` / `OUT` / `TRANSFER` / `RELEASE` |
| 9 | `storage_inspections` | `id` | `lot_id -> storage_lots(id)`, `inspector_user_id -> users(id)` | Moisture, quality & weighing checks |
| 10 | `warehouse_devices` | `id` | `warehouse_id -> warehouses(id)`, `zone_id -> warehouse_zones(id)` | Warehouse IoT node registry |
| 11 | `warehouse_readings` | `id` | `device_id -> warehouse_devices(id)` | Temp, humidity, CO2/spoilage telemetry |
| 12 | `storage_charges` | `id` | `lot_id -> storage_lots(id)`, `farmer_user_id -> users(id)` | Daily storage fee accrual |
| 13 | `storage_payments` | `id` | `charge_id -> storage_charges(id)`, `farmer_user_id -> users(id)` | Payment ledger |
| 14 | `storage_receipts` | `id` | `lot_id -> storage_lots(id)`, `farmer_user_id -> users(id)` | Warehouse intake/release receipts |
| 15 | `warehouse_incidents` | `id` | `warehouse_id -> warehouses(id)`, `lot_id -> storage_lots(id)`, `reported_by_user_id -> users(id)` | Spoilage, damage & complaints |
| 16 | `warehouse_access_logs` | `id` | `warehouse_id -> warehouses(id)`, `user_id -> users(id)` | Security & audit trail |
