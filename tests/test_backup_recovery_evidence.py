"""Isolated regression cases for reference-only backups and interrupted activation."""
import tests  # checkout bootstrap
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sael.core.backup_recovery_model import check_manifest
from sael.storage import backup_recovery as backup


class BackupEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / "spec.md").write_bytes(b"specification")
        self.destination = self.root / "backups"
        self.destination.mkdir()
        self.target = self.root / "live"
        self.target.mkdir()
        (self.target / "old").write_bytes(b"original")

    def create(self, **kwargs):
        manifest = backup.create_backup(
            self.project, [dict(path="spec.md", kind="source")], self.destination,
            destination_approved=True, project_id="P", profile_id="p1",
            snapshot_refs=[dict(kind="snapshot", ref="S1", dirty=False)], **kwargs)
        return self.destination / manifest["backupId"], manifest

    def restore(self, saved, **kwargs):
        options = dict(approve_overwrite=True, pre_backup=lambda _: "verified",
                       supported_formats=(1,), supported_schemas={"backupManifest": "1"},
                       validate_schema=lambda _: True, inspect=lambda _: dict(ids=True, references=True),
                       reindex=lambda _: True, compare=lambda _: True,
                       expect_snapshot="S1", expect_profile="p1")
        options.update(kwargs)
        return backup.restore(saved, self.target, **options)

    def test_external_reference_is_explicit_and_required_original_blocks_restore(self):
        ref = dict(relativePath="evidence/run.json", kind="evidence", byteLength=7,
                   sha256=hashlib.sha256(b"example").hexdigest(), required=True)
        saved, manifest = self.create(external_refs=[ref])
        self.assertTrue(backup.verify_backup(saved)[0])
        self.assertEqual(check_manifest(manifest)["restorability"], "reference_only")
        self.assertFalse((saved / "files" / ref["relativePath"]).exists())
        report = self.restore(saved)
        self.assertEqual(report["activationState"], "not-activated")
        self.assertEqual(report["missingFiles"][0]["reason"], "reference-only")
        self.assertEqual((self.target / "old").read_bytes(), b"original")

    def test_mixed_snapshots_and_missing_manifest_metadata_are_rejected(self):
        saved, manifest = self.create()
        manifest["snapshotRefs"].append(dict(kind="snapshot", ref="S2", dirty=False))
        (saved / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
        self.assertEqual(self.restore(saved)["preflightStatus"], "invalid")
        del manifest["scopeDigest"]
        (saved / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
        self.assertEqual(self.restore(saved)["activationState"], "not-activated")
        self.assertEqual((self.target / "old").read_bytes(), b"original")

    def test_journal_failure_during_switch_restores_previous_project(self):
        saved, _ = self.create()
        record = backup.RecoveryJournal.record

        def fail_after_retaining(journal, step, status, detail=None):
            if status == "previous-retained":
                journal.write_error = "injected permission failure"
            else:
                record(journal, step, status, detail)

        with patch.object(backup.RecoveryJournal, "record", fail_after_retaining):
            report = self.restore(saved)
        self.assertEqual(report["activationState"], "not-activated")
        self.assertEqual((self.target / "old").read_bytes(), b"original")
        self.assertTrue(report["recoveryJournal"]["writeError"])

    def test_sensitive_or_duplicate_external_reference_is_refused(self):
        base = dict(kind="evidence", byteLength=1, sha256="a" * 64, required=True)
        for path in (".env", "spec.md", "../outside", "dir/file:stream"):
            with self.subTest(path=path), self.assertRaises(backup.BackupError):
                self.create(external_refs=[dict(base, relativePath=path)])

    def test_unpublished_staging_and_corrupt_optional_files_cannot_activate(self):
        saved, manifest = self.create()
        staging = saved.with_name(".staging-" + saved.name)
        shutil.copytree(saved, staging)
        self.assertEqual(self.restore(staging)["activationState"], "not-activated")
        self.assertFalse(backup.verify_backup(staging)[0])
        manifest["files"][0]["required"] = False
        (saved / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
        (saved / "files" / "spec.md").write_bytes(b"corrupted")
        self.assertEqual(self.restore(saved)["activationState"], "not-activated")
        self.assertEqual((self.target / "old").read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
