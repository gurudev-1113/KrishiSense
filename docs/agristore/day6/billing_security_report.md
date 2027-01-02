# KrishiSense AgriStore — Day 6 Billing Security Report

## 1. Access Control & RBAC
- **Farmer Isolation**: `/api/agristore/farmer/billing` and `/api/agristore/farmer/extensions` strictly scope queries and mutations to `_current_farmer_uid()`. Cross-farmer extension requests return `403 Forbidden`.
- **Operator Warehouse Isolation**: `/api/agristore/operator/billing` and `/api/agristore/extensions/<id>/decision` enforce `_get_inventory_auth_context()` and reject unassigned warehouses with `403 Forbidden`.
- **Operator Rate Protection**: `/api/agristore/admin/rates` and `/api/agristore/admin/crops` enforce `_require_real_admin_json()`; operators and farmers receive `403 Forbidden`.
- **Admin Billing Console**: `/agristore/operator/billing` and `/api/agristore/admin/billing/overview` reject unauthorized users with `403 Forbidden`.

## 2. Financial & Data Integrity Safeguards
- **Decimal-Safe Arithmetic**: All monetary calculations use `decimal.Decimal` (`ROUND_HALF_UP`), eliminating IEEE-754 floating-point drift.
- **Database Duplicate Prevention**: `storage_charge_periods` enforces `UNIQUE(lot_id, period_start, period_end, period_type)` (verified by `sqlite3.IntegrityError` in QA tests).
- **PostgreSQL RLS**: `ENABLE ROW LEVEL SECURITY` is enabled on `storage_billing_agreements`, `storage_charge_periods`, and `storage_extensions` in `agristore_db.py`.
- **Transactional Rollback**: Intake billing and withdrawal billing execute inside the caller's database transaction and roll back atomically on any error.
- **No Sensitive Leakage**: Operator billing views anonymize farmer IDs (`farmer_ref`); no secrets, passwords, or payment credentials are stored or returned.
