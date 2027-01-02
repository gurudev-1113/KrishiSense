# KrishiSense AgriStore — Operator-Approved Cancellation Workflow Design

## 1. Business Rule Enforcement
- **Pending Allocation (not yet approved):** Farmer may withdraw/cancel directly because no `reserved_kg` has been locked.
- **Approved / Confirmed Allocation:** Farmer **must NOT** directly cancel or release capacity. Instead:
  1. Farmer submits a `cancellation_requests` record with a **mandatory non-empty `reason`**.
  2. Allocation status transitions `approved → cancel_requested` (capacity remains reserved until Operator decision).
  3. Only an Operator actively assigned to that allocation's `warehouse_id` (or Platform Admin) can **Approve** or **Reject** the cancellation request.
  4. **On Operator Approval (Single Atomic Transaction):**
     - `cancellation_requests.status = 'approved'`, `reviewed_by_operator_id`, `reviewed_at = NOW()`
     - `booking_allocations.status = 'cancelled'`
     - `warehouse_capacity.reserved_kg = GREATEST(0, reserved_kg - allocation.requested_kg)` (released **only after** commit!)
     - `warehouse_access_logs` records `allocation_cancellation_approved`.
  5. **On Operator Rejection:**
     - `cancellation_requests.status = 'rejected'`, `booking_allocations.status = 'approved'` (remains active; capacity stays reserved).

## 2. State Machine
```text
approved ──(farmer submits reason)──▶ cancel_requested
cancel_requested ──(operator approves)──▶ cancelled  [releases reserved_kg]
cancel_requested ──(operator rejects)──▶ approved   [retains reserved_kg]
```
