"""v0.95 isolated SQLite candidate checks; no product database or runtime."""
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "contracts" / "db"
H = "a" * 64

def new_db(*files):
    db = sqlite3.connect(":memory:")
    for file in files:
        db.executescript((D / file).read_text(encoding="utf-8"))
    assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
    return db

def snapshot(db, sid, project="P", profile="default"):
    db.execute("INSERT INTO snapshot VALUES(?,?,?,?,?,?,?,?,?,?)",
               (sid, project, "r1", 0, profile, H, "parser", 1, "now", "indexing"))

def record(db, sid, eid, kind, rev=1, digest=H):
    db.execute("INSERT INTO record VALUES(?,?,?,?,?,?,?,?)",
               (sid, eid, kind, eid, rev, digest, "fixture", "{}"))

def comb(db, sid, eid, kind, rev=1, digest=H):
    db.execute("INSERT INTO comb_record VALUES(?,?,?,?,?,?)",
               (sid, eid, kind, rev, digest, "{}"))

def both(db, sid, eid, kind, rev=1):
    record(db, sid, eid, kind, rev)
    comb(db, sid, eid, kind, rev)

def run(db, project, rid, rev=1):
    db.execute("""INSERT INTO exploration_run
        (run_id,project_id,snapshot_id,profile_id,plan_id,plan_revision,input_digest,
         run_revision,state,total,next_ordinal,exhausted,budget,frozen_input_json,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (rid,project,"S","default","PLAN",rev,H,1,"queued",None,"0",0,"1","{}","now","now"))

class TypedIndex(unittest.TestCase):
    def setUp(self):
        self.db = new_db("index-v1.sql", "combination-index-typed-candidate.sql")
        snapshot(self.db,"S")
        snapshot(self.db,"T",profile="other")
        for eid,kind in (("OP","OperationDefinition"),("G","GapRecord"),("A","GapAction"),
                         ("DT","DecisionTable"),("IC","InteractionCase")):
            both(self.db,"S",eid,kind)

    def tearDown(self):
        self.db.close()

    def reject(self, sql, values=()):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql,values)

    def test_valid_typed_graph(self):
        d=self.db
        d.execute("INSERT INTO comb_operation(snapshot_id,operation_id) VALUES('S','OP')")
        d.execute("INSERT INTO comb_table(snapshot_id,table_id) VALUES('S','DT')")
        d.execute("INSERT INTO comb_interaction(snapshot_id,case_id) VALUES('S','IC')")
        d.execute("INSERT INTO comb_occurrence VALUES('S','IC','O1','OP','PH')")
        d.execute("INSERT INTO comb_gap(snapshot_id,gap_id,review_state,disposition,head_action_id,json) VALUES('S','G','candidate','open','A','{}')")
        self.assertEqual(d.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_old_wrong_kind_accepted(self):
        with new_db("index-v1.sql","combination-index-candidate.sql") as old:
            snapshot(old,"S"); both(old,"S","G","GapRecord")
            old.execute("INSERT INTO comb_operation VALUES('S','G')")
            self.assertEqual(old.execute("PRAGMA foreign_key_check").fetchall(),[])
        old.close()

    def test_wrong_kind(self):
        for table,col,eid in (("comb_operation","operation_id","G"),
                              ("comb_table","table_id","OP"),
                              ("comb_interaction","case_id","DT")):
            with self.subTest(table=table):
                self.reject(f"INSERT INTO {table}(snapshot_id,{col}) VALUES('S',?)",(eid,))

    def test_kind_label_override(self):
        self.reject("INSERT INTO comb_operation VALUES('S','G','GapRecord')")

    def test_base_kind_mismatch(self):
        record(self.db,"S","M","GapRecord")
        with self.assertRaises(sqlite3.IntegrityError):
            comb(self.db,"S","M","OperationDefinition")

    def test_base_revision_mismatch(self):
        record(self.db,"S","M","OperationDefinition",2)
        with self.assertRaises(sqlite3.IntegrityError):
            comb(self.db,"S","M","OperationDefinition",1)

    def test_base_digest_mismatch(self):
        record(self.db,"S","M","OperationDefinition",digest="b"*64)
        with self.assertRaises(sqlite3.IntegrityError):
            comb(self.db,"S","M","OperationDefinition")

    def test_bad_digest(self):
        record(self.db,"S","M","OperationDefinition",digest="A"*64)
        with self.assertRaises(sqlite3.IntegrityError):
            comb(self.db,"S","M","OperationDefinition",digest="A"*64)

    def test_revision_bounds_and_fraction(self):
        for i,rev in enumerate((0,1.25,9007199254740992)):
            eid=f"BAD{i}"
            if rev == 0:
                with self.assertRaises(sqlite3.IntegrityError):
                    record(self.db,"S",eid,"OperationDefinition",rev)
            else:
                record(self.db,"S",eid,"OperationDefinition",rev)
                with self.assertRaises(sqlite3.IntegrityError):
                    comb(self.db,"S",eid,"OperationDefinition",rev)
        both(self.db,"S","MAX","OperationDefinition",9007199254740991)

    def test_cross_snapshot_reference(self):
        self.reject("INSERT INTO comb_operation(snapshot_id,operation_id) VALUES('T','OP')")

    def test_wrong_head_kind_and_nullable_head(self):
        q="INSERT INTO comb_gap(snapshot_id,gap_id,review_state,disposition,head_action_id,json) VALUES('S','G','candidate','open',?,'{}')"
        self.reject(q,("OP",))
        self.db.execute(q,(None,))
        self.reject("UPDATE comb_gap SET head_action_id='DT'")

    def test_parent_mutation_rejected(self):
        self.reject("UPDATE record SET revision=2 WHERE snapshot_id='S' AND entity_id='OP'")
        self.reject("UPDATE comb_record SET kind='GapRecord' WHERE snapshot_id='S' AND entity_id='OP'")

    def test_snapshot_retirement(self):
        self.db.execute("INSERT INTO comb_operation(snapshot_id,operation_id) VALUES('S','OP')")
        self.db.execute("DELETE FROM snapshot WHERE snapshot_id='S'")
        self.assertEqual(self.db.execute("SELECT count(*) FROM comb_record").fetchone(),(0,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM snapshot").fetchone(),(1,))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(),[])

class WorkScope(unittest.TestCase):
    def setUp(self):
        self.db=new_db("combination-work-scope-candidate.sql")
        run(self.db,"P","R")
    def tearDown(self):
        self.db.close()

    def test_same_project(self):
        self.db.execute("INSERT INTO work_request VALUES('P','Q',?,'R','{}')",(H,))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(),[])

    def test_cross_project(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO work_request VALUES('OTHER','Q',?,'R','{}')",(H,))

    def test_old_cross_project_accepted(self):
        with new_db("combination-work-state-candidate.sql") as old:
            run(old,"P","R")
            old.execute("INSERT INTO work_request VALUES('OTHER','Q',?,'R','{}')",(H,))
            self.assertEqual(old.execute("PRAGMA foreign_key_check").fetchall(),[])
        old.close()

    def test_work_revision_bounds(self):
        with self.assertRaises(sqlite3.IntegrityError):
            run(self.db,"P","R2",9007199254740992)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE exploration_run SET run_revision=1.5")
        run(self.db,"P","R3",9007199254740991)

if __name__ == "__main__":
    unittest.main(verbosity=2)
