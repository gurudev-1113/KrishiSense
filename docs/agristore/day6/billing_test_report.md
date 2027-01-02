# KrishiSense AgriStore — Day 6 Billing Test Report

## Execution Summary
- **Command**: `python -m unittest discover -s qa_tests -v`
- **Result**: **66 / 66 tests passed** in `36.640s` (`OK`, 0 failures, 0 errors, 0 skipped).
- **Test Environment**: Isolated temporary SQLite databases per suite (`create_isolated_env` + `AGRISTORE_TEST_SQLITE_PATH`), leaving production Supabase and original KrishiSense AI databases untouched.
- **Supabase Schema Verification**: `agristore_db.init_agristore_db()` verified `initialized: True` across all 32 tables on `postgresql`.

## Day 6 Test Cases Verified (`qa_tests/test_agristore_day6_billing.py`)
1. `test_01_decimal_billable_days_and_amount_math`: Verified inclusive deposit-day counting (`2026-01-01`..`2026-01-10` = `10` days) and `Decimal` math (`100 × ₹2.00 × 10 = ₹2000.00`).
2. `test_02_no_billing_before_confirmed_intake`: Verified booking submission & approval create 0 billing records; physical intake allocation creates agreement & initial period (`10` days × `10` bags × `₹2.00` = `₹200.00`).
3. `test_03_rate_selection_and_immutable_snapshot`: Verified `cold` vs `dry` common rates (`₹3.00` vs `₹2.00`) and confirmed Admin rate hikes (`₹3.00 -> ₹9.00`) do not reprice existing active agreements.
4. `test_04_extension_approval_rejection_and_no_duplicate_days`: Verified extension approval adds only non-overlapping days (`+5` days = `+₹100.00`, total `₹300.00`), blocks unassigned operators (`403`), blocks duplicate approval (`400`), and leaves billing unchanged on rejection.
5. `test_05_partial_and_final_withdrawal_billing`: Verified partial withdrawal (`4` bags) keeps agreement `active`/`accruing` with `6` remaining billable bags, and final withdrawal (`6` bags) closes agreement (`0` bags) and marks charge `invoiced` (`is_estimate = 0`).
6. `test_06_duplicate_period_constraint_and_rbac`: Verified cross-farmer extension `403`, operator rate-edit `403`, farmer operator-console `403`, admin billing overview & `rate_history`, and DB-level `IntegrityError` on duplicate charge periods.
