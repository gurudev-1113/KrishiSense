# KrishiSense AgriStore — Day 7 Payment Test Report

## Full Regression Execution
- **Command**: `python -m unittest discover -s qa_tests -v`
- **Result**: **69 / 69 tests passed** in `116.045s` (`OK`, 0 failures, 0 errors, 0 skipped).
- **Environment**: Isolated temporary SQLite databases + Sandbox Gateway Adapter (`razorpay_sandbox`). No real money or production credentials used.

## Day 7 Payment Cases Verified (`qa_tests/test_agristore_day7_payments.py`)
1. `test_01_online_order_tampered_amount_and_pending_failed_states`: Verified modified frontend amount (`1.00` vs `200.00`) is rejected (`400`), server-verified order uses `200.00`, pending callback keeps charge `invoiced` with 0 receipts, and failed callback leaves `outstanding_amount = 200.00`.
2. `test_02_online_signature_verification_webhook_idempotency_and_receipt`: Verified forged gateway signature is rejected (`400`), valid HMAC-SHA256 signature settles charge (`paid`) and issues `RCP-PAY-...`, and duplicate signed webhook (`evt_dup_1`) is idempotent (`paid_amount` remains `200.0`).
3. `test_03_cash_collection_rbac_duplicate_prevention_and_audit`: Verified `CASH-...` reference generation, Farmer blocked from confirming own cash (`403`), unassigned Operator blocked (`403`), wrong cash amount rejected (`400`), exact amount confirmed (`200`) with receipt, duplicate cash confirmation blocked (`400`), cross-farmer receipt/charge access blocked (`403`), and Admin network overview (`200.00` online + `200.00` cash = `400.00`, `0.00` outstanding, transaction history).
