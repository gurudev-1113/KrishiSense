# KrishiSense AgriStore — Day 5 Database Architecture

## 1. Strict Database Isolation Architecture
- **KrishiSense AI Project (`DATABASE_URL` / SQLite):** Owns user authentication (`users`), Farmer Identity QR, ML price history, crop recommendations, disease scans, and pot IoT telemetry. **Never modified by AgriStore.**
- **KrishiSense AgriStore Project (`AGRISTORE_DATABASE_URL`):** Dedicated Supabase PostgreSQL project (`zwljmpatvkbwpooqehkn`) owning all warehouse, booking, intake, lot, withdrawal, audit, and future billing/payment data.
- **Identity Linking Without Credential Duplication:** AgriStore references `krishisense_user_id` (integer user ID from KrishiSense auth) and stores only anonymized `FRM-XXXX` references in public/QR surfaces. Passwords and auth tokens are never duplicated in AgriStore.

## 2. Table Responsibilities by Functional Group

| Group | Tables (Existing + Proposed) | Responsibility |
|---|---|---|
| **A. User & Access** | `farmer_profiles` (proposed), `warehouse_staff`, `warehouse_access_logs` | Role assignments, active warehouse scoping, and security audit trail. |
| **B. Warehouse & IoT** | `warehouses`, `warehouse_zones`, `warehouse_racks`, `warehouse_capacity`, `warehouse_devices`, `warehouse_readings`, `warehouse_incidents` | Physical hierarchy, live capacity counters, rack grid, environmental telemetry. |
| **C. Crop & Common Pricing** | `storage_types`, `crop_catalogue`, `crop_varieties`, `crop_storage_rates`, `rate_history` (proposed) | Admin-defined standard bag weights and common `₹/kg/day` rates per crop + storage type. |
| **D. Booking & Allocation** | `parent_bookings`, `booking_allocations`, `allocation_approvals`, `cancellation_requests` (proposed; bridging `warehouse_bookings`) | Parent crop requests split across one or more warehouses with independent approval, rate snapshot, and cancellation approval. |
| **E. Intake & Inventory** | `warehouse_intakes`, `storage_inspections`, `storage_lots`, `storage_items`, `storage_movements` | Weighing (gross/tare/net), quality inspection, lot creation, opaque Lot QR, and immutable movement ledger. |
| **F. Withdrawals** | `storage_withdrawals`, `withdrawal_approvals` (proposed) | Partial/full withdrawal requests, QR-verified release, and printable release receipts. |
| **G. Future Billing & Support** | `storage_charges`, `storage_payments`, `payment_transactions` (proposed), `storage_receipts`, `notifications` (proposed), `complaints_disputes` (proposed) | Day 6+ storage billing (inclusive of deposit day, starting after physical intake), payment gateway ledger, and disputes. |

## 3. Authoritative Fields & Synchronization Rules
1. **Live Lot Quantity:** `storage_lots.remaining_quantity_kg` is authoritative (`storage_lots.initial_quantity_kg` is immutable). `storage_items.quantity_kg` is updated inside the same transaction on intake and withdrawal.
2. **Zone Capacity:** `warehouse_capacity.reserved_kg` and `warehouse_capacity.occupied_kg` are authoritative, protected by `CHECK (reserved_kg + occupied_kg <= total_capacity_kg)` and `FOR UPDATE` row locks.
3. **Physical Weight vs. Standard Bag Weight:** `crop_catalogue.standard_bag_weight_kg` is an advisory Admin reference; `warehouse_intakes.net_weight_kg` (`gross - tare`) is authoritative for physical inventory and billing.
4. **Pricing Snapshot:** `booking_allocations.agreed_rate_per_kg_day` captures the active `crop_storage_rates.rate_per_kg_day` at booking/approval time so future rate edits in `rate_history` never alter existing contracts.
