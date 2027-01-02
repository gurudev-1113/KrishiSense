# KrishiSense AgriStore — Booking Migration Design (`warehouse_bookings` → Parent & Allocations)

## 1. Objective
Transition cleanly from single-warehouse `warehouse_bookings` to multi-warehouse split bookings (`parent_bookings` + `booking_allocations` + `allocation_approvals` + `cancellation_requests`) while **preserving 100% of existing booking records, intakes, lots, and receipts**.

## 2. Target Tables
- **`parent_bookings`:** Farmer's top-level request (`parent_booking_ref`, `farmer_user_id`, `crop_id`, `variety_id`, `storage_type_id`, `total_requested_kg`, `allow_split`, `preferred_start_date`, `status`).
- **`booking_allocations`:** Per-warehouse slice (`allocation_ref`, `parent_booking_id` FK, `warehouse_id` FK, `zone_id` FK, `legacy_booking_id` FK nullable, `requested_kg`, `agreed_rate_per_kg_day`, `status`, `operator_user_id`, `approved_at`).
  - **Invariant:** `SUM(booking_allocations.requested_kg) == parent_bookings.total_requested_kg`.
  - **Independent Lifecycle:** Each allocation is approved/rejected independently by that warehouse's assigned operator. One rejected allocation never cancels or corrupts sibling allocations.
- **`allocation_approvals`:** Immutable decision log (`allocation_id`, `operator_user_id`, `decision`, `remarks`, `decided_at`).

## 3. Backfill Strategy for Existing `warehouse_bookings`
Every existing row `b` in `warehouse_bookings` is preserved untouched and mapped 1:1 into:
1. **One `parent_bookings` row:**
   - `parent_booking_ref = 'PB-' || b.booking_ref`
   - `total_requested_kg = b.requested_kg`, `allow_split = FALSE`
   - `preferred_start_date = b.start_date`, `status = b.status`
2. **One `booking_allocations` row:**
   - `allocation_ref = 'AL-' || b.booking_ref`
   - `legacy_booking_id = b.id`, `warehouse_id = b.warehouse_id`, `zone_id = b.zone_id`, `requested_kg = b.requested_kg`
   - `agreed_rate_per_kg_day` copied from `warehouse_zones.rate_per_kg_day` (default `0.50`)
   - `status`: `'confirmed'` → `'approved'`, others mapped 1:1 (`'pending'`, `'cancelled'`, `'completed'`).
3. **Link existing `warehouse_intakes` & `storage_lots`:** Set `allocation_id` via `WHERE booking_id = b.id` (nullable FK, non-destructive).
