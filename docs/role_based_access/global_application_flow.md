# KrishiSense — Global Role-Based Application Flow

## 1. Entry Screen (`/`)
- Displays three role-selection cards (`Farmer`, `Operator`, `Admin`) routing to `/login/farmer`, `/login/operator`, and `/login/admin` while preserving the existing KrishiSense platform overview.
- Selecting a role card does **not** grant privileges; the server verifies actual credentials and role eligibility on POST.
- `/logout` clears the session (`active_role`, `is_admin`, `agristore_preview_role`) and redirects back to `/`.

## 2. Role-Specific Post-Login Journeys
- **Farmer (`/login/farmer`)** → `/farmer/applications` (2 cards: **KrishiSense AI** → `/dashboard`, **KrishiSense AgriStore** → `/agristore/farmer`).
- **Operator (`/login/operator`)** → `/operator/dashboard` (**"Welcome to Warehouse Operations"**, showing only active assigned warehouses) → `/operator/warehouse/<warehouse_id>`. Operators never see Farmer application cards.
- **Admin (`/login/admin`)** → `/admin/applications` (2 Admin cards: **KrishiSense AI Admin** → `/admin-dashboard`, **AgriStore Admin** → `/agristore`, plus **Global Platform Monitoring** → `/admin/monitoring`).
