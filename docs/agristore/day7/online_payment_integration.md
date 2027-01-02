# KrishiSense AgriStore — Day 7 Online Payment Integration

## Gateway Adapter (`PaymentGatewayAdapter`)
- **Environment Variables**: `PAYMENT_GATEWAY_PROVIDER`, `PAYMENT_MODE`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `AGRISTORE_SANDBOX_SECRET` (optional local sandbox override).
- **Current Environment Status**: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` are **not set** in `.env`; the adapter safely operates in **`razorpay_sandbox`** mode for local/automated testing without real money.
- **No Sensitive Credential Storage**: Gateway secrets, UPI PINs, card numbers, CVVs, and banking passwords are never collected, stored, or sent to frontend JS.
- **Workflow**:
  1. `POST /api/agristore/farmer/payments/online/order` creates `storage_payments` (`pending`), `payment_transactions` (`initiated`), and `upi://pay?...` QR payload.
  2. `POST /api/agristore/farmer/payments/online/verify` or `POST /api/agristore/payments/webhook` (`X-Razorpay-Signature`) verifies HMAC-SHA256 signature using `hmac.compare_digest`.
  3. Idempotency keys (`Idempotency-Key` / `event_id`) prevent duplicate payment confirmation on repeated callbacks/webhooks.
