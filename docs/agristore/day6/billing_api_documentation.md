# KrishiSense AgriStore — Day 6 Billing API Documentation

All state-changing endpoints require CSRF protection (`X-CSRFToken`) and authenticated session authorization.

## Farmer Endpoints
- **`GET /api/agristore/farmer/billing`**
  - Role: Authenticated Farmer (returns only `farmer_user_id == current_uid`).
  - Response: `{ "agreements": [...], "extensions": [...], "periods": [...] }`
- **`POST /api/agristore/farmer/extensions`**
  - Role: Authenticated Farmer (lot ownership enforced).
  - Body: `{ "lot_id", "requested_end_date", "reason" }`
  - Validation: Lot must have an active billing agreement; `requested_end_date > expected_end_date`; prevents duplicate pending extensions for the same lot.

## Operator & Admin Endpoints
- **`GET /agristore/operator/billing`**
  - Role: Assigned Warehouse Operator or Platform Admin (returns 403 for Farmers).
  - Renders `templates/agristore_billing.html`.
- **`GET /api/agristore/operator/billing`**
  - Role: Assigned Warehouse Operator (scoped to `assigned_ids`) or Platform Admin (all warehouses). Farmer identities are anonymized as `farmer_ref`.
- **`POST /api/agristore/extensions/<extension_id>/decision`**
  - Role: Assigned Warehouse Operator or Platform Admin.
  - Body: `{ "decision": "approve" | "reject", "decision_notes" }`
  - Behavior: `approve` invokes `apply_extension_approval` transactionally; `reject` records notes without changing billing.

## Platform Admin Pricing & Analytics Endpoints
- **`GET /api/agristore/crops`**: Lists `crops`, `storage_types`, `rates` (`rate_per_bag_day`), and `rate_history`.
- **`POST /api/agristore/admin/crops`**: Admin-only crop catalogue creation.
- **`POST /api/agristore/admin/rates`**: Admin-only common rate upsert (supports `crop_id + storage_type_id` or `crop_name + storage_type_code`) with automatic `rate_history` logging.
- **`GET /api/agristore/admin/billing/overview`**: Admin-only network billing totals (`total_amount`, `estimated_amount`, `finalized_amount`, `by_crop`, `by_warehouse`, `by_storage_type`).
