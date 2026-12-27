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
