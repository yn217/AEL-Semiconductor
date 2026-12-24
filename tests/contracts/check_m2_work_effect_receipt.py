"""Candidate test using temporary SQLite files, not a production recovery runner."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
H = "a" * 64

def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("PRAGMA foreign_keys=ON")
    return db

def install(db, script):
    db.executescript((ROOT / "contracts" / "db" / script).read_text(encoding="utf-8"))

def worker(path, cut):
    db = connect(path)
    db.execute("BEGIN IMMEDIATE")
    existing = db.execute("SELECT 1 FROM work_operation_receipt WHERE project_id='P' AND operation_id='O'").fetchone()
    if existing is None:
        db.execute("UPDATE exploration_run SET run_revision=2,next_ordinal='1' WHERE run_id='R' AND run_revision=1")
        db.execute("INSERT INTO work_request VALUES('P','Q',?,'R','{}')",(H,))
        db.execute("INSERT INTO work_operation_receipt VALUES('P','O','Q',?,'R','advance',1,2)",(H,))
    if cut == "before_commit":
        os._exit(71)
    db.commit()
    if cut == "after_commit":
        os._exit(72)
    db.close()

class WorkEffect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"work.db"
        db = connect(self.path)
        install(db,"combination-work-scope-candidate.sql")
        install(db,"m2-work-effect-receipt-candidate.sql")
        db.execute("""INSERT INTO exploration_run
            (run_id,project_id,snapshot_id,profile_id,plan_id,plan_revision,input_digest,run_revision,state,total,next_ordinal,exhausted,budget,frozen_input_json,created_at,updated_at)
            VALUES ('R','P','S','A','PL',1,?,1,'running','2','0',0,'2','{}','t','t')""",(H,))
        db.close()
    def snapshot(self):
        db=connect(self.path)
        try:
            return (*db.execute("SELECT run_revision,next_ordinal FROM exploration_run").fetchone(),
                    db.execute("SELECT count(*) FROM work_request").fetchone()[0],
                    db.execute("SELECT count(*) FROM work_operation_receipt").fetchone()[0])
        finally:
            db.close()
    def child(self, cut):
        return subprocess.run([sys.executable,__file__,"--child",str(self.path),cut],check=False).returncode
    def test_exit_before_commit_rolls_back_effect_and_receipt(self):
        self.assertEqual(self.child("before_commit"),71)
        self.assertEqual(self.snapshot(),(1,"0",0,0))
        self.assertEqual(self.child("normal"),0)
        self.assertEqual(self.snapshot(),(2,"1",1,1))
    def test_exit_after_commit_keeps_receipt_and_replay_does_not_reapply(self):
        self.assertEqual(self.child("after_commit"),72)
        self.assertEqual(self.snapshot(),(2,"1",1,1))
        self.assertEqual(self.child("normal"),0)
        self.assertEqual(self.snapshot(),(2,"1",1,1))
    def test_wrong_digest_and_duplicate_request_are_rejected(self):
        self.assertEqual(self.child("normal"),0)
        db=connect(self.path)
        try:
            db.execute("INSERT INTO work_request VALUES('P','Q2',?,'R','{}')",(H,))
            for op,req,digest in [("O2","Q2","b"*64),("O3","Q",H)]:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("INSERT INTO work_operation_receipt VALUES('P',?,?,?,'R','advance',1,2)",(op,req,digest))
            db.execute("INSERT INTO work_operation_receipt VALUES('P','O2','Q2',?,'R','advance',1,2)",(H,))
        finally:
            db.close()

if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--child":
        worker(sys.argv[2],sys.argv[3])
    else:
        print("SQLite",sqlite3.sqlite_version,flush=True)
        unittest.main(verbosity=2)
