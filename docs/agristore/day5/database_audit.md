# KrishiSense AgriStore — Day 5 Database Audit

**Audit Date:** 2026-12-31  
**Branch:** `agristore-foundation` (`main` untouched)  
**Scope:** Full inspection of [`db.py`](file:///C:/Users/GURUDEV/.gemini/antigravity/worktrees/KrishiSense/checkout_main_run/db.py), [`agristore_db.py`](file:///C:/Users/GURUDEV/.gemini/antigravity/worktrees/KrishiSense/checkout_main_run/agristore_db.py), [`blueprints/warehouse_module.py`](file:///C:/Users/GURUDEV/.gemini/antigravity/worktrees/KrishiSense/checkout_main_run/blueprints/warehouse_module.py), and [`app.py`](file:///C:/Users/GURUDEV/.gemini/antigravity/worktrees/KrishiSense/checkout_main_run/app.py).

---

## 1. Current Database Configuration & Isolation
- **Primary KrishiSense AI Database (`db.py`):** Uses `DATABASE_URL` (PostgreSQL via `psycopg2` pool) with automatic SQLite3 fallback (`users.db`, `prices.db`, `telemetry.db`) when `DATABASE_URL` is unset.
- **Dedicated AgriStore Database (`agristore_db.py`):** Uses `AGRISTORE_SUPABASE_URL`, `AGRISTORE_SUPABASE_ANON_KEY`, and `AGRISTORE_DATABASE_URL` targeting the separate Supabase PostgreSQL project (`zwljmpatvkbwpooqehkn`).
- **Isolation Check (`PASS`):** `_assert_isolated_from_krishisense()` raises `AgriStoreConfigError` if `AGRISTORE_DATABASE_URL` is unset or equals `DATABASE_URL`. No silent fallback to KrishiSense AI's DB exists. QA tests use `AGRISTORE_TEST_SQLITE_PATH` in isolated temp directories.

## 2. Existing AgriStore Tables (19 Tables Observed)
1. `warehouses` — Warehouse master (`id`, `code` UNIQUE, `name`, `location`, `district`, `state`, `status`).
2. `warehouse_zones` — Storage zones (`id`, `warehouse_id` FK, `zone_code`, `name`, `storage_type`, `max_capacity_kg`, `rate_per_kg_day`, `status`, UNIQUE `(warehouse_id, zone_code)`).
3. `warehouse_racks` — Rack grid locations (`id`, `warehouse_id` FK, `zone_id` FK, `rack_code`, `row_label`, `col_index`, `capacity_kg`, `status`, UNIQUE `(zone_id, rack_code)`).
4. `warehouse_staff` — Operator assignments (`id`, `warehouse_id` FK, `krishisense_user_id`, `username`, `role`, `status`, UNIQUE `(warehouse_id, krishisense_user_id)`).
5. `warehouse_capacity` — Zone capacity tracking (`id`, `warehouse_id` FK, `zone_id` FK, `total_capacity_kg`, `reserved_kg`, `occupied_kg`, `CHECK (reserved_kg + occupied_kg <= total_capacity_kg)`, UNIQUE `(warehouse_id, zone_id)`).
6. `warehouse_bookings` — Single-warehouse bookings (`id`, `booking_ref` UNIQUE, `warehouse_id` FK, `zone_id` FK, `farmer_user_id`, `commodity`, `requested_kg`, `start_date`, `end_date`, `status`).
7. `warehouse_intakes` — Arrival & weighing (`id`, `intake_ref` UNIQUE, `booking_id` UNIQUE FK, `warehouse_id` FK, `zone_id` FK, `rack_id` FK, `farmer_user_id`, `operator_user_id`, `product_name`, `product_category`, `vehicle_ref`, `bag_count`, `gross_weight_kg`, `tare_weight_kg`, `net_weight_kg`, `excess_exception`, `excess_reason`, `status`).
8. `storage_lots` — Authoritative lot inventory (`id`, `lot_code` UNIQUE, `lot_qr_token` UNIQUE, `warehouse_id` FK, `zone_id` FK, `rack_id` FK, `booking_id` FK, `intake_id` FK, `farmer_user_id`, `commodity`, `product_category`, `variety`, `grade`, `initial_quantity_kg`, `remaining_quantity_kg`, `inspection_id`, `created_by_operator_id`, `status`, `intake_at`).
9. `storage_items` — Item-level breakdown (`id`, `lot_id` FK, `rack_id` FK, `item_name`, `quantity_kg`, `bag_count`, `unit_weight_kg`, `moisture_pct`).
10. `storage_movements` — Immutable movement ledger (`id`, `lot_id` FK, `warehouse_id` FK, `from_zone_id` FK, `to_zone_id` FK, `movement_type`, `quantity_kg`, `operator_user_id`, `notes`, `occurred_at`).
11. `storage_inspections` — Quality inspection records (`id`, `lot_id` FK nullable, `intake_id` FK, `warehouse_id` FK, `inspector_user_id`, `moisture_pct`, `pest_status`, `quality_grade`, `quality_condition`, `visible_damage`, `contamination_notes`, `outcome`, `passed`, `remarks`).
12. `storage_withdrawals` — Withdrawal & release workflow (`id`, `withdrawal_ref` UNIQUE, `lot_id` FK, `warehouse_id` FK, `zone_id` FK, `rack_id` FK, `farmer_user_id`, `farmer_name`, `requested_kg`, `released_kg`, `preferred_date`, `farmer_notes`, `status`, `rejection_reason`, `operator_user_id`, `operator_name`, `qr_verified`, `approved_at`, `ready_at`, `released_at`).
13. `warehouse_devices` — IoT devices (`id`, `warehouse_id` FK, `zone_id` FK, `device_code` UNIQUE, `device_type`, `status`).
14. `warehouse_readings` — IoT telemetry (`id`, `device_id` FK, `warehouse_id` FK, `temperature_c`, `humidity_pct`, `moisture_pct`, `co2_ppm`, `recorded_at`).
15. `storage_charges` — Future billing table (`id`, `lot_id` FK, `warehouse_id` FK, `farmer_user_id`, `billing_start`, `billing_end`, `rate_per_kg_day`, `total_amount`, `currency`, `status`).
16. `storage_payments` — Future payment table (`id`, `charge_id` FK, `farmer_user_id`, `amount`, `payment_method`, `reference_no` UNIQUE, `status`, `paid_at`).
17. `storage_receipts` — Unified intake/withdrawal/payment receipts (`id`, `receipt_no` UNIQUE, `receipt_type`, `payment_id` FK nullable, `lot_id` FK, `intake_id` FK, `withdrawal_id` FK, `warehouse_id` FK, `zone_id` FK, `rack_id` FK, `farmer_user_id`, `net_weight_kg`, `inspection_status`, `operator_ref`, `amount`).
18. `warehouse_incidents` — Incident reports (`id`, `warehouse_id` FK, `zone_id` FK, `lot_id` FK, `reported_by_user_id`, `severity`, `category`, `description`, `status`).
19. `warehouse_access_logs` — Security & workflow audit trail (`id`, `warehouse_id` FK, `actor_user_id`, `actor_role`, `action`, `resource_type`, `resource_id`, `outcome`, `ip_address`, `created_at`).

## 3. Issues & Gaps Identified

| # | Category | Finding | Severity | Recommended Resolution |
|---|---|---|---|---|
| 1 | Multi-Warehouse Booking | `warehouse_bookings` binds 1 booking to 1 warehouse; does not yet split a parent crop booking across multiple warehouses. | High | Add `parent_bookings`, `booking_allocations`, `allocation_approvals`, `cancellation_requests`. |
| 2 | Centralized Pricing & Bag Weights | `rate_per_kg_day` is currently per-zone on `warehouse_zones`; no `crop_catalogue`, `crop_storage_rates`, `rate_history`, or `standard_bag_weight_kg`. | High | Add crop/storage-type rate tables and freeze `agreed_rate_per_kg_day` snapshot on `booking_allocations`. |
| 3 | Duplicate Quantity Fields | `storage_lots.remaining_quantity_kg` and `storage_items.quantity_kg` both store live stock. | Medium | Document `storage_lots.remaining_quantity_kg` as authoritative; keep `storage_items.quantity_kg` synced inside transactions. |
| 4 | Row Locking on Allocation | `api_booking_decision` uses `FOR UPDATE`, whereas `api_intake_allocate` reads `warehouse_capacity` without `FOR UPDATE` in PostgreSQL. | Medium | Add `FOR UPDATE` on `warehouse_capacity` and `warehouse_racks` in PostgreSQL allocation queries. |
| 5 | Missing Indexes & FKs | Missing indexes on `warehouse_bookings(warehouse_id, status)`, `storage_withdrawals(lot_id)`, `storage_receipts(lot_id)`, `storage_inspections(intake_id)`. | Low | Add `CREATE INDEX IF NOT EXISTS` in Day 6 pre-billing migration. |
| 6 | RLS on Supabase | Tables use direct backend PostgreSQL connections; Supabase RLS policies are not yet enabled for `anon`/publishable key defense-in-depth. | Medium | Enable RLS with deny-all default for `anon` role on all AgriStore tables. |
| 7 | Cancellation Approval | Currently farmers can cancel `confirmed` bookings immediately (`api_farmer_cancel_booking`). Agreed business rule requires Operator approval + mandatory reason for confirmed bookings. | Medium | Introduce `cancellation_requests` table and require Operator decision before releasing `reserved_kg`. |
