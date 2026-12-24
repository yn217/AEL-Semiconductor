"""SQLite candidate checks; no shared, production, or user databases."""
import sqlite3
import unittest
from pathlib import Path

DDL = (Path(__file__).resolve().parents[2] / "contracts/db/m2-request-registry-candidate.sql").read_text(encoding="utf-8")
H = "a" * 64
INSERT = """INSERT INTO request_reservation
(project_id,request_id,operation_id,actor_ref,action,input_digest,policy_revision,lease_epoch,state,result_ref,retired)
VALUES (?,?,?,?,?,?,?,?,?,?,?)"""

class Registry(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(DDL)
        self.add()
    def tearDown(self):
        self.db.close()
    def add(self, p="P", q="Q", op="O", action="proposal", digest=H, epoch=1,
            state="reserved", ref=None, retired=0, stmt=INSERT):
        self.db.execute(stmt, (p,q,op,"actor",action,digest,"policy",epoch,state,ref,retired))
    def test_duplicate_request_cross_action(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(op="O2", action="exploration")
    def test_duplicate_operation(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(q="Q2")
    def test_two_projects_can_reuse_local_ids(self):
        self.add(p="P2")
    def test_hash_shape(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(q="Q2",op="O2",digest="A"*64)
    def test_safe_epoch(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(q="Q2",op="O2",epoch=9007199254740992)
    def test_result_not_optional_when_committed(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE request_reservation SET state='committed'")
    def test_result_forbidden_before_effect(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE request_reservation SET result_ref='receipt'")
    def test_identity_cannot_mutate(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE request_reservation SET action='exploration'")
    def test_cas_rejects_old_epoch(self):
        self.db.execute("UPDATE request_reservation SET lease_epoch=2")
        cmd = """UPDATE request_reservation SET state='intent_durable'
                 WHERE project_id='P' AND request_id='Q' AND lease_epoch=? AND state='reserved'"""
        self.assertEqual(self.db.execute(cmd,(1,)).rowcount,0)
        self.assertEqual(self.db.execute(cmd,(2,)).rowcount,1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE request_reservation SET lease_epoch=1")
    def test_retirement_preserves_identity(self):
        self.db.execute("UPDATE request_reservation SET state='committed', result_ref='receipt'")
        self.db.execute("UPDATE request_reservation SET retired=1, result_ref=NULL")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE request_reservation SET retired=0, result_ref='other'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("DELETE FROM request_reservation")
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(op="O2",stmt=INSERT.replace("INSERT INTO","INSERT OR REPLACE INTO"))
    def test_rollback_does_not_reserve(self):
        self.db.commit()
        self.add(q="Q2",op="O2")
        self.db.rollback()
        self.add(q="Q2",op="O3")

if __name__ == "__main__":
    print("SQLite",sqlite3.sqlite_version,flush=True)
    unittest.main(verbosity=2)
