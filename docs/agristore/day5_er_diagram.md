# KrishiSense AgriStore — Day 5 Complete ER Diagram

This Mermaid ER diagram models the end-to-end AgriStore architecture across User/Access, Warehouse & IoT, Crop & Common Pricing, Multi-Warehouse Booking & Allocations, Intake & Inventory, Withdrawal & Release, and Billing/Payments.

```mermaid
erDiagram
    %% =========================================================
    %% A. USER & ACCESS (External KrishiSense Identity Reference)
    %% =========================================================
    KRISHISENSE_USER_REF {
        integer krishisense_user_id PK "References users.db / primary Supabase auth"
        varchar username
        varchar role "farmer | operator | platform_admin"
    }

    FARMER_PROFILES {
        uuid id PK
        integer krishisense_user_id UK "Unique external user ref"
        varchar farmer_ref UK "Anonymized FRM-XXXX"
        varchar district
        varchar status
        timestamptz created_at
    }

    WAREHOUSE_STAFF {
        uuid id PK
        uuid warehouse_id FK
        integer krishisense_user_id
        varchar username
        varchar role "operator | supervisor | inspector"
        varchar status "active | inactive | suspended"
        timestamptz assigned_at
    }

    WAREHOUSE_ACCESS_LOGS {
        uuid id PK
        uuid warehouse_id FK
        integer actor_user_id
        varchar actor_role
        varchar action
        varchar resource_type
        varchar resource_id
        varchar outcome "allowed | denied | error"
        timestamptz created_at
    }

    %% =========================================================
    %% B. WAREHOUSE, ZONES, RACKS, CAPACITY & IOT
    %% =========================================================
    WAREHOUSES {
        uuid id PK
        varchar code UK
        varchar name
        varchar location
        varchar district
        varchar state
        varchar status "active | inactive | maintenance"
    }

    STORAGE_TYPES {
        uuid id PK
        varchar code UK "ambient | cold | dry | controlled"
        varchar name
        varchar description
    }

    WAREHOUSE_ZONES {
        uuid id PK
        uuid warehouse_id FK
        varchar zone_code
        varchar name
        varchar storage_type FK
        numeric max_capacity_kg
        numeric rate_per_kg_day "Legacy fallback rate"
        varchar status "active | inactive | full"
    }

    WAREHOUSE_RACKS {
        uuid id PK
        uuid warehouse_id FK
        uuid zone_id FK
        varchar rack_code
        varchar row_label
        integer col_index
        numeric capacity_kg
        varchar status "available | partial | full | maintenance"
    }

    WAREHOUSE_CAPACITY {
        uuid id PK
        uuid warehouse_id FK
        uuid zone_id FK "Unique (warehouse_id, zone_id)"
        numeric total_capacity_kg
        numeric reserved_kg "Authoritative reserved"
        numeric occupied_kg "Authoritative occupied"
        timestamptz updated_at
    }

    WAREHOUSE_DEVICES {
        uuid id PK
        uuid warehouse_id FK
        uuid zone_id FK
        varchar device_code UK
        varchar status
    }

    WAREHOUSE_READINGS {
        uuid id PK
        uuid device_id FK
        uuid warehouse_id FK
        numeric temperature_c
        numeric humidity_pct
        numeric moisture_pct
        numeric co2_ppm
        timestamptz recorded_at
    }

    WAREHOUSE_INCIDENTS {
        uuid id PK
        uuid warehouse_id FK
        uuid zone_id FK
        uuid lot_id FK
        varchar severity
        varchar status
    }

    %% =========================================================
    %% C. CROP CATALOGUE & COMMON PRICING (ADMIN-MANAGED)
    %% =========================================================
    CROP_CATALOGUE {
        uuid id PK
        varchar crop_code UK
        varchar name UK
        varchar category
        numeric standard_bag_weight_kg "Admin standard bag weight"
        numeric max_safe_moisture_pct
        boolean active
    }

    CROP_VARIETIES {
        uuid id PK
        uuid crop_id FK
        varchar variety_name
        varchar grade_default
    }

    CROP_STORAGE_RATES {
        uuid id PK
        uuid crop_id FK
        uuid storage_type_id FK "Unique (crop_id, storage_type_id)"
        numeric rate_per_kg_day "Common rate across warehouses"
        varchar currency "INR"
        boolean active
        timestamptz effective_from
    }

    RATE_HISTORY {
        uuid id PK
        uuid rate_id FK
        numeric previous_rate
        numeric new_rate
        integer changed_by_admin_id
        timestamptz changed_at
    }

    %% =========================================================
    %% D. PARENT BOOKINGS, ALLOCATIONS & APPROVALS
    %% =========================================================
    PARENT_BOOKINGS {
        uuid id PK
        varchar parent_booking_ref UK
        integer farmer_user_id
        uuid crop_id FK
        uuid variety_id FK
        uuid storage_type_id FK
        numeric total_requested_kg
        boolean allow_split
        date preferred_start_date
        varchar status "pending | partial | confirmed | cancelled | completed"
        timestamptz created_at
    }

    BOOKING_ALLOCATIONS {
        uuid id PK
        varchar allocation_ref UK
        uuid parent_booking_id FK
        uuid warehouse_id FK
        uuid zone_id FK
        uuid legacy_booking_id FK "Maps to warehouse_bookings"
        numeric requested_kg
        numeric agreed_rate_per_kg_day "Immutable rate snapshot"
        varchar status "pending | approved | rejected | cancel_requested | cancelled | completed"
        integer operator_user_id
        timestamptz approved_at
    }

    ALLOCATION_APPROVALS {
        uuid id PK
        uuid allocation_id FK
        integer operator_user_id
        varchar decision "approved | rejected"
        text remarks
        timestamptz decided_at
    }

    CANCELLATION_REQUESTS {
        uuid id PK
        uuid allocation_id FK
        integer requested_by_farmer_id
        text reason "Mandatory cancellation reason"
        varchar status "pending | approved | rejected"
        integer reviewed_by_operator_id
        timestamptz reviewed_at
    }

    %% =========================================================
    %% E. INTAKE, WEIGHING, INSPECTION, LOTS & MOVEMENTS
    %% =========================================================
    WAREHOUSE_INTAKES {
        uuid id PK
        varchar intake_ref UK
        uuid booking_id UK
        uuid allocation_id FK
        uuid warehouse_id FK
        uuid zone_id FK
        uuid rack_id FK
        integer farmer_user_id
        integer bag_count
        numeric gross_weight_kg
        numeric tare_weight_kg
        numeric net_weight_kg "Authoritative measured weight"
        varchar status
        timestamptz arrived_at
    }

    STORAGE_INSPECTIONS {
        uuid id PK
        uuid intake_id FK
        uuid lot_id FK
        uuid warehouse_id FK
        numeric moisture_pct
        varchar quality_grade
        varchar outcome "accepted | accepted_with_warning | rejected | requires_reinspection"
        boolean passed
        timestamptz inspected_at
    }

    STORAGE_LOTS {
        uuid id PK
        varchar lot_code UK
        varchar lot_qr_token UK "Opaque token, zero PII"
        uuid warehouse_id FK
        uuid zone_id FK
        uuid rack_id FK
        uuid booking_id FK
        uuid intake_id FK
        integer farmer_user_id
        numeric initial_quantity_kg "Preserved original intake"
        numeric remaining_quantity_kg "Authoritative live stock"
        varchar status "active | partial_withdrawn | withdrawn | quarantined"
        timestamptz intake_at "Billing start date (inclusive)"
    }

    STORAGE_ITEMS {
        uuid id PK
        uuid lot_id FK
        uuid rack_id FK
        varchar item_name
        numeric quantity_kg "Synchronized with lot remaining_quantity_kg"
        integer bag_count
    }

    STORAGE_MOVEMENTS {
        uuid id PK
        uuid lot_id FK
        uuid warehouse_id FK
        uuid from_zone_id FK
        uuid to_zone_id FK
        varchar movement_type "intake | transfer | withdrawal | adjustment"
        numeric quantity_kg
        integer operator_user_id
        timestamptz occurred_at
    }

    %% =========================================================
    %% F & G. WITHDRAWALS, BILLING, PAYMENTS & RECEIPTS
    %% =========================================================
    STORAGE_WITHDRAWALS {
        uuid id PK
        varchar withdrawal_ref UK
        uuid lot_id FK
        uuid warehouse_id FK
        uuid zone_id FK
        uuid rack_id FK
        integer farmer_user_id
        numeric requested_kg
        numeric released_kg
        date preferred_date
        varchar status "pending | approved | rejected | ready_for_collection | released | cancelled"
        boolean qr_verified
        timestamptz released_at
    }

    WITHDRAWAL_APPROVALS {
        uuid id PK
        uuid withdrawal_id FK
        integer operator_user_id
        varchar decision "approved | rejected | ready_for_collection"
        text remarks
        timestamptz decided_at
    }

    STORAGE_CHARGES {
        uuid id PK
        uuid lot_id FK
        uuid warehouse_id FK
        integer farmer_user_id
        date billing_start
        date billing_end
        numeric rate_per_kg_day "From allocation rate snapshot"
        numeric total_amount
        varchar status "accruing | invoiced | paid | waived"
    }

    STORAGE_PAYMENTS {
        uuid id PK
        uuid charge_id FK
        integer farmer_user_id
        numeric amount
        varchar payment_method
        varchar reference_no UK
        varchar status "pending | completed | failed | refunded"
    }

    PAYMENT_TRANSACTIONS {
        uuid id PK
        uuid payment_id FK
        varchar gateway_ref UK
        varchar status
        timestamptz recorded_at
    }

    STORAGE_RECEIPTS {
        uuid id PK
        varchar receipt_no UK
        varchar receipt_type "intake | withdrawal | payment"
        uuid payment_id FK "Nullable for intake/withdrawal"
        uuid lot_id FK
        uuid intake_id FK
        uuid withdrawal_id FK
        numeric net_weight_kg
        numeric amount
        timestamptz issued_at
    }

    NOTIFICATIONS {
        uuid id PK
        integer recipient_user_id
        varchar channel "in_app | sms | email"
        varchar title
        text body
        boolean is_read
        timestamptz created_at
    }

    COMPLAINTS_DISPUTES {
        uuid id PK
        uuid warehouse_id FK
        uuid lot_id FK
        integer raised_by_user_id
        varchar category
        text description
        varchar status "open | under_review | resolved | closed"
    }

    %% =========================================================
    %% RELATIONSHIPS
    %% =========================================================
    KRISHISENSE_USER_REF ||--o| FARMER_PROFILES : "maps to"
    KRISHISENSE_USER_REF ||--o{ WAREHOUSE_STAFF : "assigned as"
    KRISHISENSE_USER_REF ||--o{ PARENT_BOOKINGS : "places"

    WAREHOUSES ||--o{ WAREHOUSE_ZONES : "contains"
    WAREHOUSES ||--o{ WAREHOUSE_RACKS : "houses"
    WAREHOUSES ||--o{ WAREHOUSE_STAFF : "staffed by"
    WAREHOUSES ||--o{ WAREHOUSE_DEVICES : "monitors"
    WAREHOUSES ||--o{ WAREHOUSE_ACCESS_LOGS : "audits"
    WAREHOUSES ||--o{ BOOKING_ALLOCATIONS : "receives"

    WAREHOUSE_ZONES ||--o{ WAREHOUSE_RACKS : "subdivided into"
    WAREHOUSE_ZONES ||--|| WAREHOUSE_CAPACITY : "tracked by"
    WAREHOUSE_ZONES ||--o{ BOOKING_ALLOCATIONS : "targets"

    CROP_CATALOGUE ||--o{ CROP_VARIETIES : "has"
    CROP_CATALOGUE ||--o{ CROP_STORAGE_RATES : "priced by"
    STORAGE_TYPES ||--o{ CROP_STORAGE_RATES : "defines rate for"
    CROP_STORAGE_RATES ||--o{ RATE_HISTORY : "audits changes"
    CROP_STORAGE_RATES ||--o{ BOOKING_ALLOCATIONS : "snapshots rate to"

    PARENT_BOOKINGS ||--|{ BOOKING_ALLOCATIONS : "splits into"
    BOOKING_ALLOCATIONS ||--o{ ALLOCATION_APPROVALS : "reviewed in"
    BOOKING_ALLOCATIONS ||--o{ CANCELLATION_REQUESTS : "cancelled via"
    BOOKING_ALLOCATIONS ||--o| WAREHOUSE_INTAKES : "fulfilled by"

    WAREHOUSE_INTAKES ||--o{ STORAGE_INSPECTIONS : "inspected by"
    WAREHOUSE_INTAKES ||--o| STORAGE_LOTS : "creates"
    WAREHOUSE_RACKS ||--o{ STORAGE_LOTS : "stores"

    STORAGE_LOTS ||--o{ STORAGE_ITEMS : "tracks"
    STORAGE_LOTS ||--o{ STORAGE_MOVEMENTS : "logs"
    STORAGE_LOTS ||--o{ STORAGE_WITHDRAWALS : "withdrawn via"
    STORAGE_LOTS ||--o{ STORAGE_CHARGES : "billed via"
    STORAGE_LOTS ||--o{ STORAGE_RECEIPTS : "evidenced by"
    STORAGE_LOTS ||--o{ WAREHOUSE_INCIDENTS : "linked to"
    STORAGE_LOTS ||--o{ COMPLAINTS_DISPUTES : "disputed in"

    STORAGE_WITHDRAWALS ||--o{ WITHDRAWAL_APPROVALS : "approved via"
    STORAGE_WITHDRAWALS ||--o| STORAGE_RECEIPTS : "issues"
    WAREHOUSE_INTAKES ||--o| STORAGE_RECEIPTS : "issues"

    STORAGE_CHARGES ||--o{ STORAGE_PAYMENTS : "settled by"
    STORAGE_PAYMENTS ||--o{ PAYMENT_TRANSACTIONS : "attempts"
    STORAGE_PAYMENTS ||--o| STORAGE_RECEIPTS : "issues"

    WAREHOUSE_DEVICES ||--o{ WAREHOUSE_READINGS : "streams"
```
