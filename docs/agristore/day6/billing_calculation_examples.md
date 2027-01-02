# KrishiSense AgriStore — Day 6 Billing Calculation Examples

## Example 1: Standard Intake Billing (Deposit Day Included)
- **Commodity**: Arecanut (`dry` storage)
- **Common Rate**: ₹2.00 / bag / day
- **Bags**: 100 bags
- **Deposit Date**: `2026-01-01`
- **Expected End Date**: `2026-01-10`
- **Billable Days**: `(2026-01-10 - 2026-01-01).days + 1 = 10 days`
- **Estimated Charge**: `100 × ₹2.00 × 10 = ₹2,000.00`

## Example 2: Approved Storage Extension (No Duplicate Days)
- **Existing Agreement**: 10 bags @ ₹2.00/bag/day, `2026-01-01` to `2026-01-10` (`10` days = `₹200.00`).
- **Farmer Requests Extension To**: `2026-01-15`
- **Extension Period Added on Approval**: `2026-01-11` to `2026-01-15` (`5` days).
- **Extension Amount**: `10 × ₹2.00 × 5 = ₹100.00`
- **New Total**: `15` days = `₹300.00` (original `2026-01-01..2026-01-10` is never double-charged).

## Example 3: Partial Withdrawal Followed by Final Withdrawal
- **Initial**: 10 bags @ ₹2.00/bag/day through `2026-01-15` (`₹300.00` accruing).
- **Partial Release** (`withdrawn_bags = 4`, `release_date = 2026-01-15`):
  - Period through `2026-01-15` finalized; `current_billable_bags` becomes `6`.
  - Agreement remains `active`, charge remains `accruing`.
- **Final Release** (`withdrawn_bags = 6`, `release_date = 2026-01-15`):
  - `current_billable_bags` becomes `0`, agreement status becomes `closed`, `storage_charges.status` becomes `invoiced` (`is_estimate = FALSE`).
