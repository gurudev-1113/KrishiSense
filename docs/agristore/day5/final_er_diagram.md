# KrishiSense AgriStore — Day 5.1 Final Reconciled ER Diagram

This reconciled Mermaid ER diagram reflects the **19 existing tables** plus the **proposed additive tables** (`crop_catalogue`, `crop_varieties`, `storage_types`, `crop_storage_rates`, `rate_history`, `parent_bookings`, `booking_allocations`, `allocation_approvals`, `cancellation_requests`, `withdrawal_approvals`) without duplicating `warehouse_capacity` or `storage_lots`.

```mermaid
erDiagram
    WAREHOUSES ||--o{ WAREHOUSE_ZONES : "contains"
    WAREHOUSES ||--o{ WAREHOUSE_RACKS : "houses"
    WAREHOUSES ||--o{ WAREHOUSE_STAFF : "assigned to"
    WAREHOUSES ||--o{ BOOKING_ALLOCATIONS : "receives"
    WAREHOUSES ||--o{ WAREHOUSE_ACCESS_LOGS : "audits"

    STORAGE_TYPES ||--o{ WAREHOUSE_ZONES : "classifies"
    STORAGE_TYPES ||--o{ CROP_STORAGE_RATES : "prices"
    STORAGE_TYPES ||--o{ PARENT_BOOKINGS : "requested for"

    CROP_CATALOGUE ||--o{ CROP_VARIETIES : "has"
    CROP_CATALOGUE ||--o{ CROP_STORAGE_RATES : "priced by"
    CROP_CATALOGUE ||--o{ PARENT_BOOKINGS : "books"
    CROP_STORAGE_RATES ||--o{ RATE_HISTORY : "logs edits"
    CROP_STORAGE_RATES ||--o{ BOOKING_ALLOCATIONS : "snapshots rate"

    WAREHOUSE_ZONES ||--o{ WAREHOUSE_RACKS : "subdivided into"
    WAREHOUSE_ZONES ||--|| WAREHOUSE_CAPACITY : "authoritative capacity"
    WAREHOUSE_ZONES ||--o{ BOOKING_ALLOCATIONS : "targets"

    PARENT_BOOKINGS ||--|{ BOOKING_ALLOCATIONS : "splits into"
    BOOKING_ALLOCATIONS ||--o{ ALLOCATION_APPROVALS : "decision history"
    BOOKING_ALLOCATIONS ||--o{ CANCELLATION_REQUESTS : "operator-approved cancel"
    BOOKING_ALLOCATIONS ||--o| WAREHOUSE_INTAKES : "fulfilled by"
    WAREHOUSE_BOOKINGS ||--o| BOOKING_ALLOCATIONS : "legacy backfill link"

    WAREHOUSE_INTAKES ||--o{ STORAGE_INSPECTIONS : "inspected via"
    WAREHOUSE_INTAKES ||--o| STORAGE_LOTS : "creates"
    WAREHOUSE_RACKS ||--o{ STORAGE_LOTS : "stores"

    STORAGE_LOTS ||--o{ STORAGE_ITEMS : "synced quantity"
    STORAGE_LOTS ||--o{ STORAGE_MOVEMENTS : "movement ledger"
    STORAGE_LOTS ||--o{ STORAGE_WITHDRAWALS : "withdrawn via"
    STORAGE_LOTS ||--o{ STORAGE_CHARGES : "billed via"
    STORAGE_LOTS ||--o{ STORAGE_RECEIPTS : "evidenced by"

    STORAGE_WITHDRAWALS ||--o{ WITHDRAWAL_APPROVALS : "decision history"
    STORAGE_WITHDRAWALS ||--o| STORAGE_RECEIPTS : "issues"
    WAREHOUSE_INTAKES ||--o| STORAGE_RECEIPTS : "issues"
    STORAGE_CHARGES ||--o{ STORAGE_PAYMENTS : "settled by"
    STORAGE_PAYMENTS ||--o| STORAGE_RECEIPTS : "issues"
```
