# KrishiSense AgriStore — Day 5.1 Schema Reconciliation

This document reconciles the **19 existing tables** in [`agristore_db.py`](../../../agristore_db.py) with the proposed target architecture from Day 5, ensuring **no duplicate tables** are created where an equivalent table already exists.

## 1. Complete Schema Reconciliation Matrix

| Existing Table | Proposed Table | Status | Required Columns (Additions / Reconciliation) | Required Relationships | Migration Requirement |
|---|---|---|---|---|---|
| `warehouses` | `warehouses` | **Exists** | Already complete (`id`, `code` UK, `name`, `location`, `district`, `state`, `status`). | 1:N to `warehouse_zones`, `warehouse_racks`, `warehouse_staff`, `booking_allocations`. | None. |
| `warehouse_zones` | `warehouse_zones` | **Exists** | Add nullable `storage_type_id` FK referencing `storage_types(id)` (keep `storage_type` & `rate_per_kg_day` for backward compatibility). | N:1 to `warehouses`, N:1 to `storage_types`. | Additive `ALTER TABLE` (`storage_type_id`). |
| `warehouse_racks` | `warehouse_racks` | **Exists** | Already complete (`rack_code`, `row_label`, `col_index`, `capacity_kg`, `status`). | N:1 to `warehouses`, `warehouse_zones`. | None. |
| `warehouse_staff` | `warehouse_staff` | **Exists** | Already complete (`warehouse_id`, `krishisense_user_id`, `username`, `role`, `status`). | N:1 to `warehouses`. | None. |
| `warehouse_capacity` | `warehouse_capacity` | **Exists** | Keep `reserved_kg` & `occupied_kg` (equivalent to `reserved_capacity_kg` / `used_capacity_kg` — **do not duplicate**). | 1:1 with `warehouse_zones` via `UNIQUE(warehouse_id, zone_id)`. | Add `FOR UPDATE` locking in `api_intake_allocate`. |
| `warehouse_bookings` | `parent_bookings` + `booking_allocations` | **Needs Split** | `warehouse_bookings` stays intact for legacy/backfill; add `parent_bookings` + `booking_allocations` (`agreed_rate_per_kg_day` snapshot, `legacy_booking_id`). | `parent_bookings` 1:N `booking_allocations`; `booking_allocations` N:1 `warehouses`, `warehouse_zones`. | Create `parent_bookings`, `booking_allocations`, backfill 1:1 from `warehouse_bookings`; add `idx_wh_bookings_wh_status`. |
| *(None)* | `allocation_approvals` | **Missing** | `id`, `allocation_id`, `operator_user_id`, `decision`, `remarks`, `decided_at`. | N:1 to `booking_allocations`. | Create new table. |
| *(None)* | `cancellation_requests` | **Missing** | `id`, `allocation_id`, `requested_by_farmer_id`, `reason`, `status`, `reviewed_by_operator_id`, `reviewed_at`. | N:1 to `booking_allocations`. | Create new table. |
| *(None)* | `farmer_profiles` | **Missing (Optional)** | `id`, `krishisense_user_id` UK, `farmer_ref` UK, `district`, `status`. | 1:1 with external `krishisense_user_id`. | Optional additive table (no auth credentials stored). |
| *(None)* | `storage_types` | **Missing** | `id`, `code` UK, `name`, `description`. | 1:N to `crop_storage_rates`, `warehouse_zones`, `parent_bookings`. | Create + seed 4 types (`ambient`, `cold`, `dry`, `controlled`). |
| *(None)* | `crop_catalogue` | **Missing** | `id`, `crop_code` UK, `name` UK, `category`, `standard_bag_weight_kg`, `max_safe_moisture_pct`, `active`. | 1:N to `crop_varieties`, `crop_storage_rates`, `parent_bookings`. | Create new table. |
| *(None)* | `crop_varieties` | **Missing** | `id`, `crop_id`, `variety_name`, `grade_default`. | N:1 to `crop_catalogue`. | Create new table. |
| *(None)* | `crop_storage_rates` | **Missing** | `id`, `crop_id`, `storage_type_id`, `rate_per_kg_day`, `currency`, `active`, `effective_from`. | N:1 to `crop_catalogue`, `storage_types`. | Create with `UNIQUE(crop_id, storage_type_id)`. |
| *(None)* | `rate_history` | **Missing** | `id`, `rate_id`, `previous_rate`, `new_rate`, `changed_by_admin_id`, `changed_at`. | N:1 to `crop_storage_rates`. | Create new table. |
| `warehouse_intakes` | `warehouse_intakes` | **Exists** | Add nullable `allocation_id` FK referencing `booking_allocations(id)` + `standard_bag_weight_kg` snapshot. | 1:1 with `booking_allocations` / `warehouse_bookings`. | Additive `ALTER TABLE` (`allocation_id`). |
| `storage_inspections` | `storage_inspections` | **Exists** | Already complete (`intake_id`, `lot_id`, `moisture_pct`, `outcome`, `passed`). | N:1 to `warehouse_intakes`, `storage_lots`. | Add `idx_storage_inspections_intake`. |
| `storage_lots` | `storage_lots` | **Exists** | Add nullable `allocation_id` FK; `remaining_quantity_kg` is **authoritative**. | 1:1 with `warehouse_intakes`, N:1 with `warehouse_racks`. | Additive `ALTER TABLE` (`allocation_id`). |
| `storage_items` | `storage_items` | **Exists** | Keep synced with `storage_lots.remaining_quantity_kg` inside intake/withdrawal transactions. | N:1 to `storage_lots`, `warehouse_racks`. | None (sync rule enforced in code). |
| `storage_movements` | `storage_movements` | **Exists** | Already complete (`intake`, `transfer`, `withdrawal`, `adjustment`). | N:1 to `storage_lots`, `warehouses`. | None. |
| `storage_withdrawals` | `storage_withdrawals` | **Exists** | Already complete (`withdrawal_ref`, `lot_id`, `requested_kg`, `released_kg`, `status`, `qr_verified`). | N:1 to `storage_lots`, `warehouses`, `warehouse_zones`, `warehouse_racks`. | Add `idx_storage_wd_lot`. |
| *(None)* | `withdrawal_approvals` | **Missing** | `id`, `withdrawal_id`, `operator_user_id`, `decision`, `remarks`, `decided_at`. | N:1 to `storage_withdrawals`. | Create new table for normalized decision history. |
| `storage_charges` | `storage_charges` | **Exists** | Add nullable `allocation_id` FK referencing `booking_allocations(id)` (Day 6). | N:1 to `storage_lots`, `booking_allocations`. | Additive `ALTER TABLE` in Day 6. |
| `storage_payments` | `storage_payments` | **Exists** | Already complete (`charge_id`, `amount`, `reference_no` UK, `status`). | N:1 to `storage_charges`. | None (Day 7+). |
| *(None)* | `payment_transactions` | **Missing** | `id`, `payment_id`, `gateway_ref` UK, `status`, `recorded_at`. | N:1 to `storage_payments`. | Create in Day 7+ payment phase. |
| `storage_receipts` | `storage_receipts` | **Exists** | Already unified for `intake`, `withdrawal`, and `payment` receipts. | N:1 to `storage_lots`, `warehouse_intakes`, `storage_withdrawals`, `storage_payments`. | Add `idx_storage_receipts_lot`. |
| `warehouse_devices` | `warehouse_devices` | **Exists** | Complete. | N:1 to `warehouses`, `warehouse_zones`. | None. |
| `warehouse_readings` | `warehouse_readings` | **Exists** | Complete. | N:1 to `warehouse_devices`, `warehouses`. | None. |
| `warehouse_incidents` | `warehouse_incidents` | **Exists** | Complete. | N:1 to `warehouses`, `warehouse_zones`, `storage_lots`. | None. |
| `warehouse_access_logs` | `warehouse_access_logs` | **Exists** | Complete. | N:1 to `warehouses`. | None. |
| *(None)* | `notifications` | **Missing** | `id`, `recipient_user_id`, `channel`, `title`, `body`, `is_read`, `created_at`. | Indexed by `recipient_user_id`. | Create in future notification phase. |
| *(None)* | `complaints_disputes` | **Missing** | `id`, `warehouse_id`, `lot_id`, `raised_by_user_id`, `category`, `description`, `status`. | N:1 to `warehouses`, `storage_lots`. | Create in future support phase. |

## 2. Authoritative Quantity & Synchronization Rules
1. **Authoritative Live Lot Quantity:** `storage_lots.remaining_quantity_kg` (`storage_lots.initial_quantity_kg` never changes after intake).
2. **Synchronization with `storage_items`:** Every `storage_lots.remaining_quantity_kg` update (intake creation, partial withdrawal, complete withdrawal) updates `storage_items.quantity_kg` inside the **same PostgreSQL transaction**.
3. **Authoritative Capacity Fields:** `warehouse_capacity.reserved_kg` and `warehouse_capacity.occupied_kg` (no duplicate `used_capacity_kg` / `reserved_capacity_kg` columns will be added). Both booking approval and intake allocation must acquire `SELECT ... FOR UPDATE` locks on `warehouse_capacity` (and `warehouse_racks` on intake) in PostgreSQL.
