"""Migration must never publish a partial typed interaction index."""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import index_migration as im  # noqa: E402


class CombinationIndexReferences(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "source.db"
        self.stage = Path(directory.name) / "stage.db"
        vector = json.loads((ROOT / "tests/contracts/combination-identity-vectors.json")
                            .read_text(encoding="utf8"))["cases"][1]
        self.records = [vector["record"], *vector["operations"], *vector["resources"],
                        dict(id="CLK-FIFO", kind="DomainDefinition", profileId="default")]

    def build(self, old_m2=False):
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript(im.V1.read_text(encoding="utf8"))
            if old_m2:
                db.executescript(im.OLD_M2.read_text(encoding="utf8"))
            db.execute("INSERT INTO snapshot VALUES('S','P','r1',0,'default',?,'parser',1,'now','ready')",
                       ("a" * 64,))
            for record in self.records:
                db.execute("INSERT INTO record VALUES('S',?,?,?,1,?,'fixture',?)",
                           (record["id"], record["kind"], record["id"], "a" * 64, json.dumps(record)))
            if old_m2:
                from combination_index import populate
                populate(db, "S")
            db.commit()

    def test_valid_case_is_fully_indexed(self):
        self.build()
        im.migrate_index(self.source, self.stage)
        with closing(sqlite3.connect(self.stage)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM comb_occurrence").fetchone(), (2,))
            self.assertEqual(db.execute("SELECT count(*) FROM comb_pair").fetchone(), (1,))

    def test_missing_operation_remains_partial_on_v1_migration(self):
        self.records = [r for r in self.records if r["id"] != "OP-RD"]
        self.build()
        before = self.source.read_bytes()
        im.migrate_index(self.source, self.stage)
        self.assertEqual(self.source.read_bytes(), before)
        with closing(sqlite3.connect(self.stage)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM comb_occurrence").fetchone(), (1,))
            self.assertEqual(db.execute("SELECT count(*) FROM comb_pair").fetchone(), (0,))

    def test_old_index_link_loss_rejects_without_touching_source(self):
        self.build(old_m2=True)
        case = self.records[0]
        case["occurrences"][1]["operationId"] = "MISSING"
        with closing(sqlite3.connect(self.source)) as db, db:
            for table in ("record", "comb_record"):
                db.execute(f"UPDATE {table} SET json=? WHERE entity_id=?", (json.dumps(case), case["id"]))
        before = self.source.read_bytes()
        with self.assertRaisesRegex(im.MigrationRejected, "projection_mismatch"):
            im.migrate_index(self.source, self.stage)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse(self.stage.exists())
        self.assertFalse(Path(str(self.stage) + ".migration.json").exists())

    def test_old_materialized_cases_and_gap_review_are_preserved(self):
        self.records.extend(dict(id=key, kind=kind) for key, kind in (
            ("DT", "DecisionTable"), ("G", "GapRecord"), ("GA", "GapAction")))
        self.build(old_m2=True)
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("INSERT INTO comb_case VALUES('S','DT','C','0','digest','{}')")
            db.execute("INSERT INTO comb_case_cell VALUES('S','DT','C','OUT','unknown','{}')")
            db.execute("UPDATE comb_gap SET review_state='confirmed',disposition='needs_input',head_action_id='GA'")
        im.migrate_index(self.source, self.stage)
        with closing(sqlite3.connect(self.stage)) as db:
            self.assertEqual(db.execute("SELECT case_id FROM comb_case").fetchall(), [("C",)])
            self.assertEqual(db.execute("SELECT output_id FROM comb_case_cell").fetchall(), [("OUT",)])
            self.assertEqual(db.execute("SELECT review_state,disposition,head_action_id FROM comb_gap").fetchall(),
                             [("confirmed", "needs_input", "GA")])
