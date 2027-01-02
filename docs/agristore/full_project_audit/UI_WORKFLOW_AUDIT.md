# KrishiSense AgriStore — UI & Workflow Audit

## Verified Working Pages
- `/` (`landing.html`): 3-role selection cards (`Farmer`, `Operator`, `Admin`) + 4-module platform overview.
- `/login`, `/login/farmer`, `/login/operator`, `/login/admin` (`login.html`): Role badge + CSRF + English/Kannada toggle.
- `/farmer/applications` (`select_application.html`): 2-card Farmer selection (`KrishiSense AI`, `KrishiSense AgriStore`).
- `/agristore/farmer` (`agristore_farmer.html`): Warehouse discovery, single booking, storage lots & QR, withdrawals, billing & extensions, online/cash payments & printable receipts.
- `/operator/dashboard` & `/operator/warehouse/<id>` (`operator_dashboard.html`, `operator_warehouse.html`): Assigned warehouse cards + links to Inventory, Intake, Withdrawals, Billing, Cash Collections.
- `/agristore/operator/inventory`, `/intake`, `/withdrawals`, `/billing`, `/payments`: All return HTTP 200 and connect to live APIs.
- `/admin/applications`, `/admin/monitoring`, `/agristore`: Admin 2-card hub, Global Monitoring, and AgriStore Workbench (`Warehouses`, `Zones & Racks`, `Capacity`, `Operators`, `Bookings`, `Crop Rates`, `Billing Overview`, `Payments`, `Audit Logs`).

## UI Gaps / Leftover Placeholders
1. **`templates/agristore_inventory.html` (lines 516–532, 617–620):** Still contains `showPhaseNotice(...)` placeholder buttons for Operator sidebar items (`Warehouses`, `Bookings`, `Warehouse Zones`, `Reports`, `Incidents`, `Settings`) and a leftover `#intakeModal` ("Intake Module Coming Soon"), even though `/agristore/operator/intake` and `/operator/warehouse/<id>` are live.
2. **`templates/agristore_farmer.html`:** Still posts to single-warehouse `/api/agristore/farmer/bookings`; lacks UI controls for Split-Warehouse Parent Bookings and Cancellation Approval Requests (backend APIs exist).
3. **Incidents & Warehouse IoT UI:** No Farmer/Operator UI forms yet for `warehouse_incidents` or `warehouse_readings`.
