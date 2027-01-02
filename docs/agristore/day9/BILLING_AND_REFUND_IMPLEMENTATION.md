# Billing & Refund Implementation

## Billing Consistency
- Preserves Day 6 rules in `agristore_billing.py`: per-bag-per-day calculation, billing starts only on operator-confirmed physical intake, deposit day included, rate snapshots immutable, `Decimal` arithmetic (`ROUND_HALF_UP`), and partial/final withdrawal billing.
- Each verified payment writes an idempotent `payment_allocations` record linking `payment_id` to `charge_id`.

## Refund Workflow (`agristore_payments.py` + `blueprints/warehouse_module.py`)
1. **Farmer Request (`POST /api/agristore/farmer/refunds`):**
   - Requires `payment_id`, `amount > 0`, and `reason` (min 5 chars).
   - Verifies farmer ownership and `payment.status == 'completed'`.
   - Rejects duplicate active (`requested` / `approved`) refund requests on the same payment.
   - Validates `amount <= payment.amount - already_processed_refunds`.
2. **Admin Decision (`POST /api/agristore/admin/refunds/<refund_id>/decision`):**
   - Admin-only (`_require_real_admin_json()`).
   - `reject` sets `status = 'rejected'` with `decision_notes`.
   - `approve` calls `PaymentGatewayAdapter.create_refund()` for `gateway` refunds (`rfnd_sbx_...` in sandbox or Razorpay `/v1/payments/{id}/refund` in live/test mode) or generates a `CASH-RFD-...` reference for `cash`, marks `status = 'processed'`, and adjusts `storage_charges.paid_amount` / `status`.
