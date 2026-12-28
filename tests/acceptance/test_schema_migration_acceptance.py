"""MIG-D01..D07 / SYS-94 acceptance against the generation-pointer store.

The old proposed flat-file API was never adopted. These fixtures use the actual
store format and check the same invariants without modifying production data.
"""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import schema_migration as sm


def transform(r):
    if r.get("kind") == "Requirement":
        r["text"] = r.pop("body")
    return r


def meaning(r):
    return r.get("body", r.get("text"))


STEP = sm.Step(1, 2, transform, semantic=meaning)


class MigrationAcceptance(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "store"
        self.records = {
            "records.json": {"schemaVersion": 1, "records": [
                {"id": "REQ-1", "kind": "Requirement", "body": "reset clears",
                 "snapshotId": "S1", "profileId": "P1"},
                {"id": "TC-1", "kind": "TestCase", "refs": ["REQ-1"],
                 "snapshotId": "S1", "profileId": "P1"}]},
            "history.json": {"schemaVersion": 1, "records": [
                {"id": "A-1", "decision": "approved", "target": "REQ-1",
                 "snapshotId": "S1", "profileId": "P1"}]}}
        sm.init_store(self.root, self.records)

    def plan(self, steps=(STEP,), **kw):
        return sm.plan(self.root, steps, 2, **kw)

    def apply(self, plan, steps=(STEP,), **kw):
        return sm.migrate(self.root, plan["planDigest"], steps, 2, confirmed_by="reviewer", **kw)

    def test_mig_d01_dry_run_has_no_writes(self):
        before = sm.manifest(self.root)
        self.assertEqual(self.plan()["compatibility"], "compatible")
        self.assertEqual(sm.manifest(self.root), before)
        self.assertEqual(sm._journals(self.root), [])

    def test_mig_d02_unknown_version_refused(self):
        path = sm.open_current(self.root) / "records.json"
        data = json.loads(path.read_text("utf8"))
        data["schemaVersion"] = 99
        path.write_text(json.dumps(data), encoding="utf8")
        before = sm.manifest(self.root)
        plan = self.plan()
        self.assertEqual(plan["compatibility"], "incompatible")
        with self.assertRaises(sm.MigrationRefused):
            self.apply(plan)
        self.assertEqual(sm.manifest(self.root), before)

    def test_mig_d03_sys_94_01_interrupted_switch_and_resume(self):
        plan = self.plan()
        def stop(point):
            if point == "renamed":
                raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.apply(plan, fault=stop)
        self.assertEqual(sm.current_generation(self.root), "g0001")
        self.assertEqual(sm.manifest(sm.open_current(self.root)),
                         sm.manifest(self.root / "generations" / "g0001"))
        self.assertEqual(self.apply(plan)["state"], "committed")

    def test_mig_d04_ids_refs_history_preserved(self):
        self.apply(self.plan())
        current = sm.open_current(self.root)
        records = json.loads((current / "records.json").read_text("utf8"))["records"]
        history = json.loads((current / "history.json").read_text("utf8"))["records"]
        self.assertEqual([r["id"] for r in records], ["REQ-1", "TC-1"])
        self.assertEqual(records[1]["refs"], ["REQ-1"])
        self.assertEqual(history, self.records["history.json"]["records"])

    def test_mig_d05_changed_meaning_preserves_approval(self):
        def change(r):
            r = transform(r)
            if r.get("id") == "REQ-1":
                r["text"] = "reset does not clear"
            return r
        step = sm.Step(1, 2, change, semantic=meaning)
        plan = self.plan((step,))
        self.assertEqual(plan["reviewRequired"], [{"approvalId": "A-1", "target": "REQ-1", "reason": "changed"}])
        journal = self.apply(plan, (step,))
        self.assertEqual(journal["reviewRequired"], plan["reviewRequired"])
        history = json.loads((sm.open_current(self.root) / "history.json").read_text("utf8"))
        self.assertEqual(history["records"][0]["decision"], "approved")

    def test_mig_d05_unknown_meaning_requires_review(self):
        unknown = sm.Step(1, 2, transform, semantic=lambda record: None)
        plan = self.plan((unknown,))
        self.assertEqual(plan["reviewRequired"],
                         [dict(approvalId="A-1", target="REQ-1", reason="unknown")])
        self.assertEqual(self.apply(plan, (unknown,))["reviewRequired"], plan["reviewRequired"])

    def test_mig_d06_idempotent_and_modified_plan_rejected(self):
        plan = self.plan()
        first = self.apply(plan)
        before = sm.manifest(self.root)
        self.assertEqual(self.apply(plan)["id"], first["id"])
        self.assertEqual(sm.manifest(self.root), before)
        with self.assertRaises(sm.MigrationRefused):
            self.apply(dict(plan, planDigest="0" * 64))

    def test_mig_d07_derived_rebuild_leaves_canon(self):
        self.apply(self.plan())
        canonical = sm.open_current(self.root)
        before = sm.manifest(canonical)
        index = self.root / "index.db"
        index.write_bytes(b"broken")
        def build(source, stage):
            with sqlite3.connect(stage) as db:
                db.execute("CREATE TABLE item(id TEXT PRIMARY KEY)")
                db.execute("INSERT INTO item VALUES (?)", ("REQ-1",))
        def valid(stage):
            with sqlite3.connect(stage) as db:
                return db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        self.assertEqual(sm.rebuild_derived_index(canonical, index, build, valid)["state"], "committed")
        self.assertEqual(sm.manifest(canonical), before)

    def test_mig_d07_invalid_rebuild_keeps_previous_index(self):
        canonical = sm.open_current(self.root)
        before = sm.manifest(canonical)
        index = self.root / "index.db"
        index.write_bytes(b"previous")
        def build(source, stage):
            stage.write_bytes(b"invalid")
        with self.assertRaises(sm.MigrationRefused):
            sm.rebuild_derived_index(canonical, index, build, lambda stage: False)
        self.assertEqual(index.read_bytes(), b"previous")
        self.assertEqual(sm.manifest(canonical), before)

    def test_sys_94_02_mixed_context_refused(self):
        path = sm.open_current(self.root) / "records.json"
        data = json.loads(path.read_text("utf8"))
        data["records"][1]["profileId"] = "P2"
        path.write_text(json.dumps(data), encoding="utf8")
        plan = self.plan(expected_context={"snapshotId": "S1", "profileId": "P1"})
        self.assertEqual(plan["compatibility"], "incompatible")

    def test_sys_94_03_missing_reference_preserves_source(self):
        path = sm.open_current(self.root) / "records.json"
        data = json.loads(path.read_text("utf8"))
        data["records"][1]["refs"] = ["MISSING"]
        path.write_text(json.dumps(data), encoding="utf8")
        before = sm.manifest(self.root)
        with self.assertRaises(sm.MigrationRefused):
            self.apply(self.plan())
        self.assertEqual(sm.manifest(self.root), before)

    def test_sys_94_04_journal_has_reproducible_step_evidence(self):
        plan = self.plan()
        journal = self.apply(plan)
        self.assertEqual(journal["planDigest"], plan["planDigest"])
        self.assertTrue(journal["completedSteps"])
        for step in journal["completedSteps"]:
            self.assertTrue(step["inputHash"] and step["outputHash"])
        self.assertEqual(journal["postDigest"], sm.digest(sm.manifest(sm.open_current(self.root))))
