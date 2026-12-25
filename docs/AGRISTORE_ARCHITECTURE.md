# KrishiSense — Existing Architecture & AgriStore Database Design

## 1. Existing Flask Blueprint Registration (`app.py`)
All modules are registered on the central Flask `app` instance (`app.py`):
- `crop_bp` (`blueprints/crop_module.py`) — Scientific & Regional Crop Advisor
- `disease_bp` (`blueprints/disease_module.py`) — Parallel Gemini Vision + Local CNN Leaf Scan & CIBRC lookup
- `telemetry_bp` (`blueprints/telemetry_module.py`) — IoT sensor ingestion (`/api/telemetry`), alerts, plant health
- `assistant_bp` (`blueprints/assistant_module.py`) — `Krishi Mitra` bilingual chatbot & activity logging
- `qr_bp` (`blueprints/qr_module.py`) — Individual User QR Code generation, PNG download & verification
- `admin_dashboard_bp` (`admin_dashboard.py`) — Admin MLOps & Registered Users (`QR Code` column)
- `client_dashboard_bp` (`client_dashboard.py`) — Farmer Performance, 12-Month History & Karnataka Map
- `warehouse_bp` (`blueprints/warehouse_module.py`) — **New AgriStore Foundation Blueprint**

## 2. Existing Farmer Authentication & QR Verification
- **Authentication (`app.py`):**
  - Session-cookie based (`session["user_id"]`, `session["username"]`, `session["profile_image"]`, `session["is_admin"]`).
  - Passwords hashed with `werkzeug.security.generate_password_hash` (salted PBKDF2/scrypt) with transparent legacy SHA-256 upgrade in `verify_user()`.
  - Protected routes redirect to `/login` (`302`) for HTML pages or return `401 Unauthorized` for JSON APIs.
- **QR Verification (`blueprints/qr_module.py`):**
  - Each user receives a unique 256-bit URL-safe token (`secrets.token_urlsafe(32)`) stored in `user_qr_codes` and encoded as `<base_url>/qr/verify/<token>` into `static/qr_codes/user_<id>_<hash>.png`.
  - Verification (`POST /api/qr/verify` & `GET /qr/verify/<token>`) is rate-limited (30 req/min/IP) and returns `active`, `revoked`, `invalid`, or `unknown` without exposing passwords or emails.

## 3. Existing Database Tables & Relationships

### `users.db` (or PostgreSQL via `db.py` `DATABASE_URL`)
- **`users`**: `id (PK)`, `username (UNIQUE)`, `password`, `email`, `profile_image`, `created_at`, `last_login`
- **`user_activities`**: `id (PK)`, `username` *(links logically to `users.username`)*, `action_type`, `description`, `details`, `page`, `profile_image`, `meta_json`, `created_at`
- **`user_qr_codes`**: `id (PK)`, `user_id (FK -> users.id)`, `qr_token (UNIQUE)`, `qr_status` (`active`/`revoked`), `qr_image_path`, `created_at`, `updated_at`

### `telemetry.db` (or PostgreSQL via `db.py`)
- **`devices`**: `id (PK)`, `name (UNIQUE, e.g. 'pot-node-1')`, `token_hash`, `last_seen`
- **`readings`**: `id (PK)`, `device_id` *(links to `devices.name`)*, `ts`, `moisture_pct`, `air_temp_c`, `humidity_pct`, `soil_temp_c`, `ph`, `quarantined`
- **`alerts`**: `id (PK)`, `ts_raised`, `ts_cleared`, `rule_key`, `severity`, `message`, `acknowledged`
- **`disease_scans`**: `id (PK)`, `ts`, `image_path`, `predicted_class`, `confidence`

### `prices.db` (or PostgreSQL via `db.py`)
- **`prices`**: `Date`, `State`, `District`, `Market`, `Commodity`, `Variety`, `Arrival_Qty`, `Rainfall_mm`, `Month`, `Festival_Flag`, `Min_Price`, `Max_Price`, `Modal_Price`, `Source`, `Month_Name`

---

## 4. AgriStore Database Entities & Relationships (Foundation Design)

All AgriStore tables use safe `CREATE TABLE IF NOT EXISTS` migrations in `users.db` (compatible with SQLite3 and Supabase PostgreSQL via `db.py`) so existing tables and records remain untouched.

```
users (1) ────────< (N) agristore_warehouses (1) ────────< (N) agristore_lots (1) ────────< (N) agristore_stock_movements
  │                                                                 │
  └────────< (N) user_qr_codes (active farmer identity) ────────────┘ (lot_code / qr_verified_by)
```

1. **`agristore_warehouses`**
   - `id (INTEGER PK)`
   - `owner_user_id (INTEGER NOT NULL, FK -> users.id)`
   - `name (TEXT NOT NULL)` — Warehouse / storage facility name
   - `district (TEXT NOT NULL)` — Karnataka district (links to farmer profile/map)
   - `capacity_kg (REAL DEFAULT 0)` — Total storage capacity in kg
   - `storage_type (TEXT DEFAULT 'ambient')` — `ambient` / `cold_storage` / `hermetic`
   - `status (TEXT DEFAULT 'active')`
   - `created_at (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)`
2. **`agristore_lots`**
   - `id (INTEGER PK)`
   - `warehouse_id (INTEGER NOT NULL, FK -> agristore_warehouses.id)`
   - `owner_user_id (INTEGER NOT NULL, FK -> users.id)`
   - `commodity (TEXT NOT NULL)` — e.g., Arecanut, Coconut, Black Pepper, Cashew, Banana
   - `variety (TEXT)`
   - `lot_code (TEXT UNIQUE NOT NULL)` — Unique batch/lot identifier
   - `quantity_kg (REAL NOT NULL DEFAULT 0)`
   - `quality_grade (TEXT DEFAULT 'Standard')`
   - `qr_token_ref (TEXT)` — Optional link to verified `user_qr_codes.qr_token`
   - `status (TEXT DEFAULT 'stored')` — `stored` / `listed` / `dispatched`
   - `stored_at (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)`
3. **`agristore_stock_movements`**
   - `id (INTEGER PK)`
   - `lot_id (INTEGER NOT NULL, FK -> agristore_lots.id)`
   - `actor_user_id (INTEGER NOT NULL, FK -> users.id)`
   - `movement_type (TEXT NOT NULL)` — `IN` / `OUT` / `TRANSFER` / `ADJUST`
   - `quantity_kg (REAL NOT NULL)`
   - `notes (TEXT)`
   - `created_at (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)`
