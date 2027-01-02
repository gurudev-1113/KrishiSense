# Cash Collection Implementation

## Farmer Flow
- On `agristore_farmer.html`, clicking **Cash** calls `POST /api/agristore/farmer/payments/cash`, creating a `pending` `storage_payments` (`cash`) + `cash_collections` record with a unique `CASH-XXXXXXXX` reference.
- Selecting cash never marks a charge as paid.

## Operator Flow (`agristore_payments.html`)
- `GET /api/agristore/operator/cash-collections` returns pending & completed collections scoped strictly to the operator's assigned warehouses (Platform Admin sees all).
- Clicking **Confirm** opens the `#cashConfirmModal` confirmation dialog (replacing `window.prompt`), displaying the Collection ID, amount due, and exact cash received input.
- `POST /api/agristore/cash-collections/<collection_id>/confirm` verifies assigned warehouse RBAC, rejects duplicate confirmations, enforces `amount_collected == amount_due`, updates `storage_charges`, `payment_allocations`, and issues a verified `payment_receipts` row.
