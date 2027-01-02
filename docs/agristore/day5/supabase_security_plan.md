# KrishiSense AgriStore — Supabase Security & RLS Plan

## 1. Current Connection Model (Inspected in `agristore_db.py`)
- **Backend Connection (`AGRISTORE_DATABASE_URL`):** Python Flask connects directly to Supabase PostgreSQL via `psycopg2` using the privileged `postgres` database role over `sslmode=require`.
- **Client Key (`AGRISTORE_SUPABASE_ANON_KEY`):** Stores the Supabase publishable key (`sb_publishable_...`), never exposed with `service_role` privileges.
- **Auth Architecture:** User sessions and RBAC (`farmer`, `operator`, `platform_admin`) are enforced in Flask (`blueprints/warehouse_module.py`), not via Supabase Auth JWTs.

## 2. Recommended Row Level Security (RLS) Plan
Because all AgriStore reads/writes go through the authenticated Flask backend (`postgres` role, which bypasses RLS by default unless `FORCE ROW LEVEL SECURITY` is set), enabling RLS with **deny-all default for `anon` / `authenticated` PostgREST roles** blocks any unintended direct client access via the publishable key without breaking the Flask backend!

### Proposed Non-Destructive RLS Rollout (Requires User Approval Before Applying)
```sql
-- 1. Enable RLS on all AgriStore tables (blocks PostgREST anon/public access by default)
ALTER TABLE warehouses ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_zones ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_racks ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_staff ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_capacity ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_bookings ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_intakes ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_lots ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_movements ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_inspections ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_withdrawals ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_charges ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_devices ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_readings ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_incidents ENABLE ROW LEVEL SECURITY;
ALTER TABLE warehouse_access_logs ENABLE ROW LEVEL SECURITY;
```
- **Why this is safe:** The Flask backend connects as `postgres` (table owner), so Flask queries continue working normally while `sb_publishable_...` / `anon` REST API calls cannot read or mutate any table directly.
- **Credential Hygiene:** Never expose `AGRISTORE_DATABASE_URL` or any `sb_secret_` / `service_role` key in templates, JS, logs, or Git.
