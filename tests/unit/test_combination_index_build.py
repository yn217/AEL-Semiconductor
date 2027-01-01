import json
from contextlib import closing
from pathlib import Path
import sqlite3
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import index_migration as migration
from model_loader import digest
import snapshot_index as index

ROOT = Path(__file__).resolve().parents[2]


class CombinationIndexBuildTest(unittest.TestCase):
    def test_migration_preserves_and_checks_old_projection_rows(self):
        with closing(sqlite3.connect(':memory:')) as old, closing(sqlite3.connect(':memory:')) as new:
            for db, ddl in ((old, migration.OLD_M2), (new, migration.TYPED)):
                db.executescript(migration.V1.read_text('utf8'))
                db.executescript(ddl.read_text('utf8'))
                db.execute('PRAGMA foreign_keys=OFF')
            old.execute("INSERT INTO comb_case VALUES('S','T','C','0','digest','{}')")
            old.execute("INSERT INTO comb_case_cell VALUES('S','T','C','O','defined','{}')")
            migration._preserve_m2_projections(old, new, lambda: False)
            self.assertEqual(new.execute('SELECT case_id FROM comb_case').fetchone(), ('C',))
            old.execute('DELETE FROM comb_case_cell')
            old.execute('DELETE FROM comb_case')
            old.execute("INSERT INTO comb_operation VALUES('S','MISSING')")
            with self.assertRaisesRegex(migration.MigrationRejected, 'projection_mismatch'):
                migration._preserve_m2_projections(old, new, lambda: False)

    def test_invalid_phase_is_not_indexed_as_an_operation_pair(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        records = [c["record"] for c in cases if c["valid"] and c["record"]["kind"] in
                   ("OperationDefinition", "InteractionCase")]
        case = next(r for r in records if r["kind"] == "InteractionCase")
        case["occurrences"][0]["phaseId"] = "MISSING-PHASE"
        rows = [dict(entity_id=r["id"], kind=r["kind"], title=r["title"], revision=r["revision"],
                     content_digest=digest(r), source_path="fixture.json", json=json.dumps(r)) for r in records]
        snap = dict(snapshot_id="S", project_id="P", revision="r", dirty=0, profile_id="default",
                    profile_digest="d", parser_version="1", schema_version=1, created_at="now")
        with TemporaryDirectory() as folder:
            live = Path(folder) / "live.db"
            index.build_index(live, snap, {"record": rows})
            with closing(sqlite3.connect(live)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM comb_occurrence WHERE case_id=? AND occurrence_id=?",
                                            (case["id"], case["occurrences"][0]["id"])).fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM comb_pair WHERE case_id=?",
                                            (case["id"],)).fetchone()[0], 0)

    def test_same_snapshot_rejects_changed_typed_projection(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        record = next(c["record"] for c in cases if c["valid"] and c["record"]["kind"] == "OperationDefinition")
        row = dict(entity_id=record["id"], kind=record["kind"], title=record["title"], revision=record["revision"],
                   content_digest=digest(record), source_path="fixture.json", json=json.dumps(record))
        snap = dict(snapshot_id="S", project_id="P", revision="r", dirty=0, profile_id="default",
                    profile_digest="d", parser_version="1", schema_version=1, created_at="now")
        with TemporaryDirectory() as folder:
            live, clean = Path(folder) / "live.db", Path(folder) / "clean.db"
            index.build_index(live, snap, {"record": iter([row])})
            index.build_index(clean, snap, {"record": [row]})
            with closing(sqlite3.connect(live)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM record").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM comb_operation").fetchone()[0], 1)
            self.assertTrue(index.same_logical_content(live, clean))
            with closing(sqlite3.connect(live)) as db, db:
                db.execute("DELETE FROM comb_operation")
            self.assertFalse(index.same_logical_content(live, clean))
            with self.assertRaisesRegex(index.IndexBuildError, "different content"):
                index.build_index(live, snap, {"record": [row]})
            with closing(sqlite3.connect(live)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM comb_operation").fetchone()[0], 0)

    def test_cli_builds_new_index_without_overwriting(self):
        with TemporaryDirectory() as folder:
            project = Path(folder) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            command = [sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(project),
                       "--format", "json", "index", "--combination-db", ".sael/m2-index.db"]
            first = subprocess.run(command, capture_output=True, text=True, encoding="utf8")
            self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
            target = project / ".sael/m2-index.db"
            self.assertEqual(migration.classify(target), "m2_typed")
            with closing(sqlite3.connect(target)) as db:
                for table in ("artifact", "anchor", "trace", "search_fts"):
                    self.assertGreater(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0, table)
            before = target.read_bytes()
            second = subprocess.run(command, capture_output=True, text=True, encoding="utf8")
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(target.read_bytes(), before)

    def test_build_and_migrate_rebuild_typed_links(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        records = [c["record"] for c in cases if c["valid"] and c["record"]["kind"] in
                   ("DecisionTable", "OperationDefinition", "InteractionCase", "GapRecord")]
        rows = [dict(entity_id=r["id"], kind=r["kind"], title=r["title"], revision=r["revision"],
                     content_digest=digest(r), source_path="fixture.json", json=json.dumps(r)) for r in records]
        snap = dict(snapshot_id="S", project_id="P", revision="r", dirty=0, profile_id="default",
                    profile_digest="d", parser_version="1", schema_version=1, created_at="now")
        with TemporaryDirectory() as folder:
            live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
            index.build_index(live, snap, {"record": rows})
            self.assertEqual(migration.classify(live), "m2_typed")
            with closing(sqlite3.connect(live)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM comb_operation").fetchone()[0], 2)
                self.assertGreater(db.execute("SELECT count(*) FROM comb_pair").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT review_state FROM comb_gap").fetchone()[0], "candidate")

    def test_rebuild_from_reordered_input_gives_same_combination_tables(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        records = [c["record"] for c in cases if c["valid"] and c["record"]["kind"] in
                   ("DecisionTable", "OperationDefinition", "InteractionCase", "GapRecord")]
        rows = [dict(entity_id=r["id"], kind=r["kind"], title=r["title"], revision=r["revision"],
                     content_digest=digest(r), source_path="fixture.json", json=json.dumps(r)) for r in records]
        snap = dict(snapshot_id="S", project_id="P", revision="r", dirty=0, profile_id="default",
                    profile_digest="d", parser_version="1", schema_version=1, created_at="now")
        with TemporaryDirectory() as folder:
            first, second = Path(folder) / "first.db", Path(folder) / "second.db"
            index.build_index(first, snap, {"record": rows})
            index.build_index(second, snap, {"record": list(reversed(rows))})
            dumps = []
            for path in (first, second):
                with closing(sqlite3.connect(path)) as db:
                    names = [r[0] for r in db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'comb\\_%' ESCAPE '\\' ORDER BY name")]
                    dumps.append({n: sorted(map(repr, db.execute(f"SELECT * FROM {n}").fetchall())) for n in names})
            self.assertIn("comb_pair", dumps[0])
            self.assertEqual(dumps[0], dumps[1])

    def test_unresolved_operation_reference_is_kept_out_of_index(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        records = [c["record"] for c in cases if c["valid"] and c["record"]["kind"] in
                   ("DecisionTable", "OperationDefinition", "InteractionCase", "GapRecord")]
        case = next(r for r in records if r["kind"] == "InteractionCase")
        case["occurrences"][0]["operationId"] = "UNRESOLVED-OP"
        rows = [dict(entity_id=r["id"], kind=r["kind"], title=r["title"], revision=r["revision"],
                     content_digest=digest(r), source_path="fixture.json", json=json.dumps(r)) for r in records]
        snap = dict(snapshot_id="S", project_id="P", revision="r", dirty=0, profile_id="default",
                    profile_digest="d", parser_version="1", schema_version=1, created_at="now")
        with TemporaryDirectory() as folder:
            live = Path(folder) / "live.db"
            index.build_index(live, snap, {"record": rows})
            with closing(sqlite3.connect(live)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM comb_interaction WHERE case_id=?",
                                            (case["id"],)).fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM comb_record WHERE entity_id=?",
                                            (case["id"],)).fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM comb_occurrence WHERE operation_id='UNRESOLVED-OP'")
                                 .fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM comb_pair WHERE operation_a='UNRESOLVED-OP' "
                                            "OR operation_b='UNRESOLVED-OP'").fetchone()[0], 0)

    def test_switch_refuses_changed_source(self):
        with TemporaryDirectory() as folder:
            live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
            with closing(sqlite3.connect(live)) as db, db:
                db.executescript(migration.V1.read_text("utf8"))
                db.execute("INSERT INTO snapshot VALUES('S','P','r',0,'default',?,'p',1,'now','ready')", ("a"*64,))
            migration.migrate_index(live, stage)
            with closing(sqlite3.connect(live)) as db, db:
                db.execute("UPDATE snapshot SET revision='new'")
            with self.assertRaisesRegex(migration.MigrationRejected, "migration_basis_changed"):
                migration.activate(live, stage)
            self.assertTrue(stage.exists())
