# KrishiSense AgriStore — Day 7 Payment Architecture

## 1. Separation of Billing & Payments
- **Storage Charges (`storage_charges`)** represent money owed (`accruing` → `invoiced` → `paid`).
- **Payments (`storage_payments`, `payment_transactions`, `cash_collections`, `payment_receipts`)** represent payment attempts, verified gateway settlements, operator-confirmed cash collections, and permanent receipts.
- Initiating a payment (`online_upi` or `cash`) **never** marks a charge `paid`; only server-side signature verification or authorized Operator cash confirmation updates `storage_charges.paid_amount` and `status`.

## 2. Modules
- **`agristore_payments.py`**: `PaymentGatewayAdapter` (Razorpay live/test + Sandbox fallback) + `Decimal`-safe payment orchestration (`create_online_payment_order`, `verify_online_payment`, `initiate_cash_payment`, `confirm_cash_collection`, `_issue_payment_receipt`).
- **`agristore_db.py`**: Extends `storage_charges` & `storage_payments` and adds `payment_transactions`, `cash_collections`, and `payment_receipts` (35 tables total, RLS enabled).
- **`blueprints/warehouse_module.py`**: Farmer, Operator, Webhook, and Admin payment endpoints + audit logging.
- **UI**: `templates/agristore_farmer.html`, `templates/agristore_payments.html`, `templates/agristore_admin_dev.html`, and `static/js/lang-toggle.js` (`pay.*` EN/KN).
