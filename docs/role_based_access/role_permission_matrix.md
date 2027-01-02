# KrishiSense — Role Permission Matrix

| Capability / Route | Unauthenticated | Farmer | Operator (Assigned WH) | Admin |
|---|---|---|---|---|
| `/` (3-Role Entry) | Allowed | Allowed | Allowed | Allowed |
| `/farmer/applications` | Redirect | Allowed | **403 Denied** | Allowed |
| `/dashboard`, `/crop`, `/disease`, `/telemetry` | Redirect | Allowed | Allowed | Allowed |
| `/agristore/farmer` & `/api/agristore/farmer/*` | Redirect / 401 | Own records only | **403 Denied** | Own / Preview |
| `/operator/dashboard` | Redirect | **403 Denied** | Assigned WH only | All WH |
| `/operator/warehouse/<id>` | Redirect | **403 Denied** | Assigned WH only (**403** others) | All WH |
| `/agristore/operator/*` (Inventory, Intake, Withdrawals, Billing, Cash) | Redirect | **403 Denied** | Assigned WH only | All WH |
| `/admin/applications`, `/admin/monitoring`, `/api/admin/global-monitoring` | Redirect / 401 | **403 Denied** | **403 Denied** | Allowed |
| `/agristore` & `/api/agristore/admin/*` | Under Processing / 401 | Under Processing / **403** | **403 Denied** | Allowed |
