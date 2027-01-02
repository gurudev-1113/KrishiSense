# KrishiSense AgriStore — Recommended Next Steps

1. **[P0 — Security] Remove Hardcoded Admin Shortcut (`app.py:1446`)**: Migrate `admin123` to a hashed Admin record in `users.db` (or env-driven bootstrap).
2. **[P1 — Payments] Configure Live Sandbox/Test Razorpay Credentials**: Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` in `.env` and test real gateway checkout & webhook callbacks.
3. **[P1 — Booking UI] Wire Split-Warehouse Booking & Cancellation UI (`agristore_farmer.html`)**: Connect the existing `/api/agristore/farmer/parent-bookings` and `/api/agristore/cancellations/<id>/decision` APIs to the Farmer & Operator UIs.
4. **[P2 — Business Policy Sign-Off]**: Finalize (a) fractional/mixed-weight `kg -> bag` policy on partial withdrawal and (b) whether partial installment payments should be enabled.
5. **[P2 — Cleanup]**: Replace leftover `showPhaseNotice` buttons in `agristore_inventory.html` and add a duplicate-pending guard in `api_farmer_request_extension`.
6. **[Recommended Next Development Day — Day 8]**: Implement **Warehouse Incidents, Complaints, Warehouse IoT Monitoring (`warehouse_devices` / `warehouse_readings`), and Operational Reports**, plus final pre-production hardening & Git commit/PR review.
