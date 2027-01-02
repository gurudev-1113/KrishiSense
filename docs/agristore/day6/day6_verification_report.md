# KrishiSense AgriStore — Day 6 Verification Audit Report

**Audit Type:** Read-Only Verification (no code, database records, migrations, or configs modified)  
**Branch:** `agristore-foundation`  
**Audit Date:** 2027-01-01  

---

## 1. Verification Matrix (15 Required Checks)

| # | Requirement | Status | Observed Evidence |
|---|---|---|---|
| 1 | Billing starts only after Operator-confirmed physical intake | **PASS** | `blueprints/warehouse_module.py::api_intake_allocate` calls `create_billing_agreement_on_intake`; booking & approval routes do not. Verified by `test_02_no_billing_before_confirmed_intake`. |
| 2 | Deposit day is included | **PASS** | `agristore_billing.py::calculate_billable_days` computes `(ed - sd).days + 1`. Verified by `test_01_decimal_billable_days_and_amount_math` (`2026-01-01`..`2026-01-10` = `10` days). |
| 3 | Per-bag-per-day calculation is correct | **PASS** | `agristore_billing.py::calculate_charge_amount` uses `decimal.Decimal` (`ROUND_HALF_UP`, `0.01`). Verified by `test_01` (`100 × ₹2.00 × 10 = ₹2000.00`). |
| 4 | Admin-defined crop & storage-type rates are used | **PASS** | `agristore_billing.py::resolve_rate_snapshot` queries `crop_storage_rates` + `crop_catalogue` + `storage_types`. Verified by `test_03` (`dry` ₹2.00 vs `cold` ₹3.00). |
| 5 | Existing rate snapshots remain unchanged after future rate updates | **PASS** | `rate_per_bag_day` is copied onto `storage_billing_agreements` & `storage_charge_periods`. Verified by `test_03` (Admin update `₹3.00 -> ₹9.00` leaves existing agreement at `3.0`). |
| 6 | Storage extensions require approval | **PASS** | `api_farmer_request_extension` creates `status='pending'`; only `api_extension_decision` (Operator/Admin) approves or rejects. |
| 7 | Approved extensions generate only additional charges | **PASS** | `apply_extension_approval` sets `ext_start = old_end + timedelta(days=1)`. Verified by `test_04` (`+5` days = `+₹100.00`, total `₹300.00`; rejection makes 0 changes). |
| 8 | Duplicate billing is prevented | **PASS** | `create_billing_agreement_on_intake` checks existing `lot_id`; `storage_charge_periods` enforces `UNIQUE(lot_id, period_start, period_end, period_type)`. Verified by `test_06` (`sqlite3.IntegrityError`). |
| 9 | Partial withdrawal billing handled per approved policy | **PARTIAL (Policy Pending)** | `apply_withdrawal_billing` decrements `current_billable_bags` only by explicit integer `withdrawn_bags` (no invented `kg -> bag` rounding). Verified in `test_05`. Fractional/mixed-weight bag policy & default when `withdrawn_bags` is omitted remain pending business approval. |
| 10 | Final withdrawal stops future charge accrual | **PASS** | `apply_withdrawal_billing(is_full_withdrawal=True)` sets `current_billable_bags=0`, `status='closed'`, `final_end_date=w_date`, cancels future accruing periods, and marks `storage_charges.status='invoiced'` (`is_estimate=False`). Verified by `test_05`. |
| 11 | Farmer can only access their own billing records | **PASS** | `api_farmer_billing` filters `WHERE a.farmer_user_id = ?`; `api_farmer_request_extension` returns `403` on ownership mismatch (`test_06`). |
| 12 | Operators can only access assigned warehouse billing records | **PASS** | `api_operator_billing` filters to `assigned_ids` for non-admin; `api_extension_decision` returns `403` on unassigned warehouses (`test_04`). |
| 13 | Admin can view network-wide billing | **PASS** | `api_admin_billing_overview` enforces `_require_real_admin_json()` and aggregates `by_crop`, `by_warehouse`, `by_storage_type` (`test_06`). |
| 14 | Payment records are not automatically marked as paid | **PASS** | `agristore_billing.py` transitions charges only `accruing -> invoiced`; `paid` is never set anywhere in Day 6. |
| 15 | AgriStore database remains isolated from original KrishiSense DB | **PASS** | Verified `DATABASE_URL != AGRISTORE_DATABASE_URL` (`True`) and inspected live PostgreSQL `information_schema` on `db.zwljmpatvkbwpooqehkn.supabase.co`. |

---

## 2. Actual Test Output

Command executed:
```powershell
python -m unittest discover -s qa_tests -v
```

Observed result:
- **Total Tests:** `66`
- **Duration:** `92.478s`
- **Outcome:** `OK` (`0` failures, `0` errors, `0` skipped)
- **Day 6 Billing Suite (`qa_tests/test_agristore_day6_billing.py`):** All 6 tests (`test_01` through `test_06`) passed.

---

## 3. Deployed Database Schema (Live PostgreSQL Read-Only Check)

Verified via `information_schema.tables` and `information_schema.columns` on the isolated AgriStore Supabase PostgreSQL database (`AGRISTORE_DATABASE_URL`):
- **Deployed Tables:** `crop_storage_rates`, `rate_history`, `storage_billing_agreements`, `storage_charge_periods`, `storage_charges`, `storage_extensions`
- **Confirmed Columns:**
  - `storage_billing_agreements`: `id`, `lot_id`, `intake_id`, `warehouse_id`, `farmer_user_id`, `crop_name`, `storage_type`, `standard_bag_weight_kg`, `rate_per_bag_day`, `initial_bags`, `current_billable_bags`, `deposit_date`, `expected_end_date`, `final_end_date`, `status`, `created_at`, `updated_at`
  - `storage_charge_periods`: `id`, `agreement_id`, `lot_id`, `period_start`, `period_end`, `billable_days`, `billable_bags`, `rate_per_bag_day`, `amount`, `period_type`, `is_estimate`, `status`, `created_at`
  - `storage_extensions`: `id`, `extension_ref`, `lot_id`, `agreement_id`, `warehouse_id`, `farmer_user_id`, `current_end_date`, `requested_end_date`, `reason`, `status`, `operator_user_id`, `decision_notes`, `decided_at`, `created_at`
  - `storage_charges`: includes `rate_per_bag_day`, `billable_bags`, `billable_days`, `is_estimate`, `total_amount`, `status`

---

## 4. Failed / Missing Features & Security Observations

- **Failed Features:** None observed in automated tests or schema checks.
- **Missing / Minor Validation Gaps:**
  - `api_farmer_request_extension` does not currently block a farmer from creating multiple simultaneous `pending` extension rows for the same `lot_id` (non-critical: approving one advances `expected_end_date`, and `apply_extension_approval` rejects any stale request where `req_end <= old_end`).
- **Security Issues:** None found. Farmer/Operator/Admin RBAC boundaries, CSRF protection, anonymized operator `farmer_ref`, Decimal arithmetic, and DB isolation all verified.

---

## 5. Pending Business Decisions

1. **Fractional / Mixed-Weight Bag Policy on Partial Withdrawal:** Currently `current_billable_bags` is decremented only by explicit integer `withdrawn_bags` passed at release time; if an operator omits `withdrawn_bags` or releases partial-bag weights (`kg`), an explicit business rule is needed before automatic `kg -> bag` conversion can be implemented.

---

## 6. Readiness Verdict

- **Ready for Production Testing?** **YES** (for staging/UAT billing validation with explicit `withdrawn_bags` input).
- **Can Day 7 Safely Begin?** **YES** — Day 6 billing periods, rate snapshots, `invoiced` charge states, and database isolation are verified and stable for Day 7 payment gateway integration (`storage_payments`, receipts, and `invoiced -> paid` settlement).
