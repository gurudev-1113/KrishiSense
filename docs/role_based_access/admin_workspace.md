# KrishiSense — Admin Workspace & Global Monitoring

- **Login & Entry**: `/login/admin` authenticates Platform Admin (`is_admin=True`) and redirects to `/admin/applications` (`templates/admin_applications.html`).
- **Card 1 — KrishiSense AI Admin**: Opens `/admin-dashboard` (AI/ML monitoring, Mandi data, IoT, User management, QR verification, system logs).
- **Card 2 — AgriStore Admin**: Opens `/agristore` (Warehouses, Zones/Racks, Capacity, Operators, Bookings, Crop Rates, Billing Overview, Payments, Audit Logs, Role Preview).
- **Global Platform Monitoring (`/admin/monitoring` & `GET /api/admin/global-monitoring`)**: Aggregates registered farmers, AI activities, IoT telemetry, warehouses, operators, bookings, lots, collected payments, and AgriStore security audit logs into one Admin-only console (`403` for non-admin).
