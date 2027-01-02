"""
Centralized Payment Gateway Adapter & Transaction Service for KrishiSense AgriStore (Day 7).
- Supports Online UPI / Gateway Checkout (Razorpay-compatible HMAC-SHA256 adapter + Sandbox mode)
  and Warehouse Cash Collection (Operator-confirmed).
- Full-payment-only policy: payment must match verified server-side outstanding charge balance.
- Never trusts frontend-submitted amounts, never marks unverified payments as paid, and never
  stores or logs gateway secret keys, UPI PINs, card numbers, CVVs, or banking passwords.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import urllib.request
from decimal import Decimal, ROUND_HALF_UP

from agristore_db import new_uuid

TWO_PLACES = Decimal("0.01")


def to_decimal(val, default="0.00") -> Decimal:
    if val is None or val == "":
        return Decimal(default).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return Decimal(str(val)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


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


class PaymentGatewayAdapter:
    """Provider-agnostic gateway adapter (Razorpay live/test or built-in Sandbox)."""

    def __init__(self):
        self.key_id = (os.getenv("RAZORPAY_KEY_ID") or "").strip()
        self.key_secret = (os.getenv("RAZORPAY_KEY_SECRET") or "").strip()
        self.webhook_secret = (os.getenv("RAZORPAY_WEBHOOK_SECRET") or "").strip()
        self.provider = (os.getenv("PAYMENT_GATEWAY_PROVIDER") or (
            "razorpay" if (self.key_id and self.key_secret) else "razorpay_sandbox"
        )).strip().lower()
        self.mode = (os.getenv("PAYMENT_MODE") or (
            "live" if (self.key_id and self.key_secret and not self.key_id.startswith("rzp_test_")) else "sandbox"
        )).strip().lower()
        # Sandbox secret stays server-side only (never exposed to frontend)
        self._sandbox_secret = (os.getenv("AGRISTORE_SANDBOX_SECRET") or "agristore-local-sandbox-hmac").strip()

    @property
    def is_live_configured(self) -> bool:
        return bool(self.key_id and self.key_secret)

    def _effective_secret(self) -> str:
        return self.key_secret if self.is_live_configured else self._sandbox_secret

    def _effective_webhook_secret(self) -> str:
        return self.webhook_secret or self._effective_secret()

    def create_order(self, amount_inr: Decimal, receipt_ref: str, notes: dict = None) -> dict:
        paise = int((amount_inr * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if self.is_live_configured and self.provider == "razorpay":
            payload = json.dumps({
                "amount": paise,
                "currency": "INR",
                "receipt": receipt_ref[:40],
                "notes": notes or {},
            }).encode("utf-8")
            auth = base64.b64encode(f"{self.key_id}:{self.key_secret}".encode("utf-8")).decode("ascii")
            req = urllib.request.Request(
                "https://api.razorpay.com/v1/orders",
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Basic {auth}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            order_id = data["id"]
            return {
                "provider": "razorpay",
                "mode": self.mode,
                "gateway_order_id": order_id,
                "amount_paise": paise,
                "currency": "INR",
                "public_key": self.key_id,
                "upi_qr_payload": f"upi://pay?pa=agristore@upi&pn=KrishiSense%20AgriStore&am={amount_inr}&cu=INR&tr={receipt_ref}",
            }

        order_id = f"order_sbx_{secrets.token_hex(6)}"
        return {
            "provider": "razorpay_sandbox",
            "mode": "sandbox",
            "gateway_order_id": order_id,
            "amount_paise": paise,
            "currency": "INR",
            "public_key": None,
            "upi_qr_payload": f"upi://pay?pa=agristore@sandbox&pn=KrishiSense%20AgriStore&am={amount_inr}&cu=INR&tr={receipt_ref}",
        }

    def compute_signature(self, order_id: str, gateway_payment_id: str) -> str:
        msg = f"{order_id}|{gateway_payment_id}".encode("utf-8")
        return hmac.new(self._effective_secret().encode("utf-8"), msg, hashlib.sha256).hexdigest()

    def verify_payment_signature(self, order_id: str, gateway_payment_id: str, signature: str) -> bool:
        if not (order_id and gateway_payment_id and signature):
            return False
        expected = self.compute_signature(order_id, gateway_payment_id)
        return hmac.compare_digest(expected, str(signature).strip())

    def compute_webhook_signature(self, raw_body: bytes) -> str:
        return hmac.new(self._effective_webhook_secret().encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        if not signature:
            return False
        expected = self.compute_webhook_signature(raw_body)
        return hmac.compare_digest(expected, str(signature).strip())

    def create_refund(self, gateway_payment_id: str, amount_inr: Decimal, notes: dict = None) -> dict:
        """Issue a full or partial refund through Razorpay REST API or built-in Sandbox."""
        paise = int((amount_inr * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if self.is_live_configured and self.provider == "razorpay" and gateway_payment_id and not str(gateway_payment_id).startswith("pay_sbx_"):
            payload = json.dumps({
                "amount": paise,
                "notes": notes or {},
            }).encode("utf-8")
            auth = base64.b64encode(f"{self.key_id}:{self.key_secret}".encode("utf-8")).decode("ascii")
            req = urllib.request.Request(
                f"https://api.razorpay.com/v1/payments/{gateway_payment_id}/refund",
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Basic {auth}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return {
                "provider": "razorpay",
                "gateway_refund_id": data["id"],
                "amount_paise": paise,
                "status": data.get("status") or "processed",
            }
        return {
            "provider": "razorpay_sandbox",
            "gateway_refund_id": f"rfnd_sbx_{secrets.token_hex(6)}",
            "amount_paise": paise,
            "status": "processed",
        }


def get_charge_with_outstanding(conn, charge_id: str) -> dict:
    rows = _fetchall(
        conn,
        """
        SELECT c.id::text AS id, c.lot_id::text AS lot_id, c.warehouse_id::text AS warehouse_id,
               c.farmer_user_id, c.total_amount, COALESCE(c.paid_amount, 0) AS paid_amount,
               c.currency, c.status, l.lot_code, w.name AS warehouse_name, w.location, w.district
        FROM storage_charges c
        JOIN storage_lots l ON l.id = c.lot_id
        JOIN warehouses w ON w.id = c.warehouse_id
        WHERE c.id::text = %s
        """,
        """
        SELECT c.id, c.lot_id, c.warehouse_id,
               c.farmer_user_id, c.total_amount, COALESCE(c.paid_amount, 0) AS paid_amount,
               c.currency, c.status, l.lot_code, w.name AS warehouse_name, w.location, w.district
        FROM storage_charges c
        JOIN storage_lots l ON l.id = c.lot_id
        JOIN warehouses w ON w.id = c.warehouse_id
        WHERE c.id = ?
        """,
        (str(charge_id),),
    )
    if not rows:
        raise ValueError("Storage charge not found.")
    ch = rows[0]
    total = to_decimal(ch["total_amount"])
    paid = to_decimal(ch["paid_amount"])
    outstanding = max(Decimal("0.00"), total - paid).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    ch["total_dec"] = total
    ch["paid_dec"] = paid
    ch["outstanding_dec"] = outstanding
    return ch


def _issue_payment_receipt(
    conn,
    payment_id: str,
    charge_id: str,
    lot_id: str,
    warehouse_id: str,
    farmer_user_id: int,
    operator_user_id,
    payment_method: str,
    payment_reference: str,
    gateway_tx_ref: str,
    amount_received: Decimal,
) -> dict:
    existing = _fetchall(
        conn,
        "SELECT id::text AS id, receipt_no FROM payment_receipts WHERE payment_id::text = %s",
        "SELECT id, receipt_no FROM payment_receipts WHERE payment_id = ?",
        (payment_id,),
    )
    if existing:
        return existing[0]

    rid = new_uuid()
    rno = f"RCP-PAY-{secrets.token_hex(4).upper()}"
    op_uid = int(operator_user_id) if operator_user_id is not None and str(operator_user_id).isdigit() else None
    _exec(
        conn,
        """
        INSERT INTO payment_receipts
        (id, receipt_no, payment_id, charge_id, lot_id, warehouse_id, farmer_user_id,
         operator_user_id, payment_method, payment_reference, gateway_transaction_ref,
         amount_received, currency, receipt_status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'INR', 'issued')
        """,
        """
        INSERT INTO payment_receipts
        (id, receipt_no, payment_id, charge_id, lot_id, warehouse_id, farmer_user_id,
         operator_user_id, payment_method, payment_reference, gateway_transaction_ref,
         amount_received, currency, receipt_status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'INR', 'issued')
        """,
        (rid, rno, payment_id, charge_id, lot_id, warehouse_id, int(farmer_user_id),
         op_uid, payment_method, payment_reference, gateway_tx_ref, float(amount_received)),
    )
    return {"id": rid, "receipt_no": rno}


def _apply_verified_payment_to_charge(conn, charge: dict, payment_id: str, amount_received: Decimal, tx_ref: str):
    new_paid = (charge["paid_dec"] + amount_received).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    new_status = "paid" if new_paid >= charge["total_dec"] else charge["status"]
    _exec(
        conn,
        "UPDATE storage_charges SET paid_amount = %s, status = %s, updated_at = NOW() WHERE id::text = %s",
        "UPDATE storage_charges SET paid_amount = ?, status = ?, updated_at = datetime('now') WHERE id = ?",
        (float(new_paid), new_status, charge["id"]),
    )
    _exec(
        conn,
        "UPDATE storage_payments SET status = 'completed', gateway_payment_id = COALESCE(%s, gateway_payment_id), paid_at = NOW(), updated_at = NOW() WHERE id::text = %s",
        "UPDATE storage_payments SET status = 'completed', gateway_payment_id = COALESCE(?, gateway_payment_id), paid_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
        (tx_ref, payment_id),
    )
    existing_alloc = _fetchall(
        conn,
        "SELECT id::text AS id FROM payment_allocations WHERE payment_id::text = %s AND charge_id::text = %s",
        "SELECT id FROM payment_allocations WHERE payment_id = ? AND charge_id = ?",
        (payment_id, charge["id"]),
    )
    if not existing_alloc:
        _exec(
            conn,
            "INSERT INTO payment_allocations (id, payment_id, charge_id, allocated_amount, allocation_status) VALUES (%s, %s, %s, %s, 'applied')",
            "INSERT INTO payment_allocations (id, payment_id, charge_id, allocated_amount, allocation_status) VALUES (?, ?, ?, ?, 'applied')",
            (new_uuid(), payment_id, charge["id"], float(amount_received)),
        )
    return new_paid, new_status


def create_online_payment_order(conn, farmer_uid: int, charge_id: str, submitted_amount=None, idempotency_key: str = None) -> dict:
    ch = get_charge_with_outstanding(conn, charge_id)
    if int(ch["farmer_user_id"]) != int(farmer_uid):
        raise PermissionError("Forbidden: cannot initiate payment for another farmer's charge.")
    if ch["status"] != "invoiced":
        raise ValueError(f"Only invoiced charges can be paid (current status: '{ch['status']}').")
    outstanding = ch["outstanding_dec"]
    if outstanding <= Decimal("0.00"):
        raise ValueError("Charge has zero outstanding balance.")
    if submitted_amount is not None and str(submitted_amount).strip() != "":
        if to_decimal(submitted_amount) != outstanding:
            raise ValueError("Submitted amount does not match verified server-side outstanding charge.")

    if idempotency_key:
        existing_pay = _fetchall(
            conn,
            "SELECT id::text AS id, reference_no, gateway_order_id, amount, status FROM storage_payments WHERE idempotency_key = %s",
            "SELECT id, reference_no, gateway_order_id, amount, status FROM storage_payments WHERE idempotency_key = ?",
            (idempotency_key,),
        )
        if existing_pay:
            ep = existing_pay[0]
            return {
                "payment_id": ep["id"],
                "reference_no": ep["reference_no"],
                "gateway_order_id": ep["gateway_order_id"],
                "amount": str(to_decimal(ep["amount"])),
                "currency": "INR",
                "status": ep["status"],
                "idempotent_replay": True,
            }

    adapter = PaymentGatewayAdapter()
    pay_id = new_uuid()
    ref_no = f"PAY-ONL-{secrets.token_hex(4).upper()}"
    order = adapter.create_order(outstanding, ref_no, {"charge_id": ch["id"], "lot_code": ch["lot_code"]})

    _exec(
        conn,
        """
        INSERT INTO storage_payments
        (id, charge_id, warehouse_id, farmer_user_id, amount, currency, payment_method,
         reference_no, status, gateway_provider, gateway_order_id, idempotency_key)
        VALUES (%s, %s, %s, %s, %s, 'INR', 'online_upi', %s, 'pending', %s, %s, %s)
        """,
        """
        INSERT INTO storage_payments
        (id, charge_id, warehouse_id, farmer_user_id, amount, currency, payment_method,
         reference_no, status, gateway_provider, gateway_order_id, idempotency_key)
        VALUES (?, ?, ?, ?, ?, 'INR', 'online_upi', ?, 'pending', ?, ?, ?)
        """,
        (pay_id, ch["id"], ch["warehouse_id"], int(farmer_uid), float(outstanding),
         ref_no, order["provider"], order["gateway_order_id"], idempotency_key),
    )
    tx_idem = f"init:{pay_id}"
    _exec(
        conn,
        """
        INSERT INTO payment_transactions
        (id, payment_id, charge_id, gateway_provider, gateway_order_id, idempotency_key,
         event_type, status, amount, currency, raw_status_note)
        VALUES (%s, %s, %s, %s, %s, %s, 'order_created', 'initiated', %s, 'INR', 'Order created; awaiting payment verification')
        """,
        """
        INSERT INTO payment_transactions
        (id, payment_id, charge_id, gateway_provider, gateway_order_id, idempotency_key,
         event_type, status, amount, currency, raw_status_note)
        VALUES (?, ?, ?, ?, ?, ?, 'order_created', 'initiated', ?, 'INR', 'Order created; awaiting payment verification')
        """,
        (new_uuid(), pay_id, ch["id"], order["provider"], order["gateway_order_id"], tx_idem, float(outstanding)),
    )
    return {
        "payment_id": pay_id,
        "reference_no": ref_no,
        "charge_id": ch["id"],
        "lot_code": ch["lot_code"],
        "amount": str(outstanding),
        "currency": "INR",
        "status": "pending",
        **order,
    }


def verify_online_payment(
    conn,
    payment_id: str,
    gateway_order_id: str,
    gateway_payment_id: str,
    gateway_signature: str,
    gateway_status: str = "captured",
    idempotency_key: str = None,
    failure_reason: str = "",
) -> dict:
    pays = _fetchall(
        conn,
        "SELECT id::text AS id, charge_id::text AS charge_id, warehouse_id::text AS warehouse_id, farmer_user_id, amount, reference_no, status, gateway_provider, gateway_order_id FROM storage_payments WHERE id::text = %s",
        "SELECT id, charge_id, warehouse_id, farmer_user_id, amount, reference_no, status, gateway_provider, gateway_order_id FROM storage_payments WHERE id = ?",
        (str(payment_id),),
    )
    if not pays:
        raise ValueError("Payment record not found.")
    pay = pays[0]

    if pay["status"] == "completed":
        rcp = _fetchall(
            conn,
            "SELECT receipt_no FROM payment_receipts WHERE payment_id::text = %s",
            "SELECT receipt_no FROM payment_receipts WHERE payment_id = ?",
            (pay["id"],),
        )
        return {
            "ok": True,
            "status": "completed",
            "payment_id": pay["id"],
            "receipt_no": rcp[0]["receipt_no"] if rcp else None,
            "idempotent_replay": True,
        }

    if idempotency_key:
        dup_tx = _fetchall(
            conn,
            "SELECT id::text AS id, status FROM payment_transactions WHERE idempotency_key = %s",
            "SELECT id, status FROM payment_transactions WHERE idempotency_key = ?",
            (idempotency_key,),
        )
        if dup_tx:
            return {"ok": True, "status": pay["status"], "payment_id": pay["id"], "idempotent_replay": True}

    g_status = str(gateway_status or "captured").strip().lower()
    amt = to_decimal(pay["amount"])
    provider = pay.get("gateway_provider") or "razorpay_sandbox"

    if g_status in ("failed", "cancelled", "expired"):
        tx_idem = idempotency_key or f"{g_status}:{pay['id']}:{secrets.token_hex(3)}"
        _exec(
            conn,
            """
            INSERT INTO payment_transactions
            (id, payment_id, charge_id, gateway_provider, gateway_order_id, gateway_payment_id,
             idempotency_key, event_type, status, amount, currency, raw_status_note)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'gateway_callback', %s, %s, 'INR', %s)
            """,
            """
            INSERT INTO payment_transactions
            (id, payment_id, charge_id, gateway_provider, gateway_order_id, gateway_payment_id,
             idempotency_key, event_type, status, amount, currency, raw_status_note)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'gateway_callback', ?, ?, 'INR', ?)
            """,
            (new_uuid(), pay["id"], pay["charge_id"], provider, gateway_order_id or pay["gateway_order_id"],
             gateway_payment_id, tx_idem, g_status, float(amt), failure_reason or f"Gateway reported {g_status}"),
        )
        _exec(
            conn,
            "UPDATE storage_payments SET status = 'failed', updated_at = NOW() WHERE id::text = %s",
            "UPDATE storage_payments SET status = 'failed', updated_at = datetime('now') WHERE id = ?",
            (pay["id"],),
        )
        return {"ok": False, "status": g_status, "payment_id": pay["id"], "charge_paid": False}

    if g_status in ("pending", "authorized", "delayed"):
        tx_idem = idempotency_key or f"pend:{pay['id']}:{secrets.token_hex(3)}"
        _exec(
            conn,
            """
            INSERT INTO payment_transactions
            (id, payment_id, charge_id, gateway_provider, gateway_order_id, gateway_payment_id,
             idempotency_key, event_type, status, amount, currency, raw_status_note)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'gateway_callback', 'pending', %s, 'INR', %s)
            """,
            """
            INSERT INTO payment_transactions
            (id, payment_id, charge_id, gateway_provider, gateway_order_id, gateway_payment_id,
             idempotency_key, event_type, status, amount, currency, raw_status_note)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'gateway_callback', 'pending', ?, 'INR', ?)
            """,
            (new_uuid(), pay["id"], pay["charge_id"], provider, gateway_order_id or pay["gateway_order_id"],
             gateway_payment_id, tx_idem, float(amt), failure_reason or "Payment pending / delayed callback"),
        )
        return {"ok": True, "status": "pending", "payment_id": pay["id"], "charge_paid": False}

    # Verify gateway order match and HMAC-SHA256 signature
    if str(gateway_order_id or "") != str(pay["gateway_order_id"] or ""):
        raise ValueError("Gateway order_id mismatch.")
    adapter = PaymentGatewayAdapter()
    if not adapter.verify_payment_signature(gateway_order_id, gateway_payment_id, gateway_signature):
        raise PermissionError("Invalid gateway payment signature.")

    ch = get_charge_with_outstanding(conn, pay["charge_id"])
    if ch["outstanding_dec"] < amt:
        raise ValueError("Charge already settled or insufficient remaining balance.")

    tx_idem = idempotency_key or f"success:{gateway_order_id}:{gateway_payment_id}"
    _exec(
        conn,
        """
        INSERT INTO payment_transactions
        (id, payment_id, charge_id, gateway_provider, gateway_order_id, gateway_payment_id,
         gateway_signature, idempotency_key, event_type, status, amount, currency, raw_status_note)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'payment_verified', 'successful', %s, 'INR', 'Signature verified server-side')
        """,
        """
        INSERT INTO payment_transactions
        (id, payment_id, charge_id, gateway_provider, gateway_order_id, gateway_payment_id,
         gateway_signature, idempotency_key, event_type, status, amount, currency, raw_status_note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'payment_verified', 'successful', ?, 'INR', 'Signature verified server-side')
        """,
        (new_uuid(), pay["id"], pay["charge_id"], provider, gateway_order_id, gateway_payment_id,
         gateway_signature, tx_idem, float(amt)),
    )
    new_paid, new_ch_status = _apply_verified_payment_to_charge(conn, ch, pay["id"], amt, gateway_payment_id)
    rcp = _issue_payment_receipt(
        conn, pay["id"], ch["id"], ch["lot_id"], ch["warehouse_id"],
        pay["farmer_user_id"], None, "online_upi", pay["reference_no"], gateway_payment_id, amt
    )
    return {
        "ok": True,
        "status": "completed",
        "payment_id": pay["id"],
        "reference_no": pay["reference_no"],
        "gateway_payment_id": gateway_payment_id,
        "receipt_no": rcp["receipt_no"],
        "paid_amount": str(new_paid),
        "charge_status": new_ch_status,
    }


def initiate_cash_payment(conn, farmer_uid: int, charge_id: str) -> dict:
    ch = get_charge_with_outstanding(conn, charge_id)
    if int(ch["farmer_user_id"]) != int(farmer_uid):
        raise PermissionError("Forbidden: cannot initiate cash payment for another farmer's charge.")
    if ch["status"] != "invoiced":
        raise ValueError(f"Only invoiced charges can be paid (current status: '{ch['status']}').")
    outstanding = ch["outstanding_dec"]
    if outstanding <= Decimal("0.00"):
        raise ValueError("Charge has zero outstanding balance.")

    existing = _fetchall(
        conn,
        "SELECT id::text AS id, cash_collection_ref, payment_id::text AS payment_id, amount_due FROM cash_collections WHERE charge_id::text = %s AND status = 'pending'",
        "SELECT id, cash_collection_ref, payment_id, amount_due FROM cash_collections WHERE charge_id = ? AND status = 'pending'",
        (ch["id"],),
    )
    if existing:
        ex = existing[0]
        return {
            "collection_id": ex["id"],
            "cash_collection_ref": ex["cash_collection_ref"],
            "payment_id": ex["payment_id"],
            "amount_due": str(to_decimal(ex["amount_due"])),
            "warehouse_name": ch["warehouse_name"],
            "warehouse_address": f"{ch['location']}, {ch['district']}",
            "status": "pending",
            "existing": True,
        }

    pay_id = new_uuid()
    coll_id = new_uuid()
    pay_ref = f"PAY-CSH-{secrets.token_hex(4).upper()}"
    cash_ref = f"CASH-{secrets.token_hex(4).upper()}"

    _exec(
        conn,
        """
        INSERT INTO storage_payments
        (id, charge_id, warehouse_id, farmer_user_id, amount, currency, payment_method, reference_no, status, gateway_provider)
        VALUES (%s, %s, %s, %s, %s, 'INR', 'cash', %s, 'pending', 'warehouse_cash')
        """,
        """
        INSERT INTO storage_payments
        (id, charge_id, warehouse_id, farmer_user_id, amount, currency, payment_method, reference_no, status, gateway_provider)
        VALUES (?, ?, ?, ?, ?, 'INR', 'cash', ?, 'pending', 'warehouse_cash')
        """,
        (pay_id, ch["id"], ch["warehouse_id"], int(farmer_uid), float(outstanding), pay_ref),
    )
    _exec(
        conn,
        """
        INSERT INTO cash_collections
        (id, payment_id, cash_collection_ref, charge_id, warehouse_id, farmer_user_id, amount_due, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')
        """,
        """
        INSERT INTO cash_collections
        (id, payment_id, cash_collection_ref, charge_id, warehouse_id, farmer_user_id, amount_due, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
        """,
        (coll_id, pay_id, cash_ref, ch["id"], ch["warehouse_id"], int(farmer_uid), float(outstanding)),
    )
    return {
        "collection_id": coll_id,
        "cash_collection_ref": cash_ref,
        "payment_id": pay_id,
        "payment_reference": pay_ref,
        "amount_due": str(outstanding),
        "warehouse_name": ch["warehouse_name"],
        "warehouse_address": f"{ch['location']}, {ch['district']}",
        "status": "pending",
    }


def confirm_cash_collection(
    conn,
    collection_id: str,
    operator_user_id,
    is_admin: bool,
    assigned_warehouse_ids: set,
    amount_collected,
    notes: str = "",
) -> dict:
    rows = _fetchall(
        conn,
        "SELECT id::text AS id, payment_id::text AS payment_id, cash_collection_ref, charge_id::text AS charge_id, warehouse_id::text AS warehouse_id, farmer_user_id, amount_due, status FROM cash_collections WHERE id::text = %s",
        "SELECT id, payment_id, cash_collection_ref, charge_id, warehouse_id, farmer_user_id, amount_due, status FROM cash_collections WHERE id = ?",
        (str(collection_id),),
    )
    if not rows:
        raise ValueError("Cash collection record not found.")
    coll = rows[0]

    if not is_admin and str(coll["warehouse_id"]) not in assigned_warehouse_ids:
        raise PermissionError("Forbidden: warehouse not assigned to operator.")
    if coll["status"] == "confirmed":
        raise ValueError("Duplicate cash confirmation rejected: already confirmed.")
    if coll["status"] != "pending":
        raise ValueError(f"Cash collection cannot be confirmed in status '{coll['status']}'.")

    amt_rec = to_decimal(amount_collected)
    due = to_decimal(coll["amount_due"])
    if amt_rec != due:
        raise ValueError(f"Full payment required: collected amount (₹{amt_rec}) must equal amount due (₹{due}).")

    ch = get_charge_with_outstanding(conn, coll["charge_id"])
    if ch["outstanding_dec"] < amt_rec:
        raise ValueError("Charge already settled.")

    op_uid = int(operator_user_id) if str(operator_user_id).isdigit() else None
    _exec(
        conn,
        "UPDATE cash_collections SET status = 'confirmed', operator_user_id = %s, amount_collected = %s, notes = %s, collected_at = NOW() WHERE id::text = %s",
        "UPDATE cash_collections SET status = 'confirmed', operator_user_id = ?, amount_collected = ?, notes = ?, collected_at = datetime('now') WHERE id = ?",
        (op_uid, float(amt_rec), notes or None, coll["id"]),
    )
    new_paid, new_ch_status = _apply_verified_payment_to_charge(
        conn, ch, coll["payment_id"], amt_rec, coll["cash_collection_ref"]
    )
    rcp = _issue_payment_receipt(
        conn, coll["payment_id"], ch["id"], ch["lot_id"], ch["warehouse_id"],
        coll["farmer_user_id"], op_uid, "cash", coll["cash_collection_ref"], coll["cash_collection_ref"], amt_rec
    )
    return {
        "ok": True,
        "status": "confirmed",
        "collection_id": coll["id"],
        "cash_collection_ref": coll["cash_collection_ref"],
        "receipt_no": rcp["receipt_no"],
        "paid_amount": str(new_paid),
        "charge_status": new_ch_status,
    }


def record_webhook_event(
    conn,
    event_id: str,
    provider: str,
    event_type: str,
    order_id: str,
    gw_pay_id: str,
    signature_valid: bool,
    processing_status: str,
    payload_json: str,
) -> bool:
    """Record webhook event idempotently; returns True if newly inserted, False if duplicate event_id."""
    existing = _fetchall(
        conn,
        "SELECT id::text AS id FROM webhook_events WHERE event_id = %s LIMIT 1",
        "SELECT id FROM webhook_events WHERE event_id = ? LIMIT 1",
        (event_id,),
    )
    if existing:
        return False
    _exec(
        conn,
        """
        INSERT INTO webhook_events
        (id, event_id, gateway_provider, event_type, gateway_order_id, gateway_payment_id, signature_valid, processing_status, payload_json)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        """
        INSERT INTO webhook_events
        (id, event_id, gateway_provider, event_type, gateway_order_id, gateway_payment_id, signature_valid, processing_status, payload_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (new_uuid(), event_id, provider, event_type, order_id or None, gw_pay_id or None,
         bool(signature_valid) if not isinstance(conn, sqlite3.Connection) else (1 if signature_valid else 0),
         processing_status, payload_json[:4000] if payload_json else None),
    )
    return True


def request_refund(conn, farmer_uid: int, payment_id: str, amount, reason: str) -> dict:
    """Farmer requests a refund against a completed payment with strict balance & duplicate checks."""
    reason_clean = str(reason or "").strip()
    if len(reason_clean) < 5:
        raise ValueError("A detailed refund reason (minimum 5 characters) is required.")
    req_amt = to_decimal(amount)
    if req_amt <= Decimal("0.00"):
        raise ValueError("Refund amount must be greater than zero.")

    pays = _fetchall(
        conn,
        "SELECT id::text AS id, charge_id::text AS charge_id, warehouse_id::text AS warehouse_id, farmer_user_id, amount, payment_method, reference_no, status, gateway_payment_id FROM storage_payments WHERE id::text = %s",
        "SELECT id, charge_id, warehouse_id, farmer_user_id, amount, payment_method, reference_no, status, gateway_payment_id FROM storage_payments WHERE id = ?",
        (str(payment_id),),
    )
    if not pays:
        raise ValueError("Payment record not found.")
    pay = pays[0]
    if int(pay["farmer_user_id"]) != int(farmer_uid):
        raise PermissionError("Forbidden: cannot request refund for another farmer's payment.")
    if pay["status"] != "completed":
        raise ValueError(f"Only completed payments are eligible for refund (current status: '{pay['status']}').")

    prior = _fetchall(
        conn,
        "SELECT amount, status FROM refund_transactions WHERE payment_id::text = %s AND status IN ('requested', 'approved', 'processed')",
        "SELECT amount, status FROM refund_transactions WHERE payment_id = ? AND status IN ('requested', 'approved', 'processed')",
        (pay["id"],),
    )
    for r in prior:
        if r["status"] in ("requested", "approved"):
            raise ValueError("An active refund request is already pending review for this payment.")

    already_refunded = sum((to_decimal(r["amount"]) for r in prior if r["status"] == "processed"), Decimal("0.00"))
    max_refundable = (to_decimal(pay["amount"]) - already_refunded).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if max_refundable <= Decimal("0.00"):
        raise ValueError("Payment has already been fully refunded.")
    if req_amt > max_refundable:
        raise ValueError(f"Requested refund (₹{req_amt}) exceeds maximum refundable balance (₹{max_refundable}).")

    refund_method = "gateway" if pay["payment_method"] == "online_upi" else "cash"
    ref_id = new_uuid()
    ref_code = f"RFD-{secrets.token_hex(4).upper()}"
    _exec(
        conn,
        """
        INSERT INTO refund_transactions
        (id, refund_ref, payment_id, charge_id, warehouse_id, farmer_user_id, requested_by, refund_method, amount, currency, reason, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'INR', %s, 'requested')
        """,
        """
        INSERT INTO refund_transactions
        (id, refund_ref, payment_id, charge_id, warehouse_id, farmer_user_id, requested_by, refund_method, amount, currency, reason, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'INR', ?, 'requested')
        """,
        (ref_id, ref_code, pay["id"], pay["charge_id"], pay["warehouse_id"], int(farmer_uid),
         int(farmer_uid), refund_method, float(req_amt), reason_clean),
    )
    return {
        "refund_id": ref_id,
        "refund_ref": ref_code,
        "payment_id": pay["id"],
        "refund_method": refund_method,
        "amount": str(req_amt),
        "status": "requested",
    }


def decide_refund(conn, refund_id: str, admin_uid, decision: str, decision_notes: str = "") -> dict:
    """Platform Admin approves (and processes gateway/cash refund) or rejects a refund request."""
    dec = str(decision or "").strip().lower()
    if dec not in ("approve", "reject"):
        raise ValueError("decision must be 'approve' or 'reject'.")

    rows = _fetchall(
        conn,
        """
        SELECT r.id::text AS id, r.refund_ref, r.payment_id::text AS payment_id, r.charge_id::text AS charge_id,
               r.warehouse_id::text AS warehouse_id, r.farmer_user_id, r.refund_method, r.amount, r.status,
               p.gateway_payment_id, p.amount AS payment_amount
        FROM refund_transactions r
        JOIN storage_payments p ON p.id = r.payment_id
        WHERE r.id::text = %s
        """,
        """
        SELECT r.id, r.refund_ref, r.payment_id, r.charge_id,
               r.warehouse_id, r.farmer_user_id, r.refund_method, r.amount, r.status,
               p.gateway_payment_id, p.amount AS payment_amount
        FROM refund_transactions r
        JOIN storage_payments p ON p.id = r.payment_id
        WHERE r.id = ?
        """,
        (str(refund_id),),
    )
    if not rows:
        raise ValueError("Refund request not found.")
    rf = rows[0]
    if rf["status"] != "requested":
        raise ValueError(f"Duplicate refund decision rejected: already in status '{rf['status']}'.")

    approver_int = int(admin_uid) if str(admin_uid).isdigit() else 0
    if dec == "reject":
        _exec(
            conn,
            "UPDATE refund_transactions SET status = 'rejected', approved_by = %s, decision_notes = %s, decided_at = NOW() WHERE id::text = %s",
            "UPDATE refund_transactions SET status = 'rejected', approved_by = ?, decision_notes = ?, decided_at = datetime('now') WHERE id = ?",
            (approver_int, decision_notes or "Rejected by Admin", rf["id"]),
        )
        return {"ok": True, "refund_id": rf["id"], "refund_ref": rf["refund_ref"], "status": "rejected"}

    # Re-validate refundable balance before processing
    prior_processed = _fetchall(
        conn,
        "SELECT amount FROM refund_transactions WHERE payment_id::text = %s AND status = 'processed'",
        "SELECT amount FROM refund_transactions WHERE payment_id = ? AND status = 'processed'",
        (rf["payment_id"],),
    )
    already_refunded = sum((to_decimal(x["amount"]) for x in prior_processed), Decimal("0.00"))
    rf_amt = to_decimal(rf["amount"])
    if already_refunded + rf_amt > to_decimal(rf["payment_amount"]):
        raise ValueError("Refund exceeds remaining refundable amount on payment.")

    gw_refund_id = None
    if rf["refund_method"] == "gateway":
        adapter = PaymentGatewayAdapter()
        gw_res = adapter.create_refund(rf.get("gateway_payment_id"), rf_amt, {"refund_ref": rf["refund_ref"]})
        gw_refund_id = gw_res["gateway_refund_id"]
    else:
        gw_refund_id = f"CASH-RFD-{secrets.token_hex(3).upper()}"

    _exec(
        conn,
        "UPDATE refund_transactions SET status = 'processed', approved_by = %s, gateway_refund_id = %s, decision_notes = %s, decided_at = NOW(), processed_at = NOW() WHERE id::text = %s",
        "UPDATE refund_transactions SET status = 'processed', approved_by = ?, gateway_refund_id = ?, decision_notes = ?, decided_at = datetime('now'), processed_at = datetime('now') WHERE id = ?",
        (approver_int, gw_refund_id, decision_notes or "Approved and processed by Admin", rf["id"]),
    )

    ch = get_charge_with_outstanding(conn, rf["charge_id"])
    new_paid = max(Decimal("0.00"), (ch["paid_dec"] - rf_amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))
    new_ch_status = "invoiced" if new_paid < ch["total_dec"] else ch["status"]
    _exec(
        conn,
        "UPDATE storage_charges SET paid_amount = %s, status = %s, updated_at = NOW() WHERE id::text = %s",
        "UPDATE storage_charges SET paid_amount = ?, status = ?, updated_at = datetime('now') WHERE id = ?",
        (float(new_paid), new_ch_status, ch["id"]),
    )
    return {
        "ok": True,
        "refund_id": rf["id"],
        "refund_ref": rf["refund_ref"],
        "status": "processed",
        "gateway_refund_id": gw_refund_id,
        "amount": str(rf_amt),
    }


def _pdf_escape(text: str) -> str:
    ascii_safe = str(text or "").encode("latin-1", "replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_receipt_pdf(receipt: dict) -> bytes:
    """Generate a clean, standards-compliant PDF 1.4 receipt with zero external dependencies."""
    lines = [
        ("KrishiSense AgriStore — Official Payment Receipt", 15, True),
        ("--------------------------------------------------------------", 10, False),
        (f"Receipt Number      : {receipt.get('receipt_no', '-')}", 11, True),
        (f"Receipt Status      : {str(receipt.get('receipt_status', 'issued')).upper()}", 10, False),
        (f"Issued Timestamp    : {str(receipt.get('issued_at', ''))[:19]}", 10, False),
        ("", 10, False),
        (f"Farmer Reference    : {receipt.get('farmer_ref', '-')}", 10, False),
        (f"Warehouse           : {receipt.get('warehouse_name', '-')} ({receipt.get('location', '')}, {receipt.get('district', '')})", 10, False),
        (f"Storage Lot Code    : {receipt.get('lot_code', '-')}", 10, False),
        (f"Payment Reference   : {receipt.get('payment_reference', '-')}", 10, False),
        (f"Payment Method      : {receipt.get('payment_method', '-')}", 10, False),
        (f"Gateway / Cash Ref  : {receipt.get('gateway_transaction_ref') or '-'}", 10, False),
        ("", 10, False),
        (f"Amount Received     : INR {float(receipt.get('amount_received') or 0):.2f} ({receipt.get('currency', 'INR')})", 12, True),
        (f"Outstanding Balance : INR {float(receipt.get('outstanding_balance') or 0):.2f}", 10, False),
        ("--------------------------------------------------------------", 10, False),
        ("Verified server-side by KrishiSense AgriStore Financial Engine.", 9, False),
    ]
    ops = ["BT"]
    y = 750
    for txt, size, bold in lines:
        font = "/F2" if bold else "/F1"
        ops.append(f"{font} {size} Tf 1 0 0 1 54 {y} Tm ({_pdf_escape(txt)}) Tj")
        y -= 22 if size >= 12 else 18
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> endobj\n",
        f"6 0 obj << /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)
