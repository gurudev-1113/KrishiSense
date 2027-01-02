# KrishiSense AgriStore — Security Audit

## 1. Verified Security Controls
- **Server-Side Role Enforcement:** `app.py::login()` verifies `is_admin` and active `warehouse_staff` assignments regardless of `/login/<role_slug>` or tampered `selected_role` form fields (`403` on mismatch).
- **Farmer Ownership Isolation:** Farmer booking, lot, withdrawal, billing, extension, payment, and receipt endpoints enforce `_current_farmer_uid()` (`403` on cross-farmer access).
- **Operator Warehouse Isolation:** `_get_inventory_auth_context()` and `operator_warehouse_workspace()` enforce active `warehouse_staff` assignments (`403` on unassigned warehouses, Farmer routes, and Admin APIs).
- **Payment & Gateway Integrity:** Server-side outstanding charge lookup, rejection of modified frontend `amount`, HMAC-SHA256 signature & webhook verification (`hmac.compare_digest`), idempotency keys, and zero secret exposure in frontend JS.
- **SQL Injection & CSRF:** Parameterized SQL throughout (`%s` / `?`) and CSRF guard on state-changing requests (`test_security_perf_ml.py` passing).

## 2. Security Issues Identified
- **CRITICAL (`app.py:1446`):** Hardcoded `if username == 'admin123' and password == 'admin123':` admin shortcut exists in source code (inherited from `main`). Must be removed and replaced with a hashed DB admin account or environment-configured bootstrap secret before production deployment.
- **LOW (`api_farmer_request_extension`):** Allows submitting multiple concurrent `pending` extension rows for the same `lot_id` (non-exploitable because `apply_extension_approval` checks `req_end <= old_end`).
