# KrishiSense — Feature Management Guide

## Central Feature Registry (`app.py::PLATFORM_FEATURES`)
- **APIs:** `GET /api/admin/features` and `POST /api/admin/features/toggle` (Admin-only, `403` for Farmer/Operator).
- **Supported Statuses:** `available`, `under_development`, `testing`, `ready_for_release`, `temporarily_disabled`.
- **Adding a Future Module:**
  1. Register the module blueprint using existing session auth & RBAC helpers.
  2. Add an entry in `PLATFORM_FEATURES` with accurate dependencies and status.
  3. Add EN/KN keys to `static/js/lang-toggle.js` and scoped `.ks-platform` UI styles.
  4. Add isolated QA tests under `qa_tests/`.
