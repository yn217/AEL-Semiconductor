"""Restore checks are explicit and freshness uses the staged generation."""
import tests  # checkout bootstrap
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import backup_recovery as backup


class RestoreContract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        project = self.root / "project"
        project.mkdir()
        (project / "spec.json").write_text('{"id":"R1"}', encoding="utf8")
        manifest = backup.create_backup(
            project, [dict(path="spec.json", kind="source")], self.root / "backups",
            destination_approved=True, project_id="P", profile_id="p1",
            schema_versions={"record": "1"}, snapshot_refs=[dict(kind="snapshot", ref="S1", dirty=False)])
        self.saved = self.root / "backups" / manifest["backupId"]
        self.target = self.root / "target"
        self.target.mkdir()
        (self.target / "old").write_text("original", encoding="utf8")

    def restore(self, **overrides):
        opts = dict(approve_overwrite=True, pre_backup=lambda _: "verified-backup",
                    supported_formats=(1,), supported_schemas={"record": "1"},
                    validate_schema=lambda _: True, inspect=lambda _: dict(ids=True, references=True),
                    reindex=lambda _: True, compare=lambda _: True,
                    expect_snapshot="S1", expect_profile="p1")
        opts.update(overrides)
        return backup.restore(self.saved, self.target, **opts)

    def test_schema_and_reference_checks_block_activation(self):
        for options, key, state in (
                (dict(validate_schema=None), "schema", "unknown"),
                (dict(validate_schema=lambda _: False), "schema", "fail"),
                (dict(inspect=lambda _: dict(ids=True, references=False)), "references", "fail"),
                (dict(inspect=lambda _: dict(ids=True)), "references", "unknown")):
            with self.subTest(key=key, state=state):
                report = self.restore(**options)
                self.assertEqual(report["validationResult"][key], state)
                self.assertEqual(report["activationState"], "not-activated")
                self.assertEqual((self.target / "old").read_text("utf8"), "original")

    def test_checks_once_and_reject_wrong_profile(self):
        calls = []
        def inspect(root):
            calls.append(root)
            return dict(ids=True, references=True)
        self.assertEqual(self.restore(expect_profile="p2")["activationState"], "not-activated")
        result = self.restore(inspect=inspect)
        self.assertEqual(result["activationState"], "activated")
        self.assertEqual(len(calls), 1)
        self.assertTrue(Path(result["retainedPrevious"]).is_dir())

    def test_migrated_input_makes_previous_run_stale(self):
        path = self.saved / "manifest.json"
        manifest = json.loads(path.read_text("utf8"))
        manifest["schemaVersions"]["record"] = "0"
        path.write_text(json.dumps(manifest), encoding="utf8")
        old = hashlib.sha256(b'{"id":"R1"}').hexdigest()
        def migrate(staging, issues):
            (staging / "spec.json").write_text('{"id":"R2"}', encoding="utf8")
            return True
        result = self.restore(migrate=migrate, runs=[dict(runId="run", inputDigests={"spec.json": old})])
        self.assertEqual(result["activationState"], "activated")
        self.assertEqual(result["runFreshness"], [dict(runId="run", freshness="stale", autoPass=False)])


if __name__ == "__main__":
    unittest.main()
