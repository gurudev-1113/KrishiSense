# KrishiSense AgriStore — Data Dictionary

All primary keys use `UUID DEFAULT gen_random_uuid()` (PostgreSQL) and `TEXT` UUIDs (SQLite isolated test mirror).

## 1. Existing Implemented Tables (19 Tables)

| Table | Purpose | Key Columns & Types | Constraints & Indexes |
|---|---|---|---|
| `warehouses` | Warehouse master | `id` (UUID PK), `code` (VARCHAR(40) UK), `name`, `location`, `district`, `state`, `status` | `CHECK (status IN ('active','inactive','maintenance'))` |
| `warehouse_zones` | Storage zones | `id` (UUID PK), `warehouse_id` (FK), `zone_code`, `name`, `storage_type`, `max_capacity_kg` (NUMERIC(14,2)), `rate_per_kg_day` (NUMERIC(10,4)), `status` | `UNIQUE(warehouse_id, zone_code)`, `idx_wh_zones_wh` |
| `warehouse_racks` | Rack grid positions | `id` (UUID PK), `warehouse_id` (FK), `zone_id` (FK), `rack_code`, `row_label`, `col_index`, `capacity_kg`, `status` | `UNIQUE(zone_id, rack_code)`, `idx_wh_racks_wh_zone` |
| `warehouse_staff` | Operator assignments | `id` (UUID PK), `warehouse_id` (FK), `krishisense_user_id` (INT), `username`, `role`, `status` | `UNIQUE(warehouse_id, krishisense_user_id)`, `idx_wh_staff_user` |
| `warehouse_capacity` | Live zone capacity | `id` (UUID PK), `warehouse_id` (FK), `zone_id` (FK), `total_capacity_kg`, `reserved_kg`, `occupied_kg` | `CHECK (reserved_kg + occupied_kg <= total_capacity_kg)`, `UNIQUE(warehouse_id, zone_id)` |
| `warehouse_bookings` | Single-warehouse bookings | `id` (UUID PK), `booking_ref` (UK), `warehouse_id` (FK), `zone_id` (FK), `farmer_user_id`, `commodity`, `requested_kg`, `start_date`, `end_date`, `status` | `CHECK (requested_kg > 0)`, `idx_wh_bookings_farmer` |
| `warehouse_intakes` | Arrival & weighing | `id` (UUID PK), `intake_ref` (UK), `booking_id` (UK FK), `warehouse_id` (FK), `zone_id` (FK), `rack_id` (FK), `farmer_user_id`, `gross_weight_kg`, `tare_weight_kg`, `net_weight_kg`, `excess_exception`, `status` | `CHECK (net_weight_kg > 0)`, `idx_wh_intakes_wh_status` |
| `storage_lots` | Authoritative lot inventory | `id` (UUID PK), `lot_code` (UK), `lot_qr_token` (UK), `warehouse_id` (FK), `zone_id` (FK), `rack_id` (FK), `booking_id` (FK), `intake_id` (FK), `farmer_user_id`, `commodity`, `initial_quantity_kg`, `remaining_quantity_kg`, `status`, `intake_at` | `idx_storage_lots_farmer`, `idx_storage_lots_wh`, `idx_storage_lots_rack` |
| `storage_items` | Rack-level item breakdown | `id` (UUID PK), `lot_id` (FK), `rack_id` (FK), `item_name`, `quantity_kg`, `bag_count`, `moisture_pct` | `CHECK (quantity_kg >= 0)`, `idx_storage_items_lot`, `idx_storage_items_rack` |
| `storage_movements` | Immutable ledger | `id` (UUID PK), `lot_id` (FK), `warehouse_id` (FK), `from_zone_id` (FK), `to_zone_id` (FK), `movement_type`, `quantity_kg`, `operator_user_id`, `occurred_at` | `CHECK (movement_type IN ('intake','transfer','withdrawal','adjustment'))`, `idx_storage_movements_lot` |
| `storage_inspections` | Quality inspection | `id` (UUID PK), `lot_id` (FK nullable), `intake_id` (FK), `warehouse_id` (FK), `moisture_pct`, `quality_grade`, `outcome`, `passed`, `remarks` | `CHECK (moisture_pct BETWEEN 0 AND 100)` |
| `storage_withdrawals` | Withdrawal workflow | `id` (UUID PK), `withdrawal_ref` (UK), `lot_id` (FK), `warehouse_id` (FK), `zone_id` (FK), `rack_id` (FK), `farmer_user_id`, `requested_kg`, `released_kg`, `preferred_date`, `status`, `qr_verified`, `released_at` | `CHECK (requested_kg > 0)`, `idx_storage_wd_farmer`, `idx_storage_wd_wh` |
| `warehouse_devices` | IoT nodes | `id` (UUID PK), `warehouse_id` (FK), `zone_id` (FK), `device_code` (UK), `device_type`, `status` | `CHECK (status IN ('online','offline','maintenance'))` |
| `warehouse_readings` | IoT telemetry | `id` (UUID PK), `device_id` (FK), `warehouse_id` (FK), `temperature_c`, `humidity_pct`, `moisture_pct`, `co2_ppm`, `recorded_at` | `idx_wh_readings_wh_ts` |
| `storage_charges` | Billing ledger (Day 6+) | `id` (UUID PK), `lot_id` (FK), `warehouse_id` (FK), `farmer_user_id`, `billing_start`, `billing_end`, `rate_per_kg_day`, `total_amount`, `currency`, `status` | `CHECK (rate_per_kg_day >= 0)`, `idx_storage_charges_farmer` |
| `storage_payments` | Payment records (Day 6+) | `id` (UUID PK), `charge_id` (FK), `farmer_user_id`, `amount`, `payment_method`, `reference_no` (UK), `status`, `paid_at` | `CHECK (amount > 0)` |
| `storage_receipts` | Unified receipts | `id` (UUID PK), `receipt_no` (UK), `receipt_type`, `payment_id` (FK nullable), `lot_id` (FK), `intake_id` (FK), `withdrawal_id` (FK), `farmer_user_id`, `net_weight_kg`, `amount` | `CHECK (amount >= 0)` |
| `warehouse_incidents` | Incident tracking | `id` (UUID PK), `warehouse_id` (FK), `zone_id` (FK), `lot_id` (FK), `severity`, `category`, `description`, `status` | `CHECK (severity IN ('low','medium','high','critical'))` |
| `warehouse_access_logs` | Security audit log | `id` (UUID PK), `warehouse_id` (FK nullable), `actor_user_id`, `actor_role`, `action`, `resource_type`, `resource_id`, `outcome`, `ip_address`, `created_at` | `idx_wh_access_logs_actor` |

## 2. Proposed Pre-Billing Additions (Day 5 Design)

| Table | Purpose | Key Columns |
|---|---|---|
| `farmer_profiles` | Non-credential farmer metadata | `id` (UUID PK), `krishisense_user_id` (INT UK), `farmer_ref` (VARCHAR(24) UK), `district`, `status` |
| `storage_types` | Standardized storage categories | `id` (UUID PK), `code` (UK), `name`, `description` |
| `crop_catalogue` | Supported crops & standard bag weight | `id` (UUID PK), `crop_code` (UK), `name` (UK), `category`, `standard_bag_weight_kg` (>0), `max_safe_moisture_pct` |
| `crop_varieties` | Crop varieties | `id` (UUID PK), `crop_id` (FK), `variety_name`, `grade_default` |
| `crop_storage_rates` | Admin common rate per crop + storage type | `id` (UUID PK), `crop_id` (FK), `storage_type_id` (FK), `rate_per_kg_day` (>=0), `currency`, `active`, `UNIQUE(crop_id, storage_type_id)` |
| `rate_history` | Immutable pricing audit trail | `id` (UUID PK), `rate_id` (FK), `previous_rate`, `new_rate`, `changed_by_admin_id`, `changed_at` |
| `parent_bookings` | Farmer parent crop booking | `id` (UUID PK), `parent_booking_ref` (UK), `farmer_user_id`, `crop_id` (FK), `storage_type_id` (FK), `total_requested_kg` (>0), `allow_split` (BOOL), `status` |
| `booking_allocations` | Per-warehouse split allocation + rate snapshot | `id` (UUID PK), `allocation_ref` (UK), `parent_booking_id` (FK), `warehouse_id` (FK), `zone_id` (FK), `requested_kg` (>0), `agreed_rate_per_kg_day` (>=0), `status` |
| `allocation_approvals` | Operator approval history | `id` (UUID PK), `allocation_id` (FK), `operator_user_id`, `decision`, `remarks`, `decided_at` |
| `cancellation_requests` | Operator-reviewed cancellation with reason | `id` (UUID PK), `allocation_id` (FK), `requested_by_farmer_id`, `reason` (NOT NULL), `status`, `reviewed_by_operator_id` |
| `withdrawal_approvals` | Withdrawal decision history | `id` (UUID PK), `withdrawal_id` (FK), `operator_user_id`, `decision`, `remarks`, `decided_at` |
| `payment_transactions` | Gateway attempt ledger | `id` (UUID PK), `payment_id` (FK), `gateway_ref` (UK), `status`, `recorded_at` |
| `notifications` | Farmer/Operator alerts | `id` (UUID PK), `recipient_user_id`, `channel`, `title`, `body`, `is_read` |
| `complaints_disputes` | Post-intake disputes | `id` (UUID PK), `warehouse_id` (FK), `lot_id` (FK), `raised_by_user_id`, `category`, `description`, `status` |
