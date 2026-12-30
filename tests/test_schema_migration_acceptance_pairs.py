"""docs/94 SYS-94 and MIG-D normal/fault pairs on isolated generation stores."""
import tests  # checkout bootstrap
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.core import schema_migration as migration

CONTEXT = dict(snapshotId="SNAP-1", profileId="P1")
FILES = {
    "records.json": dict(schemaVersion=1, records=[
        dict(id="REQ-1", kind="Requirement", body="reset clears", **CONTEXT),
        dict(id="TC-1", kind="TestCase", refs=["REQ-1"], **CONTEXT)]),
    "history.json": dict(schemaVersion=1, records=[
        dict(id="APP-1", kind="Review", decision="approved", target="REQ-1", **CONTEXT)]),
}


def convert(record):
    if record["kind"] == "Requirement":
        record["text"] = record.pop("body")
    return record


def meaning(record):
    return record.get("body", record.get("text"))


STEP = migration.Step(1, 2, convert, semantic=meaning)


def hashes(directory):
    return {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if p.is_file()}


class MigrationAcceptancePairs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def store(self, name="store", files=None):
        root = self.temp / name
        migration.init_store(root, deepcopy(FILES if files is None else files))
        return root

    def plan(self, root, step=STEP, context=None):
        return migration.plan(root, [step], 2, expected_context=context)

    def apply(self, root, plan, step=STEP, context=None, **kwargs):
        return migration.migrate(root, plan["planDigest"], [step], 2, confirmed_by="human-review",
                                 expected_context=context, **kwargs)

    def records(self, root, name):
        return json.loads((migration.open_current(root) / name).read_text("utf8"))["records"]

    def test_mig_d01_dry_run_preserves_all_bytes(self):
        root = self.store()
        before = hashes(root)
        self.assertEqual(self.plan(root)["compatibility"], "compatible")
        self.assertEqual(hashes(root), before)
        # A changed input after planning invalidates the confirmed digest.
        plan = self.plan(root)
        path = migration.open_current(root) / "records.json"
        path.write_bytes(path.read_bytes() + b"\n")
        changed = hashes(root)
        with self.assertRaises(migration.MigrationRefused):
            self.apply(root, plan)
        self.assertEqual(hashes(root), changed)

    def test_mig_d02_sys94_01_unknown_version_is_not_downgraded(self):
        good = self.store("good")
        self.assertEqual(self.apply(good, self.plan(good))["state"], "committed")
        files = deepcopy(FILES)
        files["records.json"]["schemaVersion"] = 99
        root = self.store("future", files)
        before = hashes(root)
        plan = self.plan(root)
        self.assertEqual(plan["compatibility"], "incompatible")
        with self.assertRaises(migration.MigrationRefused):
            self.apply(root, plan)
        self.assertEqual(hashes(root), before)

    def test_mig_d03_sys94_03_interruption_keeps_one_generation(self):
        root = self.store()
        plan = self.plan(root)
        old = migration.open_current(root)
        before = hashes(old)
        def interrupt(point):
            if point == "renamed":
                raise KeyboardInterrupt("fixture stop")
        with self.assertRaises(KeyboardInterrupt):
            self.apply(root, plan, fault=interrupt)
        self.assertEqual(migration.open_current(root), old)
        self.assertEqual(hashes(old), before)
        self.assertEqual(self.apply(root, plan)["state"], "committed")
        self.assertNotEqual(migration.open_current(root), old)

    def test_mig_d04_ids_references_and_history_survive_or_refuse_loss(self):
        root = self.store()
        self.apply(root, self.plan(root))
        records = self.records(root, "records.json")
        self.assertEqual([r["id"] for r in records], ["REQ-1", "TC-1"])
        self.assertEqual(records[0]["text"], "reset clears")
        self.assertEqual(records[1]["refs"], ["REQ-1"])
        self.assertEqual(self.records(root, "history.json"), FILES["history.json"]["records"])
        def lose_id(record):
            if record["id"] == "REQ-1":
                record["id"] = "OTHER"
            return record
        bad = migration.Step(1, 2, lose_id, semantic=meaning)
        root = self.store("bad-id")
        before = hashes(migration.open_current(root))
        with self.assertRaises(migration.MigrationRefused):
            self.apply(root, self.plan(root, bad), bad)
        self.assertEqual(hashes(migration.open_current(root)), before)

    def test_mig_d05_changed_meaning_requires_new_review(self):
        root = self.store("same")
        self.assertEqual(self.apply(root, self.plan(root))["reviewRequired"], [])
        def changed(record):
            record = convert(record)
            if record["id"] == "REQ-1":
                record["text"] = "reset does not clear"
            return record
        step = migration.Step(1, 2, changed, semantic=meaning)
        root = self.store("changed")
        expected = [dict(approvalId="APP-1", target="REQ-1", reason="changed")]
        plan = self.plan(root, step)
        self.assertEqual(plan["reviewRequired"], expected)
        self.assertEqual(self.apply(root, plan, step)["reviewRequired"], expected)
        self.assertEqual(self.records(root, "history.json")[0]["decision"], "approved")
        self.assertEqual(self.records(root, "migration-review-required.json")[0]["target"], "REQ-1")

    def test_mig_d06_same_plan_replays_but_changed_plan_is_refused(self):
        root = self.store()
        plan = self.plan(root)
        first = self.apply(root, plan)
        before = hashes(root)
        self.assertEqual(self.apply(root, plan)["id"], first["id"])
        self.assertEqual(hashes(root), before)
        with self.assertRaises(migration.MigrationRefused):
            self.apply(root, dict(plan, planDigest="0" * 64))
        self.assertEqual(hashes(root), before)

    def test_mig_d07_rebuild_validates_before_replacing_index(self):
        root = self.store()
        canonical = migration.open_current(root)
        before = hashes(canonical)
        index = root / "index.db"
        index.write_bytes(b"corrupt")
        def build(source, stage):
            ids = [r["id"] for r in json.loads((source / "records.json").read_text("utf8"))["records"]]
            with closing(sqlite3.connect(stage)) as db, db:
                db.execute("CREATE TABLE item (id TEXT PRIMARY KEY)")
                db.executemany("INSERT INTO item VALUES (?)", [(key,) for key in ids])
        def valid(stage):
            try:
                with closing(sqlite3.connect(stage)) as db:
                    return db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            except sqlite3.DatabaseError:
                return False
        self.assertEqual(migration.rebuild_derived_index(canonical, index, build, valid)["state"], "committed")
        with closing(sqlite3.connect(index)) as db:
            self.assertEqual(db.execute("SELECT id FROM item ORDER BY id").fetchall(), [("REQ-1",), ("TC-1",)])
        good = index.read_bytes()
        with self.assertRaises(migration.MigrationRefused):
            migration.rebuild_derived_index(canonical, index, lambda src, dst: dst.write_bytes(b"bad"), valid)
        self.assertEqual(index.read_bytes(), good)
        self.assertEqual(hashes(canonical), before)

    def test_sys94_02_snapshot_and_profile_must_both_match(self):
        root = self.store("matching")
        self.assertEqual(self.apply(root, self.plan(root, context=CONTEXT), context=CONTEXT)["state"], "committed")
        for key, value in (("snapshotId", "SNAP-2"), ("profileId", "P2")):
            files = deepcopy(FILES)
            files["records.json"]["records"][1][key] = value
            root = self.store(key, files)
            before = hashes(root)
            plan = self.plan(root, context=CONTEXT)
            self.assertEqual(plan["compatibility"], "incompatible")
            with self.assertRaises(migration.MigrationRefused):
                self.apply(root, plan, context=CONTEXT)
            self.assertEqual(hashes(root), before)

    def test_sys94_04_execution_evidence_is_distinct_from_a_plan(self):
        root = self.store()
        plan = self.plan(root)
        # An unexecuted plan contains no committed journal or output evidence.
        self.assertFalse((root / ".migration" / "journals").exists())
        journal = self.apply(root, plan)
        self.assertEqual(journal["state"], "committed")
        self.assertEqual(self.records(root, "records.json")[0]["text"], "reset clears")
        self.assertTrue(all(s["inputHash"] and s["outputHash"] for s in journal["completedSteps"]))
        evidence = self.temp / "execution.json"
        evidence.write_text(json.dumps(dict(command="python -m unittest discover -s tests -p "
                                                 "test_schema_migration_acceptance_pairs.py",
                                            expected="reset clears", observed=self.records(root, "records.json")[0]["text"],
                                            journal=journal)), encoding="utf8")
        saved = json.loads(evidence.read_text("utf8"))
        self.assertEqual(saved["expected"], saved["observed"])
        self.assertEqual(saved["journal"]["planDigest"], plan["planDigest"])
        self.assertNotEqual(saved["journal"]["state"], "planned")
        self.assertNotEqual(saved["expected"], "reset does not clear")


if __name__ == "__main__":
    unittest.main()
