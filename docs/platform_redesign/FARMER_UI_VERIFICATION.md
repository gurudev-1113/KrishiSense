# KrishiSense — Farmer UI Verification

- **KrishiSense AI (`/solutions`):** Verified all 4 module cards (Price Prediction, Crop Recommendation, Disease Detection, IoT Sensor Node) with plain-language *What it does / What to enter / Result you get / How it helps* blocks, plus Regional Farming Advisor, Farmer Identity QR & Calendar, and AI Farming Assistant (Krishi Mitra).
- **AgriStore Farmer Portal (`/agristore/farmer`):** Verified Hybrid Option C (4 action tiles: Store My Crop, My Stored Crops, Payments & Receipts, Help & Support; 3 KPIs; 4-step booking stepper; optional Split Booking wired to `/api/agristore/farmer/parent-bookings`; Billing, Extensions, Online/Cash Payments & Receipts).
- **Ownership & RBAC:** Farmers see only own records and receive `403` on Operator and Admin routes/APIs.
