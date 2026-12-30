import os
import sys
import shutil
import sqlite3
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_helpers  # noqa: E402


class TestDatabaseHealthAndBackup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir, cls.u_db, cls.t_db, cls.p_db = test_helpers.create_isolated_env()
        import app as app_mod
        test_helpers.patch_app_dbs(app_mod, cls.u_db, cls.t_db, cls.p_db)
        import blueprints.assistant_module as asst_mod
        asst_mod.USER_DB_PATH = cls.u_db
        asst_mod.init_activity_table()
        import blueprints.telemetry_module as tel_mod
        tel_mod.TELEMETRY_DB = cls.t_db
        tel_mod.init_telemetry_db()
        import blueprints.qr_module as qr_mod
        qr_mod.USER_DB_PATH = cls.u_db
        qr_mod.init_qr_db()
        cls.app_mod = app_mod

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_01_tables_and_additive_indexes_exist(self):
        u_conn = sqlite3.connect(self.u_db)
        u_idxs = {r[0] for r in u_conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        u_conn.close()
        self.assertIn("idx_user_act_user_ts", u_idxs)
        self.assertIn("idx_user_act_type", u_idxs)

        t_conn = sqlite3.connect(self.t_db)
        t_idxs = {r[0] for r in t_conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        t_conn.close()
        self.assertIn("idx_disease_scans_ts", t_idxs)
        self.assertIn("idx_readings_ts", t_idxs)
        self.assertIn("idx_alerts_ack_ts", t_idxs)

    def test_02_integrity_pk_uniqueness_and_duplicate_prevention(self):
        self.assertTrue(self.app_mod.create_user("dba_user_1", "Pass1234!"))
        self.assertFalse(self.app_mod.create_user("dba_user_1", "Pass1234!"))

        u_conn = sqlite3.connect(self.u_db)
        self.assertEqual(u_conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        u_conn.execute("PRAGMA foreign_keys = ON")
        self.assertEqual(u_conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaises(sqlite3.IntegrityError):
            u_conn.execute("INSERT INTO users (username, password) VALUES (NULL, 'x')")
        u_conn.close()

    def test_03_transaction_rollback_and_backup_restore_integrity(self):
        u_conn = sqlite3.connect(self.u_db)
        before_cnt = u_conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        try:
            u_conn.execute("INSERT INTO users (username, password) VALUES ('dba_temp', 'hash')")
            u_conn.execute("INSERT INTO users (username, password) VALUES ('dba_temp', 'hash')")
            u_conn.commit()
        except sqlite3.IntegrityError:
            u_conn.rollback()
        after_cnt = u_conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        self.assertEqual(before_cnt, after_cnt)

        # Atomic backup & integrity check
        bak_path = os.path.join(self.tmp_dir, "users_backup.db")
        bak_conn = sqlite3.connect(bak_path)
        u_conn.backup(bak_conn)
        self.assertEqual(bak_conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        bak_cnt = bak_conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        self.assertEqual(bak_cnt, after_cnt)
        bak_conn.close()
        u_conn.close()


if __name__ == "__main__":
    unittest.main()
