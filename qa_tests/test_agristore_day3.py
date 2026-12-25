import os
import sys
import shutil
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_helpers  # noqa: E402


class TestAgriStoreDay3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir, cls.u_db, cls.t_db, cls.p_db = test_helpers.create_isolated_env()
        import app as app_mod
        test_helpers.patch_app_dbs(app_mod, cls.u_db, cls.t_db, cls.p_db)
        import blueprints.warehouse_module as wh_mod
        wh_mod.USER_DB_PATH = cls.u_db
        wh_mod.init_warehouse_db()
        import blueprints.qr_module as qr_mod
        qr_mod.USER_DB_PATH = cls.u_db
        qr_mod.init_qr_db()
        app_mod.app.config["TESTING"] = True
        cls.app_mod = app_mod
        cls.wh_mod = wh_mod
        cls.client = app_mod.app.test_client()

        for uname in ("day3_operator", "day3_farmer_a", "day3_farmer_b"):
            app_mod.create_user(uname, "Pass1234!")

        # Admin creates warehouse & assigns day3_operator
        cls.login("day3_operator")
        with cls.client.session_transaction() as sess:
            sess["is_admin"] = True
        r_wh = cls.client.post(
            "/api/agristore/warehouses",
            json={"name": "Day3 Spice Hub", "district": "Dakshina Kannada", "capacity_kg": 3000},
        )
        assert r_wh.status_code == 201, r_wh.get_json()
        cls.wh_id = r_wh.get_json()["data"]["warehouse"]["id"]
        cls.client.get("/logout")

        # Farmer A creates booking for 500 kg -> operator approves & intakes
        cls.login("day3_farmer_a")
        r_bk = cls.client.post(
            "/api/agristore/bookings",
            json={"warehouse_id": cls.wh_id, "commodity": "Arecanut", "requested_kg": 500, "start_date": "2026-12-26"},
        )
        assert r_bk.status_code == 201
        bk_id = r_bk.get_json()["data"]["booking"]["id"]

        cls.login("day3_operator")
        assert cls.client.post(f"/api/agristore/bookings/{bk_id}/approve").status_code == 200
        r_in = cls.client.post(
            f"/api/agristore/bookings/{bk_id}/intake",
            json={"commodity": "Arecanut", "quantity_kg": 500, "quality_grade": "Grade A"},
        )
        assert r_in.status_code == 201
        cls.lot_id = r_in.get_json()["data"]["lot"]["id"]
        cls.intake_receipt_id = r_in.get_json()["data"]["receipt"]["id"]
        cls.client.get("/logout")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    @classmethod
    def login(cls, username):
        cls.client.get("/logout")
        return cls.client.post("/login", data={"username": username, "password": "Pass1234!"})

    def test_01_partial_and_full_withdrawal_inventory_capacity_and_timer(self):
        # Unauthorized farmer B cannot request withdrawal of farmer A's lot
        self.login("day3_farmer_b")
        self.assertEqual(
            self.client.post(f"/api/agristore/lots/{self.lot_id}/withdrawals", json={"requested_kg": 100}).status_code,
            403,
        )

        # Farmer A cannot request more than remaining 500 kg
        self.login("day3_farmer_a")
        self.assertEqual(
            self.client.post(f"/api/agristore/lots/{self.lot_id}/withdrawals", json={"requested_kg": 600}).status_code,
            409,
        )

        # Partial withdrawal request (200 kg of 500 kg)
        r_wd1 = self.client.post(
            f"/api/agristore/lots/{self.lot_id}/withdrawals",
            json={"requested_kg": 200, "notes": "First dispatch"},
        )
        self.assertEqual(r_wd1.status_code, 201)
        wd1_id = r_wd1.get_json()["data"]["withdrawal"]["id"]

        # Unauthorized farmer B cannot approve withdrawal
        self.login("day3_farmer_b")
        self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd1_id}/approve").status_code, 403)

        # Operator approves partial withdrawal of 200 kg
        self.login("day3_operator")
        r_rel1 = self.client.post(f"/api/agristore/withdrawals/{wd1_id}/approve", json={"released_kg": 200})
        self.assertEqual(r_rel1.status_code, 200)
        d1 = r_rel1.get_json()["data"]
        self.assertEqual(d1["lot_status"], "partially_released")
        self.assertEqual(d1["remaining_quantity_kg"], 300.0)
        TestAgriStoreDay3.partial_receipt_id = d1["receipt"]["id"]

        # Duplicate release rejected (409)
        self.assertEqual(self.client.post(f"/api/agristore/withdrawals/{wd1_id}/approve").status_code, 409)

        # Timer must NOT stop after partial withdrawal
        bill1 = self.client.get(f"/api/agristore/lots/{self.lot_id}/billing").get_json()["data"]["billing"]
        self.assertFalse(bill1["timer_stopped"])
        self.assertEqual(bill1["original_quantity_kg"], 500.0)
        self.assertEqual(bill1["remaining_quantity_kg"], 300.0)
        self.assertEqual(bill1["released_quantity_kg"], 200.0)
        # 200 * 0.05 * 1 = 10.0 finalized, 300 * 0.05 * 1 = 15.0 accrued, total = 25.0 (no double billing!)
        self.assertEqual(bill1["finalized_total_inr"], 10.0)
        self.assertEqual(bill1["accrued_remaining_inr"], 15.0)
        self.assertEqual(bill1["total_charges_inr"], 25.0)

        # Warehouse used capacity decreased from 500 -> 300
        wh_list = self.client.get("/api/agristore/warehouses?scope=directory").get_json()["data"]["warehouses"]
        wh = next(w for w in wh_list if w["id"] == self.wh_id)
        self.assertEqual(wh["used_capacity_kg"], 300.0)

        # Full withdrawal of remaining 300 kg
        self.login("day3_farmer_a")
        r_wd2 = self.client.post(f"/api/agristore/lots/{self.lot_id}/withdrawals", json={"requested_kg": 300})
        self.assertEqual(r_wd2.status_code, 201)
        wd2_id = r_wd2.get_json()["data"]["withdrawal"]["id"]

        self.login("day3_operator")
        r_rel2 = self.client.post(f"/api/agristore/withdrawals/{wd2_id}/approve", json={"released_kg": 300})
        self.assertEqual(r_rel2.status_code, 200)
        d2 = r_rel2.get_json()["data"]
        self.assertEqual(d2["lot_status"], "released")
        self.assertEqual(d2["remaining_quantity_kg"], 0.0)
        TestAgriStoreDay3.final_receipt_id = d2["receipt"]["id"]

        # Verify OUT movements recorded (2 OUT + 1 IN = 3)
        movs = self.client.get(f"/api/agristore/lots/{self.lot_id}/movements").get_json()["data"]["movements"]
        out_movs = [m for m in movs if m["movement_type"] == "OUT"]
        self.assertEqual(len(out_movs), 2)
        self.assertEqual(sum(m["quantity_kg"] for m in out_movs), 500.0)

        # Timer STOPS when fully released & final billing = 10 + 15 = 25.0
        bill2 = self.client.get(f"/api/agristore/lots/{self.lot_id}/billing").get_json()["data"]["billing"]
        self.assertTrue(bill2["timer_stopped"])
        self.assertEqual(bill2["finalized_total_inr"], 25.0)
        self.assertEqual(bill2["accrued_remaining_inr"], 0.0)
        self.assertEqual(bill2["total_charges_inr"], 25.0)

    def test_02_payments_balance_and_duplicate_protection(self):
        self.login("day3_operator")
        # Partial payment of INR 10
        r_p1 = self.client.post(
            "/api/agristore/payments",
            json={"lot_id": self.lot_id, "amount_inr": 10.0, "payment_ref": "UPI-DAY3-001", "payment_mode": "upi"},
        )
        self.assertEqual(r_p1.status_code, 201)
        b1 = r_p1.get_json()["data"]["billing"]
        self.assertEqual(b1["paid_total_inr"], 10.0)
        self.assertEqual(b1["outstanding_inr"], 15.0)
        self.assertEqual(b1["payment_status"], "partial")

        # Duplicate payment_ref rejected (409)
        self.assertEqual(
            self.client.post(
                "/api/agristore/payments",
                json={"lot_id": self.lot_id, "amount_inr": 5.0, "payment_ref": "UPI-DAY3-001", "payment_mode": "upi"},
            ).status_code,
            409,
        )

        # Overpayment rejected (409)
        self.assertEqual(
            self.client.post(
                "/api/agristore/payments",
                json={"lot_id": self.lot_id, "amount_inr": 50.0, "payment_ref": "UPI-DAY3-OVER", "payment_mode": "upi"},
            ).status_code,
            409,
        )

        # Remaining payment of INR 15 -> paid & payment receipt generated
        r_p2 = self.client.post(
            "/api/agristore/payments",
            json={"lot_id": self.lot_id, "amount_inr": 15.0, "payment_ref": "UPI-DAY3-002", "payment_mode": "cash"},
        )
        self.assertEqual(r_p2.status_code, 201)
        b2 = r_p2.get_json()["data"]["billing"]
        self.assertEqual(b2["paid_total_inr"], 25.0)
        self.assertEqual(b2["outstanding_inr"], 0.0)
        self.assertEqual(b2["payment_status"], "paid")
        TestAgriStoreDay3.payment_receipt_id = r_p2.get_json()["data"]["receipt"]["id"]

    def test_03_pdf_receipts_rbac_and_qr_preservation(self):
        # Farmer A can download intake, partial, final, and payment PDF receipts
        self.login("day3_farmer_a")
        for rid in (self.intake_receipt_id, self.partial_receipt_id, self.final_receipt_id, self.payment_receipt_id):
            r_pdf = self.client.get(f"/api/agristore/receipts/{rid}/download")
            self.assertEqual(r_pdf.status_code, 200)
            self.assertEqual(r_pdf.content_type, "application/pdf")
            self.assertTrue(r_pdf.data.startswith(b"%PDF-1.4"))

        # Farmer B is blocked from Farmer A's receipts (403)
        self.login("day3_farmer_b")
        self.assertEqual(
            self.client.get(f"/api/agristore/receipts/{self.final_receipt_id}/download").status_code,
            403,
        )

        # Farmer ID QR and Storage Lot QR both still work
        self.login("day3_farmer_a")
        self.assertEqual(self.client.get("/api/qr/my-code").status_code, 200)
        r_lot_png = self.client.get(f"/api/agristore/lots/{self.lot_id}/qr/download")
        self.assertEqual(r_lot_png.status_code, 200)
        self.assertTrue(r_lot_png.data.startswith(b"\x89PNG"))

        # Operator Console is strictly separate from Client Dashboard (/agristore)
        r_client = self.client.get("/agristore")
        self.assertEqual(r_client.status_code, 200)
        self.assertNotIn(b"Operator Console", r_client.data)
        self.assertEqual(self.client.get("/agristore/operator").status_code, 403)

        self.login("day3_operator")
        r_op = self.client.get("/agristore/operator")
        self.assertEqual(r_op.status_code, 200)
        self.assertIn(b"Operator Console", r_op.data)


if __name__ == "__main__":
    unittest.main()
