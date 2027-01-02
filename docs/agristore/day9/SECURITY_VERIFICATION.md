# Day 9 Security Verification

## P0 Fix — Hardcoded `admin123` Shortcut Removed
- **Verified in `app.py`:** `login()` no longer contains hardcoded `username == 'admin123' and password == 'admin123'`.
- Admin authentication reads `KRISHISENSE_ADMIN_USER`, `KRISHISENSE_ADMIN_PASSWORD`, and/or `KRISHISENSE_ADMIN_PASSWORD_HASH` from environment variables using `hmac.compare_digest` / `check_password_hash`, and enforces Admin portal role checks (`403` if attempted via Farmer/Operator portals).

## Financial & RBAC Controls
- Server-side outstanding balance calculation (`create_online_payment_order` rejects tampered amounts).
- HMAC-SHA256 verification on both checkout verification and webhook (`X-Razorpay-Signature`).
- Idempotency on `storage_payments.idempotency_key`, `payment_transactions.idempotency_key`, `webhook_events.event_id`, and `payment_receipts.payment_id`.
- Assigned-warehouse RBAC on Operator cash collections & receipts (`403` for unassigned warehouses).
- Admin-only refund approval/rejection (`_require_real_admin_json`).
- AgriStore database remains strictly isolated from the KrishiSense AI database.
