# KrishiSense — Operator Workspace

- **Login & Entry**: `/login/operator` verifies active rows in `warehouse_staff` (`status = 'active'`) and redirects to `/operator/dashboard` (`templates/operator_dashboard.html`), displaying **"Welcome to Warehouse Operations"** and only actively assigned warehouse cards (no Farmer cards).
- **Multi-Warehouse Support**: Operators assigned to multiple active warehouses see all of their active assignments; `inactive` or unassigned warehouses are excluded and return `403 Forbidden` on `/operator/warehouse/<id>`.
- **Warehouse Workspace (`/operator/warehouse/<id>`)**: Links to Zones/Racks/Inventory, Bookings & Intake/QR, Withdrawals & Release, Storage Billing & Extensions, and Cash Collections & Receipts.
- **Restrictions**: Operators are blocked (`403`) from `/farmer/applications`, `/admin/applications`, `/admin/monitoring`, `/api/admin/global-monitoring`, and `/api/agristore/admin/*`.
