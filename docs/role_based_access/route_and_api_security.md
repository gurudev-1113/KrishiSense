# KrishiSense — Route and API Security

- **Server-Side Role Authority**: Frontend role cards (`/login/farmer`, `/login/operator`, `/login/admin`) and `selected_role` form values **never** grant privileges. `app.py::login()` verifies `is_admin` and `warehouse_staff` assignments on the backend and returns `403` on mismatch.
- **Unauthenticated vs. Unauthorized**: Unauthenticated API calls return `401`; authenticated but unauthorized role/warehouse/ownership requests return `403`.
- **Warehouse Assignment Enforcement**: `operator_warehouse_workspace`, inventory, intake, withdrawals, billing, and cash collection routes all check `assigned_ids` from `warehouse_staff` (active status only).
- **Database Isolation**: AgriStore operations use `AGRISTORE_DATABASE_URL` (`agristore_db.py`), keeping the original KrishiSense AI SQLite/Supabase databases untouched.
