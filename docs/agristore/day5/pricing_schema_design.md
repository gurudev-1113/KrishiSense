# KrishiSense AgriStore — Crop & Common Pricing Schema Design

## 1. Pricing Governance
- **Admin-Controlled Common Rates:** Platform Admin defines one common daily storage rate (`rate_per_kg_day`, INR) per `(crop_id, storage_type_id)` across all warehouses.
- **Standard Bag Weight:** Stored on `crop_catalogue.standard_bag_weight_kg` (e.g., `50.00 kg` for Rice/Wheat) as an Admin reference—kept strictly separate from actual measured `warehouse_intakes.net_weight_kg`.
- **Rate Snapshot Protection:** When a farmer creates/confirms a `booking_allocations` row, the active `crop_storage_rates.rate_per_kg_day` is copied into `booking_allocations.agreed_rate_per_kg_day`. Subsequent Admin rate edits update `crop_storage_rates`, append a `rate_history` record, and **never alter existing approved allocations or active storage lots**.

## 2. Schema Definition (Additive)
- `storage_types` (`id`, `code` UNIQUE `ambient|cold|dry|controlled`, `name`, `description`)
- `crop_catalogue` (`id`, `crop_code` UNIQUE, `name` UNIQUE, `category`, `standard_bag_weight_kg > 0`, `max_safe_moisture_pct`, `active`)
- `crop_varieties` (`id`, `crop_id` FK, `variety_name`, `grade_default`, `UNIQUE(crop_id, variety_name)`)
- `crop_storage_rates` (`id`, `crop_id` FK, `storage_type_id` FK, `rate_per_kg_day >= 0`, `currency='INR'`, `active`, `effective_from`, `UNIQUE(crop_id, storage_type_id)`)
- `rate_history` (`id`, `rate_id` FK, `previous_rate`, `new_rate`, `changed_by_admin_id`, `changed_at`)
