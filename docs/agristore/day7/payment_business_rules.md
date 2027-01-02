# KrishiSense AgriStore — Day 7 Payment Business Rules

1. **Invoiced Charges Only**: Only `invoiced` storage charges with `outstanding_amount > 0` can be paid. Unfinalized `accruing` estimates cannot be settled prematurely.
2. **Full-Payment-Only Policy**: Partial installment payments are not enabled in Day 7 (`amount` must equal server-verified `outstanding = total_amount - paid_amount`).
3. **Server-Side Amount Authority**: Frontend-submitted amounts are never trusted; any mismatch against the verified outstanding balance is rejected (`400`).
4. **Online Payment Verification**: Charges are updated and receipts issued **only** after server-side HMAC-SHA256 signature verification (`verify_payment_signature` or `verify_webhook_signature`). Pending, failed, cancelled, or expired gateway events never reduce outstanding balance.
5. **Cash Collection Authorization**: Farmers can generate a `CASH-...` reference, but **only** an assigned Warehouse Operator (or Admin) can confirm physical cash receipt. Farmers cannot confirm their own cash payments.
6. **Permanent Receipts & Non-Deletion**: Every verified payment issues exactly one unique `RCP-PAY-...` receipt (`payment_id UNIQUE`). No delete endpoint is exposed for financial records.
