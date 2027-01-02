"""
Centralized Decimal-Safe Storage Billing Engine for KrishiSense AgriStore (Day 6).
- Uses decimal.Decimal exclusively for monetary calculations (zero floating-point math).
- Billing unit: Per bag per day (Billable Bags x Rate Per Bag Per Day x Billable Days).
- Calendar-day inclusive: deposit day is included in billable days.
- Billing starts ONLY after physical intake confirmation & Storage Lot creation.
- Never marks charges as paid (Day 6 calculates charges; Day 7 handles payments).
"""

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import sqlite3

from agristore_db import new_uuid

TWO_PLACES = Decimal("0.01")


def to_decimal(val, default="0.00") -> Decimal:
    if val is None or val == "":
        return Decimal(default).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return Decimal(str(val)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def parse_iso_date(val) -> date:
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val)[:10])


def calculate_billable_days(start_d, end_d) -> int:
    """Inclusive calendar-day count: Jan 1 to Jan 10 = 10 days; same day = 1 day."""
    sd = parse_iso_date(start_d)
    ed = parse_iso_date(end_d)
    if ed < sd:
        raise ValueError("Billing end date cannot be earlier than start date.")
    return (ed - sd).days + 1


def calculate_charge_amount(billable_bags: int, rate_per_bag_day, billable_days: int) -> Decimal:
    bags = max(0, int(billable_bags or 0))
    days = max(0, int(billable_days or 0))
    rate = Decimal(str(rate_per_bag_day or "0"))
    return (Decimal(bags) * rate * Decimal(days)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _fetchall(conn, pg_sql: str, sq_sql: str, params: tuple = ()) -> list:
    if isinstance(conn, sqlite3.Connection):
        return [dict(r) for r in conn.execute(sq_sql, params).fetchall()]
    with conn.cursor() as cur:
        cur.execute(pg_sql, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def _exec(conn, pg_sql: str, sq_sql: str, params: tuple = ()):
    if isinstance(conn, sqlite3.Connection):
        conn.execute(sq_sql, params)
    else:
        with conn.cursor() as cur:
            cur.execute(pg_sql, params)


def resolve_rate_snapshot(conn, commodity: str, storage_type: str):
    """Look up Admin-configured common (rate_per_bag_day, standard_bag_weight_kg)."""
    rows = _fetchall(
        conn,
        """
        SELECT r.rate_per_bag_day, c.standard_bag_weight_kg
        FROM crop_storage_rates r
        JOIN crop_catalogue c ON c.id = r.crop_id
        JOIN storage_types s ON s.id = r.storage_type_id
        WHERE (LOWER(c.name) = LOWER(%s) OR LOWER(c.crop_code) = LOWER(%s))
          AND LOWER(s.code) = LOWER(%s)
          AND r.active = TRUE
        LIMIT 1
        """,
        """
        SELECT r.rate_per_bag_day, c.standard_bag_weight_kg
        FROM crop_storage_rates r
        JOIN crop_catalogue c ON c.id = r.crop_id
        JOIN storage_types s ON s.id = r.storage_type_id
        WHERE (LOWER(c.name) = LOWER(?) OR LOWER(c.crop_code) = LOWER(?))
          AND LOWER(s.code) = LOWER(?)
          AND r.active = 1
        LIMIT 1
        """,
        (commodity or "", commodity or "", storage_type or "ambient"),
    )
    if rows:
        return to_decimal(rows[0]["rate_per_bag_day"]), to_decimal(rows[0]["standard_bag_weight_kg"], "50.00")
    return Decimal("0.00"), Decimal("50.00")


def _sync_storage_charge_summary(conn, lot_id: str, expected_end_date: date, current_bags: int, finalized: bool = False):
    """Recompute storage_charges totals from non-cancelled storage_charge_periods using Decimal."""
    periods = _fetchall(
        conn,
        "SELECT billable_days, amount, status FROM storage_charge_periods WHERE lot_id::text = %s AND status != 'cancelled'",
        "SELECT billable_days, amount, status FROM storage_charge_periods WHERE lot_id = ? AND status != 'cancelled'",
        (lot_id,),
    )
    total_amt = sum((to_decimal(p["amount"]) for p in periods), Decimal("0.00")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    total_days = sum(int(p["billable_days"] or 0) for p in periods)
    status = "invoiced" if finalized else "accruing"
    is_est = False if finalized else True

    _exec(
        conn,
        "UPDATE storage_charges SET billing_end = %s, billable_bags = %s, billable_days = %s, total_amount = %s, status = %s, is_estimate = %s, updated_at = NOW() WHERE lot_id::text = %s",
        "UPDATE storage_charges SET billing_end = ?, billable_bags = ?, billable_days = ?, total_amount = ?, status = ?, is_estimate = ?, updated_at = datetime('now') WHERE lot_id = ?",
        (expected_end_date.isoformat(), int(current_bags), int(total_days), float(total_amt), status,
         is_est if not isinstance(conn, sqlite3.Connection) else (1 if is_est else 0), lot_id),
    )
    return total_amt, total_days


def create_billing_agreement_on_intake(
    conn,
    lot_id: str,
    intake_id: str,
    warehouse_id: str,
    farmer_user_id: int,
    commodity: str,
    storage_type: str,
    bag_count: int,
    deposit_date_val,
    expected_end_date_val=None,
    agreed_rate_override=None,
):
    """
    Create immutable billing agreement & initial accruing charge period ONLY after confirmed intake.
    Idempotent: calling multiple times for the same lot_id will not create duplicate records.
    """
    existing = _fetchall(
        conn,
        "SELECT id::text AS id FROM storage_billing_agreements WHERE lot_id::text = %s",
        "SELECT id FROM storage_billing_agreements WHERE lot_id = ?",
        (lot_id,),
    )
    if existing:
        return {"agreement_id": existing[0]["id"], "duplicate": True}

    dep_date = parse_iso_date(deposit_date_val or date.today())
    exp_end = parse_iso_date(expected_end_date_val) if expected_end_date_val else dep_date
    if exp_end < dep_date:
        exp_end = dep_date

    resolved_rate, std_bag_wt = resolve_rate_snapshot(conn, commodity, storage_type)
    rate_per_bag = to_decimal(agreed_rate_override) if agreed_rate_override is not None else resolved_rate
    bags = max(0, int(bag_count or 0))
    days = calculate_billable_days(dep_date, exp_end)
    amount = calculate_charge_amount(bags, rate_per_bag, days)

    agr_id = new_uuid()
    _exec(
        conn,
        """
        INSERT INTO storage_billing_agreements
        (id, lot_id, intake_id, warehouse_id, farmer_user_id, crop_name, storage_type,
         standard_bag_weight_kg, rate_per_bag_day, initial_bags, current_billable_bags,
         deposit_date, expected_end_date, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'active')
        """,
        """
        INSERT INTO storage_billing_agreements
        (id, lot_id, intake_id, warehouse_id, farmer_user_id, crop_name, storage_type,
         standard_bag_weight_kg, rate_per_bag_day, initial_bags, current_billable_bags,
         deposit_date, expected_end_date, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
        """,
        (agr_id, lot_id, intake_id, warehouse_id, int(farmer_user_id), commodity, storage_type,
         float(std_bag_wt), float(rate_per_bag), bags, bags, dep_date.isoformat(), exp_end.isoformat()),
    )

    _exec(
        conn,
        """
        INSERT INTO storage_charge_periods
        (id, agreement_id, lot_id, period_start, period_end, billable_days, billable_bags,
         rate_per_bag_day, amount, period_type, is_estimate, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'initial', TRUE, 'accruing')
        """,
        """
        INSERT INTO storage_charge_periods
        (id, agreement_id, lot_id, period_start, period_end, billable_days, billable_bags,
         rate_per_bag_day, amount, period_type, is_estimate, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'initial', 1, 'accruing')
        """,
        (new_uuid(), agr_id, lot_id, dep_date.isoformat(), exp_end.isoformat(), days, bags,
         float(rate_per_bag), float(amount)),
    )

    _exec(
        conn,
        """
        INSERT INTO storage_charges
        (id, lot_id, warehouse_id, farmer_user_id, billing_start, billing_end, rate_per_kg_day,
         rate_per_bag_day, billable_bags, billable_days, is_estimate, total_amount, currency, status)
        VALUES (%s, %s, %s, %s, %s, %s, 0, %s, %s, %s, TRUE, %s, 'INR', 'accruing')
        """,
        """
        INSERT INTO storage_charges
        (id, lot_id, warehouse_id, farmer_user_id, billing_start, billing_end, rate_per_kg_day,
         rate_per_bag_day, billable_bags, billable_days, is_estimate, total_amount, currency, status)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 1, ?, 'INR', 'accruing')
        """,
        (new_uuid(), lot_id, warehouse_id, int(farmer_user_id), dep_date.isoformat(), exp_end.isoformat(),
         float(rate_per_bag), bags, days, float(amount)),
    )

    return {
        "agreement_id": agr_id,
        "rate_per_bag_day": str(rate_per_bag),
        "billable_days": days,
        "estimated_amount": str(amount),
    }


def apply_extension_approval(conn, extension_id: str, operator_user_id, notes: str = ""):
    """Approve an extension and append ONLY the additional days (never duplicating prior periods)."""
    exts = _fetchall(
        conn,
        "SELECT id::text AS id, lot_id::text AS lot_id, agreement_id::text AS agreement_id, current_end_date::text AS current_end_date, requested_end_date::text AS requested_end_date, status FROM storage_extensions WHERE id::text = %s",
        "SELECT id, lot_id, agreement_id, current_end_date, requested_end_date, status FROM storage_extensions WHERE id = ?",
        (extension_id,),
    )
    if not exts:
        raise ValueError("Extension request not found.")
    ext = exts[0]
    if ext["status"] != "pending":
        raise ValueError(f"Extension already {ext['status']}.")

    agrs = _fetchall(
        conn,
        "SELECT id::text AS id, current_billable_bags, rate_per_bag_day, expected_end_date::text AS expected_end_date, status FROM storage_billing_agreements WHERE id::text = %s",
        "SELECT id, current_billable_bags, rate_per_bag_day, expected_end_date, status FROM storage_billing_agreements WHERE id = ?",
        (ext["agreement_id"],),
    )
    if not agrs or agrs[0]["status"] != "active":
        raise ValueError("Active billing agreement not found for lot.")
    agr = agrs[0]

    old_end = parse_iso_date(agr["expected_end_date"])
    req_end = parse_iso_date(ext["requested_end_date"])
    if req_end <= old_end:
        raise ValueError("Requested extension end date must be after current expected end date.")

    ext_start = old_end + timedelta(days=1)
    ext_days = calculate_billable_days(ext_start, req_end)
    rate = to_decimal(agr["rate_per_bag_day"])
    bags = int(agr["current_billable_bags"] or 0)
    ext_amt = calculate_charge_amount(bags, rate, ext_days)

    _exec(
        conn,
        """
        INSERT INTO storage_charge_periods
        (id, agreement_id, lot_id, period_start, period_end, billable_days, billable_bags,
         rate_per_bag_day, amount, period_type, is_estimate, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'extension', TRUE, 'accruing')
        """,
        """
        INSERT INTO storage_charge_periods
        (id, agreement_id, lot_id, period_start, period_end, billable_days, billable_bags,
         rate_per_bag_day, amount, period_type, is_estimate, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'extension', 1, 'accruing')
        """,
        (new_uuid(), agr["id"], ext["lot_id"], ext_start.isoformat(), req_end.isoformat(),
         ext_days, bags, float(rate), float(ext_amt)),
    )

    _exec(
        conn,
        "UPDATE storage_billing_agreements SET expected_end_date = %s, updated_at = NOW() WHERE id::text = %s",
        "UPDATE storage_billing_agreements SET expected_end_date = ?, updated_at = datetime('now') WHERE id = ?",
        (req_end.isoformat(), agr["id"]),
    )
    op_uid = int(operator_user_id) if str(operator_user_id).isdigit() else None
    _exec(
        conn,
        "UPDATE storage_extensions SET status = 'approved', operator_user_id = %s, decision_notes = %s, decided_at = NOW() WHERE id::text = %s",
        "UPDATE storage_extensions SET status = 'approved', operator_user_id = ?, decision_notes = ?, decided_at = datetime('now') WHERE id = ?",
        (op_uid, notes or None, extension_id),
    )

    total_amt, total_days = _sync_storage_charge_summary(conn, ext["lot_id"], req_end, bags, finalized=False)
    return {"extension_days": ext_days, "extension_amount": str(ext_amt), "total_amount": str(total_amt), "total_days": total_days}


def apply_withdrawal_billing(conn, lot_id: str, withdrawal_date_val, withdrawn_bags: int, is_full_withdrawal: bool):
    """
    Update billing periods on partial or final withdrawal inside the caller's transaction:
    - Finalizes charges up to withdrawal_date (inclusive).
    - On partial withdrawal with withdrawn_bags > 0: splits future accruing period for remaining bags.
    - On full withdrawal: closes agreement, cancels future periods beyond withdrawal_date, marks charge 'invoiced' (NOT paid).
    """
    agrs = _fetchall(
        conn,
        "SELECT id::text AS id, rate_per_bag_day, current_billable_bags, deposit_date::text AS deposit_date, expected_end_date::text AS expected_end_date, status FROM storage_billing_agreements WHERE lot_id::text = %s",
        "SELECT id, rate_per_bag_day, current_billable_bags, deposit_date, expected_end_date, status FROM storage_billing_agreements WHERE lot_id = ?",
        (lot_id,),
    )
    if not agrs:
        return None
    agr = agrs[0]
    if agr["status"] == "closed":
        return None

    w_date = parse_iso_date(withdrawal_date_val or date.today())
    dep_date = parse_iso_date(agr["deposit_date"])
    if w_date < dep_date:
        w_date = dep_date
    exp_end = parse_iso_date(agr["expected_end_date"])
    rate = to_decimal(agr["rate_per_bag_day"])
    cur_bags = int(agr["current_billable_bags"] or 0)

    periods = _fetchall(
        conn,
        "SELECT id::text AS id, period_start::text AS period_start, period_end::text AS period_end, billable_bags, status FROM storage_charge_periods WHERE lot_id::text = %s AND status = 'accruing' ORDER BY period_start ASC",
        "SELECT id, period_start, period_end, billable_bags, status FROM storage_charge_periods WHERE lot_id = ? AND status = 'accruing' ORDER BY period_start ASC",
        (lot_id,),
    )

    covered_through_wdate = False
    for p in periods:
        ps = parse_iso_date(p["period_start"])
        pe = parse_iso_date(p["period_end"])
        if pe <= w_date:
            _exec(
                conn,
                "UPDATE storage_charge_periods SET status = 'finalized', is_estimate = FALSE WHERE id::text = %s",
                "UPDATE storage_charge_periods SET status = 'finalized', is_estimate = 0 WHERE id = ?",
                (p["id"],),
            )
            if pe == w_date:
                covered_through_wdate = True
        elif ps <= w_date < pe:
            days = calculate_billable_days(ps, w_date)
            amt = calculate_charge_amount(int(p["billable_bags"]), rate, days)
            _exec(
                conn,
                "UPDATE storage_charge_periods SET period_end = %s, billable_days = %s, amount = %s, status = 'finalized', is_estimate = FALSE WHERE id::text = %s",
                "UPDATE storage_charge_periods SET period_end = ?, billable_days = ?, amount = ?, status = 'finalized', is_estimate = 0 WHERE id = ?",
                (w_date.isoformat(), days, float(amt), p["id"]),
            )
            covered_through_wdate = True
        else:
            # Future accruing period strictly after w_date
            _exec(
                conn,
                "UPDATE storage_charge_periods SET status = 'cancelled' WHERE id::text = %s",
                "UPDATE storage_charge_periods SET status = 'cancelled' WHERE id = ?",
                (p["id"],),
            )

    if not covered_through_wdate and w_date > exp_end:
        existing_final = _fetchall(
            conn,
            "SELECT id::text AS id FROM storage_charge_periods WHERE lot_id::text = %s AND period_end::text >= %s AND status != 'cancelled'",
            "SELECT id FROM storage_charge_periods WHERE lot_id = ? AND period_end >= ? AND status != 'cancelled'",
            (lot_id, w_date.isoformat()),
        )
        if not existing_final:
            # Storage ran past initial expected_end_date up to actual withdrawal date
            extra_start = exp_end + timedelta(days=1)
            extra_days = calculate_billable_days(extra_start, w_date)
            extra_amt = calculate_charge_amount(cur_bags, rate, extra_days)
            _exec(
                conn,
                "INSERT INTO storage_charge_periods (id, agreement_id, lot_id, period_start, period_end, billable_days, billable_bags, rate_per_bag_day, amount, period_type, is_estimate, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'final', FALSE, 'finalized')",
                "INSERT INTO storage_charge_periods (id, agreement_id, lot_id, period_start, period_end, billable_days, billable_bags, rate_per_bag_day, amount, period_type, is_estimate, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'final', 0, 'finalized')",
                (new_uuid(), agr["id"], lot_id, extra_start.isoformat(), w_date.isoformat(), extra_days, cur_bags, float(rate), float(extra_amt)),
            )

    if is_full_withdrawal:
        _exec(
            conn,
            "UPDATE storage_billing_agreements SET current_billable_bags = 0, final_end_date = %s, status = 'closed', updated_at = NOW() WHERE id::text = %s",
            "UPDATE storage_billing_agreements SET current_billable_bags = 0, final_end_date = ?, status = 'closed', updated_at = datetime('now') WHERE id = ?",
            (w_date.isoformat(), agr["id"]),
        )
        total_amt, total_days = _sync_storage_charge_summary(conn, lot_id, w_date, 0, finalized=True)
        return {"finalized": True, "total_amount": str(total_amt), "total_days": total_days}

    # Partial withdrawal: decrement only explicit integer withdrawn_bags (never invent kg->bag rounding)
    new_bags = max(0, cur_bags - max(0, int(withdrawn_bags or 0)))
    _exec(
        conn,
        "UPDATE storage_billing_agreements SET current_billable_bags = %s, updated_at = NOW() WHERE id::text = %s",
        "UPDATE storage_billing_agreements SET current_billable_bags = ?, updated_at = datetime('now') WHERE id = ?",
        (new_bags, agr["id"]),
    )
    if exp_end > w_date:
        seg_start = w_date + timedelta(days=1)
        seg_days = calculate_billable_days(seg_start, exp_end)
        seg_amt = calculate_charge_amount(new_bags, rate, seg_days)
        _exec(
            conn,
            "INSERT INTO storage_charge_periods (id, agreement_id, lot_id, period_start, period_end, billable_days, billable_bags, rate_per_bag_day, amount, period_type, is_estimate, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'partial_withdrawal_segment', TRUE, 'accruing')",
            "INSERT INTO storage_charge_periods (id, agreement_id, lot_id, period_start, period_end, billable_days, billable_bags, rate_per_bag_day, amount, period_type, is_estimate, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'partial_withdrawal_segment', 1, 'accruing')",
            (new_uuid(), agr["id"], lot_id, seg_start.isoformat(), exp_end.isoformat(), seg_days, new_bags, float(rate), float(seg_amt)),
        )

    total_amt, total_days = _sync_storage_charge_summary(conn, lot_id, exp_end, new_bags, finalized=False)
    return {"finalized": False, "remaining_bags": new_bags, "total_amount": str(total_amt), "total_days": total_days}
