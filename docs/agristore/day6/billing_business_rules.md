# KrishiSense AgriStore — Day 6 Billing Business Rules

1. **Billing Unit**: Charges are calculated **per bag per day** (`Billable Bags × Rate Per Bag Per Day × Billable Days`) using `decimal.Decimal` with `ROUND_HALF_UP` to 2 decimal places (`0.01`).
2. **Billing Start Trigger**: Billing begins **only** after physical intake is inspected, allocated to a rack, and a `storage_lots` record is created. Bookings and booking approvals never start billing.
3. **Deposit Day Inclusion**: Calendar-day inclusive counting (`(end_date - start_date).days + 1`). Example: Jan 1 to Jan 10 = `10` billable days.
4. **Common Crop & Storage-Type Rates**: Platform Admin defines common rates per `(crop_id, storage_type_id)` across all warehouses. All rate changes are logged to `rate_history`.
5. **Immutable Rate Snapshot**: On intake confirmation, `rate_per_bag_day`, `standard_bag_weight_kg`, `crop_name`, and `storage_type` are locked onto `storage_billing_agreements`. Subsequent Admin rate edits never reprice existing active agreements.
6. **Storage Extensions**: Farmers submit extension requests with a `requested_end_date` strictly after `expected_end_date`. Only an assigned Operator (or Admin) can approve/reject. Approved extensions append a non-overlapping `extension` period starting at `old_end + 1 day`. Rejected extensions make zero billing changes.
7. **Partial Withdrawals & Unresolved Fractional-Bag Policy**:
   - Partial withdrawals finalize periods through `withdrawal_date` and decrement `current_billable_bags` **only** by explicit integer `withdrawn_bags` provided during release.
   - **Unresolved Policy Note**: Remaining kilograms are **not** converted to billable bags by inventing a rounding rule. If partial/fractional bags or mixed-weight bags occur, an explicit business policy decision is required before automatic kg-to-bag conversion.
8. **Final Withdrawal**: Closes the billing agreement, sets `current_billable_bags = 0`, records `final_end_date`, stops future accrual, and marks `storage_charges.status = 'invoiced'` (`is_estimate = FALSE`). Charges are never marked `paid` in Day 6.
