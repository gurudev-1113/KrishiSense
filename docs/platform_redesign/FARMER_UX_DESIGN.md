# KrishiSense — Farmer UX Design (Hybrid Approach Option C)

## 1. KrishiSense AI Farmer Home (`/solutions`)
- Displays clear, farmer-friendly module cards for **Price Prediction**, **Crop Recommendation**, **Disease Detection**, **IoT Sensor Node**, **Regional Farming Advisor**, **Farmer Identity QR & Calendar**, and **AI Farming Assistant (Krishi Mitra)**.
- Each main AI card explains in plain English/Kannada: **What it does**, **What to enter**, **Result you get**, and **How it helps**.

## 2. AgriStore Farmer Portal (`/agristore/farmer`)
- **4 Main Action Tiles:** (1) **Store My Crop**, (2) **My Stored Crops**, (3) **Payments & Receipts**, (4) **Help & Support**.
- **Simple Overview Strip:** Active Bookings, Stored Produce (kg), Pending Payments (₹).
- **4-Step Booking Workflow:** `1. Choose Crop` → `2. Enter Quantity` → `3. Choose Warehouse` (automatically filters single warehouses with sufficient capacity) → `4. Confirm Booking`, plus an **Optional Split Booking** toggle wired to `POST /api/agristore/farmer/parent-bookings`.
- **Payments & Help:** Clearly separates Total Owed, Paid, and Remaining Balance, and explains that Cash payments require Operator confirmation at the warehouse counter.
