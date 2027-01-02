# Day 9 Financial API Inventory (`blueprints/warehouse_module.py`)

| Method & Route | Role | Purpose |
|---|---|---|
| `GET /api/agristore/farmer/payments` | Farmer | Charges, payments, cash collections, receipts, refunds & summary KPIs |
| `POST /api/agristore/farmer/payments/online/order` | Farmer | Create Razorpay/Sandbox order using server-verified balance |
| `POST /api/agristore/farmer/payments/online/verify` | Farmer | Verify HMAC-SHA256 payment signature or record failed/pending status |
| `POST /api/agristore/payments/webhook` | Gateway Webhook | Signature-verified, idempotent webhook processing (`webhook_events`) |
| `POST /api/agristore/farmer/payments/cash` | Farmer | Generate pending `CASH-...` warehouse payment reference |
| `GET /api/agristore/operator/cash-collections` | Operator / Admin | List assigned-warehouse cash collections |
| `POST /api/agristore/cash-collections/<id>/confirm` | Operator / Admin | Confirm exact cash received, update charge & issue receipt |
| `GET /api/agristore/payments/receipts/<receipt_no>` | Owner / Op / Admin | Fetch receipt JSON |
| `GET /api/agristore/payments/receipts/<receipt_no>/pdf` | Owner / Op / Admin | Download official PDF receipt (`application/pdf`) |
| `POST /api/agristore/farmer/refunds` | Farmer | Submit refund request with mandatory reason & balance validation |
| `GET /api/agristore/admin/refunds` | Admin | List all refund requests |
| `POST /api/agristore/admin/refunds/<id>/decision` | Admin | Approve (process gateway/cash refund) or reject refund |
| `GET /api/agristore/admin/payments/overview` | Admin | Network-wide totals, date/method/status filters, operator collections, refunds & webhook audit |
