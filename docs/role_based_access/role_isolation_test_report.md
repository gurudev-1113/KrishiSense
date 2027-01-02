# KrishiSense — Role Isolation Test Report

## Full Regression Execution
- **Command:** `python -m unittest discover -s qa_tests -v`
- **Result:** **82 / 82 tests passed** in `64.138s` (`OK`, 0 failures, 0 errors, 0 skipped).
- **Role-Based Suite (`qa_tests/test_role_based_architecture.py`):**
  1. `test_01_root_displays_three_role_cards_and_logout_returns_to_root`: Verified `/` renders Farmer, Operator, Admin cards and `/logout` redirects to `/`.
  2. `test_02_farmer_flow_and_frontend_role_tampering_rejected`: Verified Farmers cannot log in via `/login/admin` (`403`), `/login/operator` (`403`), or tamper `selected_role` (`403`); valid Farmer login opens 2-card selection, `/dashboard`, and `/agristore/farmer` while receiving `403` on Operator and Admin routes/APIs.
  3. `test_03_operator_workspace_multi_warehouse_and_strict_isolation`: Verified multi-warehouse Operator sees only active assigned warehouses (`Bantwal WH`, `Puttur WH`), excludes inactive (`Sullia WH`), never sees Farmer cards, accesses `/operator/warehouse/<assigned>` (`200`), receives `403` on unassigned warehouses, and receives `403` on Farmer & Admin endpoints.
  4. `test_04_admin_workspace_and_global_monitoring`: Verified Admin login displays KrishiSense AI Admin + AgriStore Admin cards and `/admin/monitoring` + `/api/admin/global-monitoring` return live Farmers, Warehouses, and Operators counts.
  5. `test_05_unauthenticated_protection_and_kannada_keys`: Verified unauthenticated API calls return `401` and English/Kannada role keys exist in `static/js/lang-toggle.js`.
