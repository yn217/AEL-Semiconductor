"""v0.97 isolated, file-backed SQLite migration rehearsal (synthetic data only).

Never call the helpers on a product database. No publish, live migration, or
cross-store atomicity guarantee. All paths in tests are temporary.
"""
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "contracts/db/combination-work-state-candidate.sql"
NEW = ROOT / "contracts/db/combination-work-scope-candidate.sql"
TABLES = {
    "exploration_run": "run_id project_id snapshot_id profile_id plan_id plan_revision input_digest run_revision state total next_ordinal exhausted budget frozen_input_json created_at updated_at",
    "exploration_item": "run_id target_key ordinal status revision attempts lease_token lease_until output_json evaluation_status diagnostic_json",
    "exploration_attempt": "run_id target_key attempt_no lease_token started_at ended_at result detail_json",
    "exploration_dependency": "run_id target_key depends_on",
    "work_request": "project_id request_id request_digest run_id response_json",
}
H = "a" * 64
BIG = "90071992547409931234567890"

class Rejected(Exception):
    pass

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def open_db(path, ro=False):
    db = sqlite3.connect(path.resolve().as_uri() + ("?mode=ro" if ro else "?mode=rwc"), uri=True)
    db.execute("PRAGMA foreign_keys=ON")
    assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
    return db

def make_db(path, ddl):
    if path.exists():
        raise Rejected("destination_exists")
    with closing(open_db(path)) as db:
        db.executescript(ddl.read_text(encoding="utf-8"))

def schema_signature(db):
    # Exact fixture DDL structural signature, not general SQLite DDL equivalence.
    rows = db.execute("""SELECT type,name,tbl_name,sql FROM sqlite_schema
        WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name""").fetchall()
    return (db.execute("PRAGMA user_version").fetchone()[0],
            db.execute("PRAGMA application_id").fetchone()[0], rows)

def expected(ddl):
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(ddl.read_text(encoding="utf-8"))
        return schema_signature(db)

def check(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise Rejected("integrity")
    if db.execute("PRAGMA foreign_key_check").fetchall():
        raise Rejected("foreign_key")

def rows(db):
    # Preserve SQL scalar types, text (including JSON bytes interpreted as text),
    # IDs, every attempt and request response; no SELECT *.
    return {table: db.execute(f"SELECT {','.join(cols.split())} FROM {table} ORDER BY {','.join(str(i+1) for i in range(len(cols.split())))}").fetchall()
            for table, cols in TABLES.items()}

def require_quiescent(db):
    if db.execute("SELECT 1 FROM exploration_run WHERE state IN ('queued','running','pausing','canceling') LIMIT 1").fetchone():
        raise Rejected("active_run")
    if db.execute("SELECT 1 FROM exploration_item WHERE status='running' OR lease_token IS NOT NULL OR lease_until IS NOT NULL LIMIT 1").fetchone():
        raise Rejected("active_lease")
    if db.execute("SELECT 1 FROM exploration_attempt WHERE ended_at IS NULL LIMIT 1").fetchone():
        raise Rejected("open_attempt")

def backup(source, destination):
    if destination.exists():
        raise Rejected("backup_exists")
    with closing(open_db(source, True)) as src, closing(open_db(destination)) as dst:
        src.backup(dst)
        check(dst)
    return sha(destination)

def migrate(backup_path, backup_digest, stage, interrupt_after=None):
    if sha(backup_path) != backup_digest:
        raise Rejected("backup_digest")
    if stage.exists():
        raise Rejected("destination_exists")
    with closing(open_db(backup_path, True)) as src:
        if schema_signature(src) != expected(OLD):
            raise Rejected("unknown_variant")
        check(src)
        require_quiescent(src)
        original = rows(src)
    make_db(stage, NEW)
    with closing(open_db(stage)) as dst:
        try:
            dst.execute("BEGIN IMMEDIATE")
            for table, cols in TABLES.items():
                names = ",".join(cols.split())
                placeholders = ",".join("?" for _ in cols.split())
                dst.executemany(f"INSERT INTO {table}({names}) VALUES({placeholders})",
                                original[table])
                if interrupt_after == table:
                    raise Rejected("injected_stop")
            check(dst)
            if rows(dst) != original:
                raise Rejected("row_mismatch")
            dst.commit()
        except BaseException:
            dst.rollback()
            raise
        check(dst)
        if schema_signature(dst) != expected(NEW) or rows(dst) != original:
            raise Rejected("postcheck")
    # This only returns a verified STAGING file. Never activates it.

def populate(path):
    with closing(open_db(path)) as db:
        db.execute("INSERT INTO exploration_run VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   ("RUN","P","S","default","PLAN",1,H,7,"paused",BIG,"2",0,BIG,'{"source":"fixture"}',"t0","t1"))
        db.executemany("INSERT INTO exploration_item VALUES(?,?,?,?,?,?,?,?,?,?,?)",[
            ("RUN","A","0","reviewed",2,1,None,None,'{"answer":"candidate"}',"valid","[]"),
            ("RUN","B","1","queued",1,0,None,None,None,"not_evaluated","[]")])
        db.execute("INSERT INTO exploration_attempt VALUES(?,?,?,?,?,?,?,?)",
                   ("RUN","A",1,"OLD-LEASE","t0","t1","done",'{"note":"history"}'))
        db.execute("INSERT INTO exploration_dependency VALUES('RUN','B','A')")
        db.execute("INSERT INTO work_request VALUES(?,?,?,?,?)",("P","REQ",H,"RUN",'{"operation":"original"}'))
        db.commit()

class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "old.db"
        self.bak = self.root / "backup.db"
        self.stage = self.root / "stage.db"
        make_db(self.source, OLD)
        populate(self.source)

    def modify(self, sql, args=()):
        with closing(open_db(self.source)) as db:
            db.execute(sql,args)
            db.commit()

    def rehearsal(self, interrupt_after=None):
        before = sha(self.source)
        d = backup(self.source,self.bak)
        try:
            migrate(self.bak,d,self.stage,interrupt_after)
        finally:
            self.assertEqual(sha(self.source),before)
            self.assertEqual(sha(self.bak),d)

    def test_preserved_all_five_tables(self):
        self.rehearsal()
        with closing(open_db(self.source,True)) as src,closing(open_db(self.stage,True)) as dst:
            self.assertEqual(rows(src),rows(dst))
            self.assertEqual(dst.execute("SELECT total FROM exploration_run").fetchone(),(BIG,))
            self.assertEqual(dst.execute("SELECT response_json FROM work_request").fetchone(),('{"operation":"original"}',))
            self.assertEqual(src.execute("PRAGMA user_version").fetchone(),dst.execute("PRAGMA user_version").fetchone())
            self.assertNotEqual(schema_signature(src),schema_signature(dst))

    def test_repeat_does_not_overwrite(self):
        self.rehearsal()
        previous=sha(self.stage)
        with self.assertRaisesRegex(Rejected,"destination_exists"):
            migrate(self.bak,sha(self.bak),self.stage)
        self.assertEqual(sha(self.stage),previous)
        other=self.root/"other.db"
        migrate(self.bak,sha(self.bak),other)
        with closing(open_db(self.stage,True)) as a,closing(open_db(other,True)) as b:
            self.assertEqual(rows(a),rows(b))

    def test_cross_project_legacy_request_blocks(self):
        self.modify("UPDATE work_request SET project_id='OTHER'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.rehearsal()
        self.assert_empty_stage()

    def test_unsafe_revision_blocks(self):
        self.modify("UPDATE exploration_run SET plan_revision=9007199254740992")
        with self.assertRaises(sqlite3.IntegrityError):
            self.rehearsal()
        self.assert_empty_stage()

    def test_fractional_attempt_revision_blocks(self):
        self.modify("UPDATE exploration_item SET revision=1.5")
        with self.assertRaises(sqlite3.IntegrityError):
            self.rehearsal()
        self.assert_empty_stage()

    def test_unknown_version_blocks(self):
        self.modify("PRAGMA user_version=99")
        with self.assertRaisesRegex(Rejected,"unknown_variant"):
            self.rehearsal()
        self.assertFalse(self.stage.exists())

    def test_same_version_unknown_layout_blocks(self):
        self.modify("CREATE TABLE extra (id TEXT)")
        with self.assertRaisesRegex(Rejected,"unknown_variant"):
            self.rehearsal()
        self.assertFalse(self.stage.exists())

    def test_active_run_blocks(self):
        self.modify("UPDATE exploration_run SET state='running'")
        with self.assertRaisesRegex(Rejected,"active_run"):
            self.rehearsal()
        self.assertFalse(self.stage.exists())

    def test_active_lease_blocks(self):
        self.modify("UPDATE exploration_item SET status='running',lease_token='live',lease_until='t9' WHERE target_key='B'")
        with self.assertRaisesRegex(Rejected,"active_lease"):
            self.rehearsal()
        self.assertFalse(self.stage.exists())

    def test_open_attempt_blocks(self):
        self.modify("UPDATE exploration_attempt SET ended_at=NULL")
        with self.assertRaisesRegex(Rejected,"open_attempt"):
            self.rehearsal()
        self.assertFalse(self.stage.exists())

    def test_tampered_backup_blocks(self):
        d=backup(self.source,self.bak)
        with closing(open_db(self.bak)) as db:
            db.execute("UPDATE work_request SET response_json='{}'")
            db.commit()
        with self.assertRaisesRegex(Rejected,"backup_digest"):
            migrate(self.bak,d,self.stage)
        self.assertFalse(self.stage.exists())

    def assert_empty_stage(self):
        with closing(open_db(self.stage,True)) as db:
            self.assertTrue(all(not r for r in rows(db).values()))
            check(db)

    def test_interruption_after_each_copy_step(self):
        d=backup(self.source,self.bak)
        before=sha(self.source)
        for i,table in enumerate(TABLES):
            self.stage=self.root/f"stage-{i}.db"
            with self.subTest(table=table):
                with self.assertRaisesRegex(Rejected,"injected_stop"):
                    migrate(self.bak,d,self.stage,table)
                self.assert_empty_stage()
        self.assertEqual(sha(self.source),before)
        self.assertEqual(sha(self.bak),d)

    def test_wal_backup_contains_committed_changes(self):
        with closing(open_db(self.source)) as src:
            self.assertEqual(src.execute("PRAGMA journal_mode=WAL").fetchone(),("wal",))
            src.execute("PRAGMA wal_autocheckpoint=0")
            src.execute("UPDATE work_request SET response_json='{\"wal\":true}'")
            src.commit()
            self.assertTrue(Path(str(self.source)+"-wal").exists())
            d=backup(self.source,self.bak)
            migrate(self.bak,d,self.stage)
            with closing(open_db(self.stage,True)) as dst:
                self.assertEqual(dst.execute("SELECT response_json FROM work_request").fetchone(),('{"wal":true}',))

    def test_process_exit_inside_transaction(self):
        make_db(self.stage,NEW)
        before=sha(self.source)
        child="""import sqlite3,sys,os
db=sqlite3.connect(sys.argv[1])
db.execute('BEGIN IMMEDIATE')
db.execute("INSERT INTO exploration_run VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
 ('R','P','S','default','PLAN',1,'a'*64,1,'paused',None,'0',0,'1','{}','t0','t0'))
os._exit(73)
"""
        result=subprocess.run([sys.executable,"-c",child,str(self.stage)],check=False)
        self.assertEqual(result.returncode,73)
        # RW reopen allows SQLite to roll back a possible hot journal.
        with closing(open_db(self.stage)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM exploration_run").fetchone(),(0,))
            check(db)
        self.assertEqual(sha(self.source),before)

if __name__ == "__main__":
    unittest.main(verbosity=2)
