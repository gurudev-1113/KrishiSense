"""QA Tests for Day 9 Complete Financial System: Refunds, PDF Receipts, Webhook Events, Allocations, Security, Localization & Video."""
import json
import os
import shutil
import sqlite3
import unittest
from unittest.mock import patch

import agristore_db as ag_db
import agristore_payments as pay_svc
from qa_tests.test_helpers import create_isolated_env, patch_app_dbs


class TestAgriStoreDay9Financials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db = create_isolated_env()
        cls.app = patch_app_dbs(cls.tmp, cls.users_db, cls.telemetry_db, cls.prices_db)
        cls.ag_sqlite = os.path.join(cls.tmp, "agristore_day9_test.db")
        cls.client = cls.app.test_client()

        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": cls.ag_sqlite}):
            ag_db.init_agristore_db()
            cls._switch_user_static("admin", "admin", is_admin=True)
            cls.wh1 = cls.client.post("/api/agristore/admin/warehouses", json={
                "code": "WH-D9-1", "name": "Mangalore Store", "location": "Mangalore", "district": "Dakshina Kannada"
            }).get_json()["warehouse"]["id"]
            cls.z1 = cls.client.post("/api/agristore/admin/zones", json={
                "warehouse_id": cls.wh1, "zone_code": "Z-DRY", "name": "Dry Storage", "storage_type": "dry", "max_capacity_kg": 10000
            }).get_json()["zone_id"]
            cls.client.post("/api/agristore/admin/racks", json={
                "warehouse_id": cls.wh1, "zone_id": cls.z1, "row_label": "A", "count": 2, "capacity_kg": 5000
            })
            cls.client.post("/api/agristore/admin/staff", json={
                "action": "assign", "warehouse_id": cls.wh1, "krishisense_user_id": 831, "username": "op831", "role": "operator"
            })
            wh1_det = cls.client.get(f"/api/agristore/inventory/warehouses/{cls.wh1}").get_json()
            cls.rack_a1 = [r["id"] for r in wh1_det["zones"][0]["racks"]][0]
            cls.client.post("/api/agristore/admin/rates", json={
                "crop_name": "Arecanut", "storage_type_code": "dry", "rate_per_bag_day": "2.00", "standard_bag_weight_kg": 50
            })

            # Seed one invoiced charge for farmer 931
            cls._switch_user_static(931, "farmer931", is_admin=False)
            bk_id = cls.client.post("/api/agristore/farmer/bookings", json={
                "warehouse_id": cls.wh1, "zone_id": cls.z1, "commodity": "Arecanut",
                "requested_kg": 500, "start_date": "2026-02-01", "end_date": "2026-02-10"
            }).get_json()["booking_id"]

            cls._switch_user_static(831, "op831", is_admin=False)
            cls.client.post(f"/api/agristore/bookings/{bk_id}/decision", json={"decision": "approve"})
            intake_id = cls.client.post("/api/agristore/intake/start", json={
                "booking_id": bk_id, "farmer_user_id": 931, "product_name": "Arecanut",
                "gross_weight_kg": 500, "tare_weight_kg": 0, "bag_count": 10
            }).get_json()["intake_id"]
            cls.client.post(f"/api/agristore/intake/{intake_id}/inspect", json={"moisture_pct": 11.0, "outcome": "accepted"})
            al = cls.client.post(f"/api/agristore/intake/{intake_id}/allocate", json={
                "zone_id": cls.z1, "rack_id": cls.rack_a1, "deposit_date": "2026-02-01"
            }).get_json()
            lot_id, lot_code = al["lot_id"], al["lot_code"]

            cls._switch_user_static(931, "farmer931", is_admin=False)
            wd_id = cls.client.post("/api/agristore/farmer/withdrawals", json={
                "lot_id": lot_id, "requested_kg": 500, "preferred_date": "2026-02-10"
            }).get_json()["withdrawal_id"]
            cls._switch_user_static(831, "op831", is_admin=False)
            cls.client.post(f"/api/agristore/withdrawals/{wd_id}/decision", json={"decision": "approve"})
            cls.client.post(f"/api/agristore/withdrawals/{wd_id}/decision", json={"decision": "ready"})
            cls.client.post(f"/api/agristore/withdrawals/{wd_id}/release", json={
                "released_kg": 500, "withdrawn_bags": 10, "release_date": "2026-02-10", "qr_verification": lot_code
            })

            cls._switch_user_static(931, "farmer931", is_admin=False)
            chs = cls.client.get("/api/agristore/farmer/payments").get_json()["charges"]
            cls.charge_id = [c["id"] for c in chs if c["lot_id"] == lot_id][0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _switch_user_static(cls, uid, username, is_admin=False):
        with cls.client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = uid
            sess["username"] = username
            sess["is_admin"] = is_admin
            sess["active_role"] = "admin" if is_admin else "farmer"

    def _switch_user(self, uid, username, is_admin=False):
        self._switch_user_static(uid, username, is_admin=is_admin)

    def test_01_payment_allocation_webhook_event_and_pdf_receipt(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._switch_user(931, "farmer931")
            r_ord = self.client.post("/api/agristore/farmer/payments/online/order", json={"charge_id": self.charge_id})
            self.assertEqual(r_ord.status_code, 201)
            ord_d = r_ord.get_json()
            self.payment_id = ord_d["payment_id"]
            order_id = ord_d["gateway_order_id"]

            # Process via verified webhook
            adapter = pay_svc.PaymentGatewayAdapter()
            wh_payload = json.dumps({
                "event_id": "evt_day9_wh_001",
                "payment_id": self.payment_id,
                "gateway_order_id": order_id,
                "gateway_payment_id": "pay_sbx_day9_001",
                "gateway_status": "captured",
            }).encode("utf-8")
            wh_sig = adapter.compute_webhook_signature(wh_payload)
            r_wh = self.client.post(
                "/api/agristore/payments/webhook",
                data=wh_payload,
                content_type="application/json",
                headers={"X-Razorpay-Signature": wh_sig},
            )
            self.assertEqual(r_wh.status_code, 200)
            wh_res = r_wh.get_json()
            self.assertTrue(wh_res["ok"])
            rcp_no = wh_res["receipt_no"]

            # Duplicate webhook must be marked duplicate and not double-credit
            r_wh2 = self.client.post(
                "/api/agristore/payments/webhook",
                data=wh_payload,
                content_type="application/json",
                headers={"X-Razorpay-Signature": wh_sig},
            )
            self.assertEqual(r_wh2.status_code, 200)
            self.assertTrue(r_wh2.get_json().get("webhook_duplicate"))

            # Verify payment_allocations + webhook_events rows exist
            sconn = sqlite3.connect(self.ag_sqlite)
            alloc_cnt = sconn.execute("SELECT COUNT(*) FROM payment_allocations WHERE payment_id=?", (self.payment_id,)).fetchone()[0]
            wh_cnt = sconn.execute("SELECT COUNT(*) FROM webhook_events WHERE event_id='evt_day9_wh_001'").fetchone()[0]
            sconn.close()
            self.assertEqual(alloc_cnt, 1)
            self.assertEqual(wh_cnt, 1)

            # PDF receipt download works for owner and blocks other farmers
            r_pdf = self.client.get(f"/api/agristore/payments/receipts/{rcp_no}/pdf")
            self.assertEqual(r_pdf.status_code, 200)
            self.assertEqual(r_pdf.mimetype, "application/pdf")
            self.assertTrue(r_pdf.data.startswith(b"%PDF-1.4"))

            self._switch_user(999, "other_farmer")
            self.assertEqual(self.client.get(f"/api/agristore/payments/receipts/{rcp_no}/pdf").status_code, 403)

    def test_02_refund_validation_and_admin_approval_workflow(self):
        with patch.dict(os.environ, {"AGRISTORE_TEST_SQLITE_PATH": self.ag_sqlite}):
            self._switch_user(931, "farmer931")
            pays = self.client.get("/api/agristore/farmer/payments").get_json()["payments"]
            completed = [p for p in pays if p["status"] == "completed"][0]
            pid = completed["id"]
            amt = float(completed["amount"])

            # Invalid reason / excessive amount rejected
            self.assertEqual(self.client.post("/api/agristore/farmer/refunds", json={"payment_id": pid, "amount": amt, "reason": "no"}).status_code, 400)
            self.assertEqual(self.client.post("/api/agristore/farmer/refunds", json={"payment_id": pid, "amount": amt + 500, "reason": "Overcharge check"}).status_code, 400)

            # Other farmer blocked
            self._switch_user(999, "other_farmer")
            self.assertEqual(self.client.post("/api/agristore/farmer/refunds", json={"payment_id": pid, "amount": 50, "reason": "Other farmer attempt"}).status_code, 403)

            # Valid partial refund request
            self._switch_user(931, "farmer931")
            r_req = self.client.post("/api/agristore/farmer/refunds", json={"payment_id": pid, "amount": 50, "reason": "Early withdrawal adjustment"})
            self.assertEqual(r_req.status_code, 201)
            ref_id = r_req.get_json()["refund_id"]

            # Duplicate active refund request rejected
            self.assertEqual(self.client.post("/api/agristore/farmer/refunds", json={"payment_id": pid, "amount": 10, "reason": "Duplicate request"}).status_code, 400)

            # Non-admin cannot approve refund
            self.assertEqual(self.client.post(f"/api/agristore/admin/refunds/{ref_id}/decision", json={"decision": "approve"}).status_code, 403)

            # Admin approves and processes refund
            self._switch_user("admin", "admin", is_admin=True)
            r_dec = self.client.post(f"/api/agristore/admin/refunds/{ref_id}/decision", json={"decision": "approve", "decision_notes": "Verified"})
            self.assertEqual(r_dec.status_code, 200)
            dec_d = r_dec.get_json()
            self.assertEqual(dec_d["status"], "processed")
            self.assertTrue(str(dec_d["gateway_refund_id"]).startswith("rfnd_sbx_"))

            # Duplicate approval rejected
            self.assertEqual(self.client.post(f"/api/agristore/admin/refunds/{ref_id}/decision", json={"decision": "approve"}).status_code, 400)

            # Admin financial overview includes refund totals and webhook events
            ov = self.client.get("/api/agristore/admin/payments/overview").get_json()
            self.assertEqual(ov["summary"]["total_refunded_amount"], "50.00")
            self.assertGreaterEqual(len(ov.get("webhook_events", [])), 1)
            self.assertGreaterEqual(len(ov.get("refunds", [])), 1)

    def test_03_security_localization_and_video_streaming(self):
        # 1. No hardcoded admin123 shortcut in app.py
        with open("app.py", "r", encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("username == 'admin123'", src)
        self.assertNotIn("password == 'admin123'", src)

        # 2. Centralized localization helpers & Kannada payment/video keys present
        with open("static/js/lang-toggle.js", "r", encoding="utf-8") as f:
            js = f.read()
        for token in ("window.ksT", ".lang-seg button[data-lang]", "pay.downloadPdf", "video.watchBtn", "status.processed"):
            self.assertIn(token, js)

        # 3. Video streaming endpoint supports byte-range MP4
        r_vid = self.client.get("/static/videos/krishisense.mp4", headers={"Range": "bytes=0-1023"})
        self.assertIn(r_vid.status_code, (200, 206))
        self.assertEqual(r_vid.mimetype, "video/mp4")
        self.assertEqual(r_vid.headers.get("Accept-Ranges"), "bytes")
        r_vid.close()
