# KrishiSense AgriStore — Day 7 Payment Database Changes

Verified via `agristore_db.init_agristore_db()` against isolated AgriStore Supabase PostgreSQL (`initialized: True`, `table_count: 35`). Original KrishiSense AI database was not modified.

## New Tables
1. **`payment_transactions`**:
   - Stores every gateway attempt/event (`initiated`, `pending`, `successful`, `failed`, `cancelled`, `expired`, `refunded`) with `idempotency_key UNIQUE`, `gateway_order_id`, `gateway_payment_id`, `gateway_signature`, and `raw_status_note`.
2. **`cash_collections`**:
   - Tracks warehouse cash collection requests (`payment_id UNIQUE`, `cash_collection_ref UNIQUE`, `warehouse_id`, `farmer_user_id`, `operator_user_id`, `amount_due`, `amount_collected`, `status`, `collected_at`).
3. **`payment_receipts`**:
   - Permanent verified payment receipts (`receipt_no UNIQUE`, `payment_id UNIQUE`, `charge_id`, `lot_id`, `warehouse_id`, `farmer_user_id`, `operator_user_id`, `payment_method`, `payment_reference`, `gateway_transaction_ref`, `amount_received`, `receipt_status`).

## Non-Destructive Column Additions
- `storage_charges.paid_amount` (`NUMERIC(12, 2) NOT NULL DEFAULT 0`)
- `storage_payments`: `warehouse_id`, `currency`, `gateway_provider`, `gateway_order_id`, `gateway_payment_id`, `idempotency_key`, `updated_at`
- PostgreSQL RLS (`ENABLE ROW LEVEL SECURITY`) enabled on `payment_transactions`, `cash_collections`, and `payment_receipts`.
