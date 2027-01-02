"""QA Tests for Day 7 Online UPI/Gateway Payments, Cash Collections, Receipts, Idempotency & RBAC."""
import json
import os
import shutil
import sqlite3
import unittest
from unittest.mock import patch

import agristore_db as ag_db
import agristore_payments as pay_svc
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAgriStoreDay7Payments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_day7_test.db")
        cls.client = cls.app.test_client()

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()
            cls._switch_user_static("admin", "admin", is_admin=True)

            cls.wh1 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D7-1", "name": "Bantwal Store", "location": "Bantwal", "district": "Dakshina Kannada"
            }).get_json()["warehouse"]["id"]
            cls.wh2 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D7-2", "name": "Puttur Store", "location": "Puttur", "district": "Dakshina Kannada"
            }).get_json()["warehouse"]["id"]
            cls.z1 = cls.client.post("/api/agristore/admin/zones", json={
                "warehouse_id": cls.wh1, "zone_code": "Z-DRY", "name": "Dry Storage", "storage_type": "dry", "max_capacity_kg": 10000
            }).get_json()["zone_id"]
            cls.client.post("/api/agristore/admin/racks", json={
                "warehouse_id": cls.wh1, "zone_id": cls.z1, "row_label": "A", "count": 2, "capacity_kg": 5000
            })
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh1, "krishisense_user_id": 821, "username": "op821", "role": "operator"
            })
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh2, "krishisense_user_id": 822, "username": "op822", "role": "operator"
            })
            wh1_det = cls.client.get(f"/api/agristore/inventory/warehouses/{cls.wh1}").get_json()
            cls.rack_a1 = [r["id"] for r in wh1_det["zones"][0]["racks"]][0]

            cls.client.post("/api/agristore/admin/rates", json={
                "crop_name": "Arecanut", "storage_type_code": "dry", "rate_per_bag_day": "2.00", "standard_bag_weight_kg": 50
            })

            # Create two invoiced charges for farmer 921 (one for online, one for cash)
            cls.charge_online_id = cls._create_invoiced_charge(921, "farmer921", 821, "op821")
            cls.charge_cash_id = cls._create_invoiced_charge(921, "farmer921", 821, "op821")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _switch_user_static(cls, uid, username, is_admin=False):
        with cls.client.session_transaction() as s:
            s["user_id"] = uid
            s["username"] = username
            s["is_admin"] = is_admin
            if is_admin:
                s["agristore_preview_role"] = "admin"
            else:
                s.pop("agristore_preview_role", None)

    @classmethod
    def _create_invoiced_charge(cls, farmer_uid, farmer_name, op_uid, op_name):
        cls._switch_user_static(farmer_uid, farmer_name)
        bk_id = cls.client.post("/api/agristore/farmer/bookings", json={
            "warehouse_id": cls.wh1, "zone_id": cls.z1, "commodity": "Arecanut",
            "requested_kg": 500, "start_date": "2026-01-01", "end_date": "2026-01-10"
        }).get_json()["booking_id"]
        cls._switch_user_static(op_uid, op_name)
        cls.client.post(f"/api/agristore/bookings/{bk_id}/decision", json={"decision": "approve"})
        intake_id = cls.client.post("/api/agristore/intake/start", json={
            "booking_id": bk_id, "farmer_user_id": farmer_uid, "product_name": "Arecanut",
            "gross_weight_kg": 500, "tare_weight_kg": 0, "bag_count": 10
        }).get_json()["intake_id"]
        cls.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={"moisture_pct": 11.0, "outcome": "accepted"})
        al = cls.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
            "zone_id": cls.z1, "rack_id": cls.rack_a1, "deposit_date": "2026-01-01"
        }).get_json()
        lot_id, lot_code = al["lot_id"], al["lot_code"]

        cls._switch_user_static(farmer_uid, farmer_name)
        wd_id = cls.client.post("/api/agristore/farmer/withdrawals", json={
            "lot_id": lot_id, "requested_kg": 500, "preferred_date": "2026-01-10"
        }).get_json()["withdrawal_id"]
        cls._switch_user_static(op_uid, op_name)
        cls.client.post(f"/api/agristore/withdrawals/{wd_id}/decision", json={"decision": "approve"})
        cls.client.post(f"/api/agristore/withdrawals/{wd_id}/decision", json={"decision": "ready"})
        cls.client.post(f"/api/agristore/withdrawals/{wd_id}/release", json={
            "released_kg": 500, "withdrawn_bags": 10, "release_date": "2026-01-10", "qr_verification": lot_code
        })
        cls._switch_user_static(farmer_uid, farmer_name)
        chs = cls.client.get("/api/agristore/farmer/payments").get_json()["charges"]
        return [c["id"] for c in chs if c["lot_id"] == lot_id][0]

    def _switch_user(self, uid, username, is_admin=False):
        self._switch_user_static(uid, username, is_admin=is_admin)

    def test_01_online_order_tampered_amount_and_pending_failed_states(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._switch_user(921, "farmer921")

            # Modified frontend amount is rejected (verified charge is 200.00)
            bad_amt = self.client.post("/api/agristore/farmer/payments/online/order", json={
                "charge_id": self.charge_online_id, "amount": "1.00"
            })
            self.assertEqual(bad_amt.status_code, 400)

            # Valid order creation uses server-verified amount 200.00
            r_ord = self.client.post("/api/agristore/farmer/payments/online/order", json={
                "charge_id": self.charge_online_id
            })
            self.assertEqual(r_ord.status_code, 201)
            ord_d = r_ord.get_json()
            self.assertEqual(ord_d["amount"], "200.00")
            self.assertEqual(ord_d["status"], "pending")
            pay_id = ord_d["payment_id"]
            order_id = ord_d["gateway_order_id"]

            # Pending callback does NOT mark charge paid and generates NO receipt
            r_pend = self.client.post("/api/agristore/farmer/payments/online/verify", json={
                "payment_id": pay_id, "gateway_order_id": order_id, "gateway_status": "pending"
            })
            self.assertEqual(r_pend.status_code, 200)
            fp = self.client.get("/api/agristore/farmer/payments").get_json()
            ch = [c for c in fp["charges"] if c["id"] == self.charge_online_id][0]
            self.assertEqual(ch["status"], "invoiced")
            self.assertEqual(ch["outstanding_amount"], "200.00")
            self.assertEqual(len(fp["receipts"]), 0)

            # Failed payment does NOT reduce outstanding balance
            r_fail = self.client.post("/api/agristore/farmer/payments/online/verify", json={
                "payment_id": pay_id, "gateway_order_id": order_id, "gateway_status": "failed", "failure_reason": "Bank declined"
            })
            self.assertEqual(r_fail.status_code, 402)
            fp2 = self.client.get("/api/agristore/farmer/payments").get_json()
            ch2 = [c for c in fp2["charges"] if c["id"] == self.charge_online_id][0]
            self.assertEqual(ch2["outstanding_amount"], "200.00")

    def test_02_online_signature_verification_webhook_idempotency_and_receipt(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._switch_user(921, "farmer921")
            ord_d = self.client.post("/api/agristore/farmer/payments/online/order", json={
                "charge_id": self.charge_online_id, "idempotency_key": "idem-ord-1"
            }).get_json()
            pay_id = ord_d["payment_id"]
            order_id = ord_d["gateway_order_id"]

            # Invalid gateway signature rejected
            r_bad_sig = self.client.post("/api/agristore/farmer/payments/online/verify", json={
                "payment_id": pay_id, "gateway_order_id": order_id,
                "gateway_payment_id": "pay_sbx_123", "gateway_signature": "forged_sig"
            })
            self.assertEqual(r_bad_sig.status_code, 400)

            # Valid signature verified & receipt issued
            adapter = pay_svc.PaymentGatewayAdapter()
            sig = adapter.compute_signature(order_id, "pay_sbx_123")
            r_ok = self.client.post("/api/agristore/farmer/payments/online/verify", json={
                "payment_id": pay_id, "gateway_order_id": order_id,
                "gateway_payment_id": "pay_sbx_123", "gateway_signature": sig
            })
            self.assertEqual(r_ok.status_code, 200)
            ok_d = r_ok.get_json()
            self.assertEqual(ok_d["charge_status"], "paid")
            self.assertTrue(ok_d["receipt_no"].startswith("RCP-PAY-"))

            # Duplicate webhook with valid signature is idempotent (no duplicate payment or double credit)
            wh_body = json.dumps({
                "event_id": "evt_dup_1", "payment_id": pay_id, "gateway_order_id": order_id,
                "gateway_payment_id": "pay_sbx_123", "gateway_status": "captured"
            }).encode("utf-8")
            wh_sig = adapter.compute_webhook_signature(wh_body)
            r_wh = self.client.post("/api/agristore/payments/webhook", data=wh_body, content_type="application/json", headers={"X-Razorpay-Signature": wh_sig})
            self.assertEqual(r_wh.status_code, 200)
            self.assertTrue(r_wh.get_json().get("idempotent_replay"))

            # Charge paid_amount remains exactly 200.00 (not 400.00)
            fp = self.client.get("/api/agristore/farmer/payments").get_json()
            ch = [c for c in fp["charges"] if c["id"] == self.charge_online_id][0]
            self.assertEqual(float(ch["paid_amount"]), 200.0)

    def test_03_cash_collection_rbac_duplicate_prevention_and_audit(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            # Farmer selects cash payment -> reference generated, charge NOT paid yet
            self._switch_user(921, "farmer921")
            r_cash = self.client.post("/api/agristore/farmer/payments/cash", json={
                "charge_id": self.charge_cash_id
            })
            self.assertEqual(r_cash.status_code, 201)
            cd = r_cash.get_json()
            self.assertTrue(cd["cash_collection_ref"].startswith("CASH-"))
            coll_id = cd["collection_id"]

            # Farmer cannot confirm their own cash payment (403)
            self.assertEqual(self.client.post(f"/api/agristore/cash-collections/{coll_id}/confirm", json={"amount_collected": "200.00"}).status_code, 403)

            # Unassigned operator 822 cannot view or confirm wh1 collection (403)
            self._switch_user(822, "op822")
            self.assertEqual(len(self.client.get("/api/agristore/operator/cash-collections").get_json()["collections"]), 0)
            self.assertEqual(self.client.post(f"/api/agristore/cash-collections/{coll_id}/confirm", json={"amount_collected": "200.00"}).status_code, 403)

            # Assigned operator 821: wrong amount rejected (400), exact amount confirmed (200)
            self._switch_user(821, "op821")
            self.assertEqual(self.client.post(f"/api/agristore/cash-collections/{coll_id}/confirm", json={"amount_collected": "50.00"}).status_code, 400)
            r_conf = self.client.post(f"/api/agristore/cash-collections/{coll_id}/confirm", json={"amount_collected": "200.00"})
            self.assertEqual(r_conf.status_code, 200)
            self.assertTrue(r_conf.get_json()["receipt_no"].startswith("RCP-PAY-"))

            # Duplicate cash confirmation prevented (400)
            self.assertEqual(self.client.post(f"/api/agristore/cash-collections/{coll_id}/confirm", json={"amount_collected": "200.00"}).status_code, 400)

            # Cross-farmer isolation: farmer 922 cannot access farmer 921's receipt or initiate on 921's charge
            self._switch_user(922, "farmer922")
            self.assertEqual(self.client.get(f"/api/agristore/payments/receipts/{r_conf.get_json()['receipt_no']}").status_code, 403)
            self.assertEqual(self.client.post("/api/agristore/farmer/payments/cash", json={"charge_id": self.charge_cash_id}).status_code, 403)

            # Admin network overview & audit logs
            self._switch_user("admin", "admin", is_admin=True)
            ov = self.client.get("/api/agristore/admin/payments/overview").get_json()
            self.assertEqual(ov["summary"]["total_online_payments"], "200.00")
            self.assertEqual(ov["summary"]["total_cash_payments"], "200.00")
            self.assertEqual(ov["summary"]["total_successful_amount"], "400.00")
            self.assertEqual(ov["summary"]["outstanding_charges_amount"], "0.00")
            self.assertGreaterEqual(len(ov["transactions"]), 3)


if __name__ == "__main__":
    unittest.main()
