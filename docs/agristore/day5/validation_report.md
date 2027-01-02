# KrishiSense AgriStore — Day 5 Database Validation Report

## 1. Test Execution Summary
- **Command:** `python -m unittest discover -s qa_tests -v`
- **Result:** **`Ran 60 tests in 36.035s` — `OK`** (0 failures, 0 errors, 0 skipped).
- **Environment:** Isolated temporary SQLite databases (`AGRISTORE_TEST_SQLITE_PATH`); zero production Supabase records touched.

## 2. Validations Executed
| Validation Case | Test Suite | Result |
|---|---|---|
| Database isolation (`AGRISTORE_DATABASE_URL` != `DATABASE_URL`) | `test_agristore_day1.py` | PASS |
| Parent booking (single & multi-warehouse split allocations) | `test_agristore_day5_db_design.py` | PASS |
| Allocation sum == parent quantity & rejected allocation isolation | `test_agristore_day5_db_design.py` | PASS |
| Capacity non-negative & upper-bound `CHECK` constraints | `test_agristore_day5_db_design.py` | PASS |
| Foreign key enforcement on invalid references | `test_agristore_day5_db_design.py` | PASS |
| Rate snapshot immutability after common rate update | `test_agristore_day5_db_design.py` | PASS |
| Duplicate booking approval & duplicate withdrawal release prevention | `test_agristore_day3_intake.py`, `test_agristore_day4_withdrawals.py` | PASS |
| Partial withdrawal quantity sync & mid-transaction rollback | `test_agristore_day4_withdrawals.py` | PASS |
| Existing KrishiSense AI, ML, IoT, QR, Security & Sensor regressions | `test_api_and_e2e.py`, `test_qr_system.py`, `test_security_perf_ml.py`, `test_sensor_reports.py`, `test_unit_and_db.py`, `test_db_health_and_backup.py` | PASS |

## 3. Issues Discovered & Pending Items
1. **Multi-warehouse split bookings & common crop rates** are designed and validated in [`migration_plan.md`](migration_plan.md), awaiting user approval before applying in Day 6.
2. **Row-level locking (`FOR UPDATE`)** should be added to `api_intake_allocate` in PostgreSQL alongside the Day 6 pre-billing migration.
3. **Supabase RLS policies** should be enabled on all AgriStore tables for defense-in-depth against direct `anon`/publishable key access.
4. **Confirmed booking cancellation approval:** Needs `cancellation_requests` table + operator review endpoint before production launch.
