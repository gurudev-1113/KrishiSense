# KrishiSense AgriStore — Day 6 Billing Architecture

## 1. Overview
Day 6 introduces a centralized, `decimal.Decimal`-safe **Storage Billing & Charge Calculation Engine** in `agristore_billing.py`, integrated transactionally with `blueprints/warehouse_module.py` and isolated in the dedicated AgriStore PostgreSQL/Supabase schema (`agristore_db.py`).

## 2. Module Responsibilities
- **`agristore_billing.py`**: Single source of truth for all billing calculations (`calculate_billable_days`, `calculate_charge_amount`, `resolve_rate_snapshot`, `create_billing_agreement_on_intake`, `apply_extension_approval`, `apply_withdrawal_billing`). Frontend templates and JavaScript perform **zero** financial math.
- **`agristore_db.py`**: Manages `storage_billing_agreements`, `storage_charge_periods` (with `UNIQUE(lot_id, period_start, period_end, period_type)`), `storage_extensions`, `crop_storage_rates.rate_per_bag_day`, `rate_history`, and `storage_charges` summary synchronization.
- **`blueprints/warehouse_module.py`**: Exposes RBAC-protected Farmer, Operator, and Platform Admin billing APIs and triggers billing hooks strictly inside intake allocation (`api_intake_allocate`) and withdrawal release (`api_withdrawal_release`) transactions.
- **UI Templates**:
  - `templates/agristore_farmer.html`: Farmer Storage Billing & Extensions dashboard (separates Estimated vs. Finalized/Invoiced charges).
  - `templates/agristore_billing.html` (`/agristore/operator/billing`): Operator & Admin Billing Console for reviewing agreements and approving/rejecting extension requests.
  - `templates/agristore_admin_dev.html`: Admin Crop Pricing & Common Rates + Network Billing Overview.
  - `static/js/lang-toggle.js`: English (`en`) and Kannada (`kn`) translations (`bill.*`).

## 3. Database & Day 7 Isolation
- Uses only the dedicated AgriStore database (`AGRISTORE_DATABASE_URL`); original KrishiSense AI database is untouched.
- Day 6 strictly computes and records charges (`accruing` / `invoiced`). Online payment gateways (Razorpay/UPI), receipts, and `paid` settlements are reserved for Day 7.
