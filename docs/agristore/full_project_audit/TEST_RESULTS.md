# KrishiSense AgriStore — Test Results

## Full Regression Command
```powershell
python -m unittest discover -s qa_tests -v
```

## Actual Observed Result
- **Total Executed:** `82`
- **Passed:** `82`
- **Failed:** `0`
- **Errors:** `0`
- **Skipped:** `0`
- **Duration:** `46.673s` (`OK`)

## Suite Breakdown
- `test_agristore_admin_dev.py` (3/3): Admin developer mode access, non-admin blocking, workbench CRUD & role preview.
- `test_agristore_day1.py` (5/5): Auth, `/select-application`, Under Processing, DB isolation, RBAC & QR isolation.
- `test_agristore_inventory.py` (4/4): Operator scoping, cross-warehouse isolation, dynamic zones/racks, Admin view.
- `test_agristore_day3_intake.py` (3/3): Warehouse edits, bookings, intake, quality inspection, rack allocation, Lot QR.
- `test_agristore_day4_withdrawals.py` (3/3): Partial & full withdrawal, sync, receipts, rollback, bilingual UI.
- `test_agristore_day5_db_design.py` (3/3): Parent split allocations, rate snapshots, capacity & FK constraints.
- `test_agristore_day6_billing.py` (6/6): `Decimal` billing, intake-only start, rate snapshots, extensions, partial/final withdrawals, RBAC.
- `test_agristore_day7_payments.py` (3/3): Tampered amount rejection, HMAC signatures, webhook idempotency, cash RBAC & receipts.
- `test_role_based_architecture.py` (5/5): 3-role entry, Farmer 2-card, Operator WH-only, Admin monitoring, tampering rejection.
- **KrishiSense AI & Security Suites (47/47):** `test_anti_hallucination_and_provenance.py`, `test_api_and_e2e.py`, `test_db_health_and_backup.py`, `test_qr_system.py`, `test_security_perf_ml.py`, `test_sensor_reports.py`, `test_unit_and_db.py`.
