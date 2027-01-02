# KrishiSense AgriStore — Database Audit

## 1. Live PostgreSQL Schema & Isolation Verification
Read-only inspection of the live AgriStore Supabase PostgreSQL database (`db.zwljmpatvkbwpooqehkn.supabase.co`):
- **AGRISTORE_DB_CONFIGURED:** `True`
- **DB_URLS_ISOLATED (`DATABASE_URL != AGRISTORE_DATABASE_URL`):** `True`
- **Total Tables:** `35`
- **RLS Disabled Tables:** `[]` (Row-Level Security is enabled on all 35 tables)
- **Indexes:** `90`
- **Foreign Keys:** `84`
- **Unique Constraints:** `29`
- **Check Constraints:** `378`

## 2. Authoritative Source-of-Truth Mapping
- **Physical Lot Quantity:** `storage_lots.remaining_quantity_kg` (synchronized transactionally with `storage_items.quantity_kg` during `api_withdrawal_release`).
- **Zone Capacity:** `warehouse_capacity` (`total_capacity_kg`, `reserved_kg`, `occupied_kg`; available = `total - reserved - occupied`).
- **Crop & Storage Pricing:** `crop_storage_rates.rate_per_bag_day` & `crop_catalogue.standard_bag_weight_kg` (audited in `rate_history`); locked onto `storage_billing_agreements.rate_per_bag_day` at intake.
- **Billing Ledger:** `storage_charge_periods` (`UNIQUE(lot_id, period_start, period_end, period_type)`), rolled up into `storage_charges.total_amount`.
- **Payment Settlement:** `storage_payments`, `payment_transactions` (`idempotency_key UNIQUE`), `cash_collections`, and `payment_receipts` (`payment_id UNIQUE`), updating `storage_charges.paid_amount` and `status`.

## 3. Observations
- Existing `storage_receipts` handles intake/withdrawal receipts while `payment_receipts` handles verified payment receipts (no conflicting balances).
- `warehouse_incidents`, `warehouse_devices`, and `warehouse_readings` are deployed in PostgreSQL with constraints, awaiting dedicated operational UI forms.
