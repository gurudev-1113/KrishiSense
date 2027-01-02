# KrishiSense AgriStore — Day 7 Cash Collection Workflow

1. **Farmer Initiates Cash (`POST /api/agristore/farmer/payments/cash`)**:
   - Creates `storage_payments` (`payment_method='cash'`, `status='pending'`) and `cash_collections` (`cash_collection_ref='CASH-...'`, `status='pending'`).
   - Returns warehouse name, address, `cash_collection_ref`, and `amount_due`. Charge remains `invoiced` (unpaid).
2. **Operator Verifies & Confirms (`GET /agristore/operator/payments`, `POST /api/agristore/cash-collections/<id>/confirm`)**:
   - Operator searches by `CASH-...` reference or lot code for **assigned warehouses only**.
   - Operator enters exact `amount_collected`.
   - Backend verifies warehouse assignment, prevents duplicate confirmation, updates `cash_collections` (`confirmed`), `storage_payments` (`completed`), `storage_charges` (`paid`), issues `RCP-PAY-...` receipt, and records `cash_collection_confirmed` in `warehouse_access_logs`.
