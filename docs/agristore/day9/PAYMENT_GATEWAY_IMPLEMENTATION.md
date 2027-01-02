# Payment Gateway Implementation (Razorpay & Sandbox)

## Architecture
- **Adapter:** `PaymentGatewayAdapter` in `agristore_payments.py`
- **Providers:** `razorpay` (live/test REST API `https://api.razorpay.com/v1/orders` & `/v1/payments/{id}/refund` when `RAZORPAY_KEY_ID` + `RAZORPAY_KEY_SECRET` are configured) and built-in `razorpay_sandbox` otherwise.
- **Secret Handling:** `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, and `AGRISTORE_SANDBOX_SECRET` stay strictly server-side; only `public_key` (`RAZORPAY_KEY_ID`) is returned to checkout.

## Initiation & Verification Flow
1. `POST /api/agristore/farmer/payments/online/order`: Validates ownership, `status == 'invoiced'`, server-computed outstanding balance, optional `Idempotency-Key`, creates `storage_payments` (`pending`) and `payment_transactions` (`order_created`).
2. `POST /api/agristore/farmer/payments/online/verify`: Verifies HMAC-SHA256 signature (`order_id|payment_id`), handles `failed` / `cancelled` / `pending` / `delayed` callbacks without marking the charge paid, and on `captured` atomically updates `storage_charges`, `storage_payments`, `payment_allocations`, and `payment_receipts`.
3. `POST /api/agristore/payments/webhook`: Verifies `X-Razorpay-Signature`, logs idempotently into `webhook_events` (`event_id` UNIQUE), and deduplicates replays.
4. **Retry:** Failed online payments expose a **Retry Payment** button in `templates/agristore_farmer.html` to create a fresh order safely.
