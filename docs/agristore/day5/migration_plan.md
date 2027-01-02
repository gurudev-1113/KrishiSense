# KrishiSense AgriStore — Safe Non-Destructive Migration Plan

**IMPORTANT:** Per Day 5 rules, **no production migrations have been executed**. This plan is strictly additive (no `DROP TABLE`, no `TRUNCATE`, no destructive column changes, and zero changes to the original KrishiSense AI database).

## 1. Pre-Migration Backup Checklist
1. Create a full logical snapshot of the AgriStore Supabase database (`pg_dump` or Supabase Dashboard **Database → Backups → Create backup**).
2. Verify `AGRISTORE_DATABASE_URL` targets the AgriStore Supabase project (`zwljmpatvkbwpooqehkn`) and NOT `DATABASE_URL`.
3. Test the migration script on a staging/SQLite isolated copy before applying to Supabase.

## 2. Proposed Additive Migration SQL (Day 6 Pre-Billing)

### Phase M1 — Missing Performance Indexes
```sql
CREATE INDEX IF NOT EXISTS idx_wh_bookings_wh_status ON warehouse_bookings(warehouse_id, status);
CREATE INDEX IF NOT EXISTS idx_storage_wd_lot ON storage_withdrawals(lot_id);
CREATE INDEX IF NOT EXISTS idx_storage_receipts_lot ON storage_receipts(lot_id);
CREATE INDEX IF NOT EXISTS idx_storage_inspections_intake ON storage_inspections(intake_id);
```

### Phase M2 — Crop Catalogue & Common Pricing Tables
```sql
CREATE TABLE IF NOT EXISTS storage_types (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code VARCHAR(40) NOT NULL UNIQUE,
    name VARCHAR(80) NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS crop_catalogue (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    crop_code VARCHAR(40) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL UNIQUE,
    category VARCHAR(60) NOT NULL DEFAULT 'Grain',
    standard_bag_weight_kg NUMERIC(8, 2) NOT NULL DEFAULT 50.00 CHECK (standard_bag_weight_kg > 0),
    max_safe_moisture_pct NUMERIC(5, 2) CHECK (max_safe_moisture_pct IS NULL OR (max_safe_moisture_pct >= 0 AND max_safe_moisture_pct <= 100)),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS crop_storage_rates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    crop_id UUID NOT NULL REFERENCES crop_catalogue(id) ON DELETE RESTRICT,
    storage_type_id UUID NOT NULL REFERENCES storage_types(id) ON DELETE RESTRICT,
    rate_per_kg_day NUMERIC(10, 4) NOT NULL CHECK (rate_per_kg_day >= 0),
    currency VARCHAR(8) NOT NULL DEFAULT 'INR',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    effective_from TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (crop_id, storage_type_id)
);

CREATE TABLE IF NOT EXISTS rate_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rate_id UUID NOT NULL REFERENCES crop_storage_rates(id) ON DELETE RESTRICT,
    previous_rate NUMERIC(10, 4) NOT NULL CHECK (previous_rate >= 0),
    new_rate NUMERIC(10, 4) NOT NULL CHECK (new_rate >= 0),
    changed_by_admin_id INTEGER NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### Phase M3 — Parent Bookings, Split Allocations & Rate Snapshots
```sql
CREATE TABLE IF NOT EXISTS parent_bookings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_booking_ref VARCHAR(48) NOT NULL UNIQUE,
    farmer_user_id INTEGER NOT NULL,
    crop_id UUID NOT NULL REFERENCES crop_catalogue(id) ON DELETE RESTRICT,
    storage_type_id UUID NOT NULL REFERENCES storage_types(id) ON DELETE RESTRICT,
    total_requested_kg NUMERIC(12, 2) NOT NULL CHECK (total_requested_kg > 0),
    allow_split BOOLEAN NOT NULL DEFAULT FALSE,
    preferred_start_date DATE NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'partial', 'confirmed', 'cancelled', 'completed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS booking_allocations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    allocation_ref VARCHAR(48) NOT NULL UNIQUE,
    parent_booking_id UUID NOT NULL REFERENCES parent_bookings(id) ON DELETE RESTRICT,
    warehouse_id UUID NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    zone_id UUID NOT NULL REFERENCES warehouse_zones(id) ON DELETE RESTRICT,
    legacy_booking_id UUID REFERENCES warehouse_bookings(id) ON DELETE RESTRICT,
    requested_kg NUMERIC(12, 2) NOT NULL CHECK (requested_kg > 0),
    agreed_rate_per_kg_day NUMERIC(10, 4) NOT NULL CHECK (agreed_rate_per_kg_day >= 0),
    status VARCHAR(24) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'cancel_requested', 'cancelled', 'completed')),
    operator_user_id INTEGER,
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cancellation_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    allocation_id UUID NOT NULL REFERENCES booking_allocations(id) ON DELETE RESTRICT,
    requested_by_farmer_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    reviewed_by_operator_id INTEGER,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

## 3. Rollback Procedures
Every phase above is strictly additive and reversible without touching existing data:
- **Rollback M1:** `DROP INDEX IF EXISTS idx_wh_bookings_wh_status, idx_storage_wd_lot, idx_storage_receipts_lot, idx_storage_inspections_intake;`
- **Rollback M3 (only if no billing rows reference it):** Restore from pre-migration backup or drop the newly added empty tables in reverse dependency order (`cancellation_requests`, `booking_allocations`, `parent_bookings`).
- **Rollback M2 (only if unused):** Restore from pre-migration backup or drop `rate_history`, `crop_storage_rates`, `crop_catalogue`, `storage_types`.
