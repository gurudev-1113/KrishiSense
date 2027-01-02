# KrishiSense — Farmer Workspace

- **Login & Entry**: `/login/farmer` → `/farmer/applications` (renders `templates/select_application.html`).
- **Card 1 — KrishiSense AI**: Opens `/dashboard` with Crop Recommendation, Plant Disease Detection, Mandi Price Prediction, Regional Farming Advisor, IoT Plant Health Monitoring, Farmer Identity QR, and AI Farming Assistant.
- **Card 2 — KrishiSense AgriStore**: Opens `/agristore/farmer` with Warehouse Discovery, Single & Split Bookings, My Storage Lots & QR, Storage Charges & Billing Periods, Extensions, Online UPI/Gateway & Cash Payments, Payment Receipts, and Withdrawals.
- **Data Isolation**: All farmer queries filter strictly by `_current_farmer_uid()`. Farmers receive `403` on Operator and Admin routes/APIs.
