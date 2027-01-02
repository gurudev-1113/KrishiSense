# KrishiSense AgriStore — Day 6 Database Changes

All changes were applied non-destructively in `agristore_db.py` (PostgreSQL/Supabase & SQLite test schema) and verified via `init_agristore_db()` against Supabase (32 tables initialized).

## New Tables
1. **`storage_billing_agreements`**:
   - Stores immutable intake snapshot (`lot_id UNIQUE`, `intake_id`, `warehouse_id`, `farmer_user_id`, `crop_name`, `storage_type`, `standard_bag_weight_kg`, `rate_per_bag_day`, `initial_bags`, `current_billable_bags`, `deposit_date`, `expected_end_date`, `final_end_date`, `status`).
2. **`storage_charge_periods`**:
   - Ledger of non-overlapping charge segments (`agreement_id`, `lot_id`, `period_start`, `period_end`, `billable_days`, `billable_bags`, `rate_per_bag_day`, `amount`, `period_type`, `is_estimate`, `status`).
   - Enforces `UNIQUE(lot_id, period_start, period_end, period_type)` at the database level to prevent duplicate billing.
3. **`storage_extensions`**:
   - Tracks farmer extension requests and operator decisions (`extension_ref UNIQUE`, `lot_id`, `agreement_id`, `warehouse_id`, `farmer_user_id`, `current_end_date`, `requested_end_date`, `reason`, `status`, `operator_user_id`, `decision_notes`, `decided_at`).

## Non-Destructive Column Additions
- `crop_storage_rates.rate_per_bag_day`
- `booking_allocations.agreed_rate_per_bag_day`
- `storage_lots.remaining_bags`
- `storage_withdrawals.withdrawn_bags`
- `storage_charges.rate_per_bag_day`, `billable_bags`, `billable_days`, `is_estimate`
