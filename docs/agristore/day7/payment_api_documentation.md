# KrishiSense AgriStore — Day 7 Payment API Documentation

## Farmer Endpoints
- `GET /api/agristore/farmer/payments` — Lists farmer's charges (with `paid_amount` & `outstanding_amount`), payments, cash collections, receipts, and totals.
- `POST /api/agristore/farmer/payments/online/order` — Creates online order for an `invoiced` charge using server-verified amount (rejects tampered `amount`).
- `POST /api/agristore/farmer/payments/online/verify` — Verifies gateway callback (`gateway_order_id`, `gateway_payment_id`, `gateway_signature`, or `gateway_status`).
- `POST /api/agristore/farmer/payments/cash` — Generates `CASH-...` reference for warehouse payment.
- `GET /api/agristore/payments/receipts/<receipt_no>` — Fetches verified payment receipt (owner Farmer, assigned Operator, or Admin).

## Gateway Webhook
- `POST /api/agristore/payments/webhook` — Verifies `X-Razorpay-Signature` HMAC-SHA256 header and processes idempotently via `event_id`.

## Operator & Admin Endpoints
- `GET /agristore/operator/payments` — Renders Cash Collection Management console (`templates/agristore_payments.html`).
- `GET /api/agristore/operator/cash-collections?q=...` — Lists assigned-warehouse cash collections (or all for Admin) with anonymized `farmer_ref`.
- `POST /api/agristore/cash-collections/<collection_id>/confirm` — Confirms exact `amount_collected`, settles charge, and issues `RCP-PAY-...` receipt.
- `GET /api/agristore/admin/payments/overview` — Admin network-wide KPIs, filters (`warehouse_id`, `payment_method`, `status`, `reference_no`, `date_from`, `date_to`), and daily/monthly/warehouse reports.
