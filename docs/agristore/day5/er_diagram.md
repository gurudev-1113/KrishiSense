# KrishiSense AgriStore — ER Diagram

See also [`day5_er_diagram.md`](../day5_er_diagram.md).

## Main Operational & Pricing Flows
1. **Core Storage Flow:** `Farmer → Parent Booking → Booking Allocations → Warehouse → Operator Approval → Capacity Reservation → Intake → Storage Lot → Inventory Movements → Withdrawal → Receipt`
2. **Pricing Flow:** `Crop + Storage Type → Common Rate → Rate Snapshot on Booking Allocation → Storage Charges`

```mermaid
erDiagram
    WAREHOUSES ||--o{ WAREHOUSE_ZONES : "contains"
    WAREHOUSES ||--o{ WAREHOUSE_RACKS : "houses"
    WAREHOUSES ||--o{ WAREHOUSE_STAFF : "staffed by"
    WAREHOUSES ||--o{ BOOKING_ALLOCATIONS : "receives"
    WAREHOUSE_ZONES ||--o{ WAREHOUSE_RACKS : "contains"
    WAREHOUSE_ZONES ||--|| WAREHOUSE_CAPACITY : "tracked by"

    CROP_CATALOGUE ||--o{ CROP_VARIETIES : "has"
    CROP_CATALOGUE ||--o{ CROP_STORAGE_RATES : "priced by"
    STORAGE_TYPES ||--o{ CROP_STORAGE_RATES : "applies to"
    CROP_STORAGE_RATES ||--o{ RATE_HISTORY : "audits"
    CROP_STORAGE_RATES ||--o{ BOOKING_ALLOCATIONS : "snapshots rate"

    PARENT_BOOKINGS ||--|{ BOOKING_ALLOCATIONS : "splits into"
    BOOKING_ALLOCATIONS ||--o{ ALLOCATION_APPROVALS : "approved by"
    BOOKING_ALLOCATIONS ||--o{ CANCELLATION_REQUESTS : "cancelled via"
    BOOKING_ALLOCATIONS ||--o| WAREHOUSE_INTAKES : "fulfilled by"

    WAREHOUSE_INTAKES ||--o{ STORAGE_INSPECTIONS : "inspected by"
    WAREHOUSE_INTAKES ||--o| STORAGE_LOTS : "creates"
    WAREHOUSE_RACKS ||--o{ STORAGE_LOTS : "stores"

    STORAGE_LOTS ||--o{ STORAGE_ITEMS : "tracks"
    STORAGE_LOTS ||--o{ STORAGE_MOVEMENTS : "logs"
    STORAGE_LOTS ||--o{ STORAGE_WITHDRAWALS : "withdrawn via"
    STORAGE_LOTS ||--o{ STORAGE_CHARGES : "billed via"
    STORAGE_WITHDRAWALS ||--o{ WITHDRAWAL_APPROVALS : "approved by"
    STORAGE_WITHDRAWALS ||--o| STORAGE_RECEIPTS : "issues"
    WAREHOUSE_INTAKES ||--o| STORAGE_RECEIPTS : "issues"
    STORAGE_CHARGES ||--o{ STORAGE_PAYMENTS : "settled by"
    STORAGE_PAYMENTS ||--o{ PAYMENT_TRANSACTIONS : "attempts"
    STORAGE_PAYMENTS ||--o| STORAGE_RECEIPTS : "issues"
```
