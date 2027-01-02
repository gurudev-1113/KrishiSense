# KrishiSense — Security & Data Preservation

1. **Starting Screen Preserved:** `templates/landing.html` and `templates/login.html` were untouched; role selection never grants backend permissions.
2. **Database Isolation:** KrishiSense AI (`db.py`) and AgriStore (`agristore_db.py`) remain strictly separated; zero destructive migrations were introduced.
3. **Server-Side RBAC:** Farmers, Operators, and Admins are strictly isolated on `/solutions`, `/agristore/farmer`, `/operator/dashboard`, `/operator/warehouse/<id>`, `/admin/ai`, `/admin/training-dev`, `/api/admin/features*`, and `/admin/monitoring`.
4. **Preserved Business Logic:** All ML models, IoT telemetry, QR identity/lot verification, intake/withdrawal sync, `Decimal` billing, and HMAC-verified payment flows remain intact.
