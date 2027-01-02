# Day 9 Database Changes (`agristore_db.py`)

All additions are non-destructive (`CREATE TABLE IF NOT EXISTS` + `CREATE INDEX IF NOT EXISTS`) across both PostgreSQL/Supabase and SQLite:

1. **`payment_allocations`**
   - `id`, `payment_id` (FK -> `storage_payments`), `charge_id` (FK -> `storage_charges`), `allocated_amount` (`CHECK > 0`), `allocation_status` (`applied` | `reversed`), `created_at`, `UNIQUE(payment_id, charge_id)`.
2. **`webhook_events`**
   - `id`, `event_id` (`UNIQUE`), `gateway_provider`, `event_type`, `gateway_order_id`, `gateway_payment_id`, `signature_valid`, `processing_status` (`received` | `processed` | `duplicate` | `ignored` | `failed`), `payload_json`, `received_at`.
3. **`refund_transactions`**
   - `id`, `refund_ref` (`UNIQUE`), `payment_id` (FK -> `storage_payments`), `charge_id` (FK -> `storage_charges`), `warehouse_id` (FK -> `warehouses`), `farmer_user_id`, `requested_by`, `approved_by`, `refund_method` (`gateway` | `cash`), `amount` (`CHECK > 0`), `currency`, `reason`, `status` (`requested` | `approved` | `rejected` | `processed`), `gateway_refund_id`, `decision_notes`, `requested_at`, `decided_at`, `processed_at`.
