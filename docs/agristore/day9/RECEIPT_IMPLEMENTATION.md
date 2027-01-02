# Receipt Implementation (JSON + Downloadable PDF)

## Receipt Issuance
- `_issue_payment_receipt()` in `agristore_payments.py` issues a unique `RCP-PAY-XXXXXXXX` record in `payment_receipts` (`UNIQUE(payment_id)`) **only** after verified online capture or operator-confirmed cash collection.
- Pending, failed, or cancelled payments never generate receipts.

## Endpoints & UI
- `GET /api/agristore/payments/receipts/<receipt_no>`: Returns receipt JSON for the owning Farmer, assigned Warehouse Operator, or Platform Admin (`403` otherwise).
- `GET /api/agristore/payments/receipts/<receipt_no>/pdf`: Generates and downloads a standards-compliant `%PDF-1.4` receipt via `render_receipt_pdf()` with KrishiSense AgriStore branding, Receipt No, Farmer Ref, Warehouse, Lot Code, Payment Ref, Method, Amount Received, Outstanding Balance, and Issued Timestamp.
- Available in `agristore_farmer.html`, `agristore_payments.html`, and `agristore_admin_dev.html`.
