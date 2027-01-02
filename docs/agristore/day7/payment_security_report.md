# KrishiSense AgriStore — Day 7 Payment Security Report

## 1. Authorization & Isolation
- **Farmer Isolation**: Farmers can initiate payments, verify callbacks, and view receipts **only** for their own `farmer_user_id`; cross-farmer access returns `403 Forbidden`. Farmers cannot confirm cash payments (`403`).
- **Operator Warehouse Isolation**: Operators can view and confirm cash collections **only** for `assigned_ids` warehouses (`403` otherwise) and cannot alter Admin rates or manually mark online gateway transactions as successful.
- **Admin Access**: Platform Admin views network-wide reports without any unrestricted financial delete endpoint.

## 2. Cryptographic & Financial Integrity
- **HMAC-SHA256 Verification**: `PaymentGatewayAdapter.verify_payment_signature` and `verify_webhook_signature` use `hmac.compare_digest` against server-side secrets.
- **No Secret Leakage**: `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, and `AGRISTORE_SANDBOX_SECRET` are never sent to templates/JS or logged.
- **Server-Side Amount Authority**: Frontend `amount` tampering is rejected (`400`); `storage_charges.paid_amount` and `status='paid'` update only inside verified transactions.
- **Idempotency & Non-Duplication**: `payment_transactions.idempotency_key UNIQUE`, `payment_receipts.payment_id UNIQUE`, and `cash_collections.status` checks prevent double-crediting or duplicate receipts.
- **Audit Logging**: Initiations, verifications, failures, and cash confirmations are logged to `warehouse_access_logs`.
