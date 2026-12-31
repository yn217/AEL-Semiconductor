from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import schema_migration as sm


def rename(r):
    return dict(r, text=r["body"])


def other(r):
    return dict(r, text="different")


class MigrationHardeningTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "store"
        sm.init_store(self.root, {"a.json": {"schemaVersion": 1, "records": [
            {"id": "R1", "body": "original", "snapshotId": "S", "profileId": "P"}]}})

    def test_initialization_cannot_overwrite_or_escape_store(self):
        before = sm.manifest(self.root)
        with self.assertRaises(sm.MigrationRefused):
            sm.init_store(self.root, {"a.json": {}}, generation="g0002")
        self.assertEqual(sm.manifest(self.root), before)
        other = self.root.parent / "other"
        for name in ("../escape.json", "/escape.json", "a\\b.json", "a//b.json", "CON.json"):
            with self.assertRaises(sm.MigrationRefused):
                sm.init_store(other, {name: {}})
        with self.assertRaises(sm.MigrationRefused):
            sm.init_store(other, {"a.json": {}}, generation="../bad")
        self.assertFalse(other.exists())

    def test_untracked_generation_files_cannot_be_silently_dropped(self):
        generation = sm.open_current(self.root)
        (generation / "unexpected.txt").write_text("keep", encoding="utf8")
        with self.assertRaises(sm.MigrationRefused):
            sm.manifest(generation, strict=True)
        with self.assertRaises(sm.MigrationRefused):
            sm.plan(self.root, [sm.Step(1, 2, rename)], 2)

    def test_plan_binds_transform_validation_and_context(self):
        step = sm.Step(1, 2, rename, validate=lambda r: bool(r.get("text")))
        ctx = dict(snapshotId="S", profileId="P")
        plan = sm.plan(self.root, [step], 2, expected_context=ctx)
        self.assertEqual(plan["compatibility"], "compatible")
        with self.assertRaises(sm.MigrationRefused):
            sm.migrate(self.root, plan["planDigest"], [sm.Step(1, 2, other)], 2,
                       confirmed_by="reviewer", expected_context=ctx)
        self.assertEqual(sm.plan(self.root, [step], 2, expected_context=dict(ctx, profileId="Q"))
                         ["compatibility"], "incompatible")
        bad = sm.Step(1, 2, rename, validate=lambda r: False)
        self.assertEqual(sm.plan(self.root, [bad], 2)["compatibility"], "incompatible")
        self.assertEqual(sm.plan(self.root, [], 999)["compatibility"], "incompatible")

    def test_corrupt_recovery_is_not_published(self):
        old = sm.open_current(self.root)
        sm._save_journal(self.root, dict(id="mig-test", state="publishing", newGeneration="g0002",
                                         preDigest=sm.digest(sm.manifest(old))))
        (old / "a.json").write_text("changed", encoding="utf8")
        with self.assertRaises(sm.RecoveryRequired):
            sm.recover_store(self.root)
        with self.assertRaises(sm.RecoveryRequired):
            sm.open_current(self.root)

    def test_derived_rebuild_preserves_canonical_and_failed_index(self):
        canonical = sm.open_current(self.root)
        before = sm.manifest(canonical)
        index = self.root / "index.db"
        index.write_bytes(b"old")
        build = lambda source, stage: stage.write_bytes(b"new")
        with self.assertRaises(sm.MigrationRefused):
            sm.rebuild_derived_index(canonical, index, build, lambda stage: False)
        self.assertEqual(index.read_bytes(), b"old")
        result = sm.rebuild_derived_index(canonical, index, build, lambda stage: stage.read_bytes() == b"new")
        self.assertEqual(result["state"], "committed")
        self.assertEqual(sm.manifest(canonical), before)
        (canonical / "a.json").write_text("{broken", encoding="utf8")
        with self.assertRaises(sm.MigrationRefused):
            sm.rebuild_derived_index(canonical, index, build, lambda stage: True)
        self.assertEqual(index.read_bytes(), b"new")
