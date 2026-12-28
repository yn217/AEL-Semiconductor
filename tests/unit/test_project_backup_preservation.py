from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from sael.project.project_backup import BackupError, create_backup, restore, verify_backup


class BackupPreservation(unittest.TestCase):
    def test_existing_staging_and_previous_are_never_removed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            (project / "rtl.sv").write_text("module m; endmodule", encoding="utf8")
            (project / ".env.local").write_text("secret", encoding="utf8")
            stage = root / "backup.staging"
            stage.mkdir()
            (stage / "keep").write_text("keep")
            backup = root / "backup"
            manifest = create_backup(project, backup)
            self.assertEqual([e["relativePath"] for e in manifest["files"]], ["rtl.sv"])
            self.assertTrue((stage / "keep").exists())
            target = root / "restored"
            previous = root / "restored.prev"
            previous.mkdir()
            (previous / "keep").write_text("keep")
            with self.assertRaises(BackupError):
                restore(backup, target, overwrite_approved=True)
            self.assertTrue((previous / "keep").exists())

    def test_overlap_and_manifest_tampering_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            (project / "a.md").write_text("spec")
            with self.assertRaises(BackupError):
                create_backup(project, project / "backup")
            backup = root / "backup"
            create_backup(project, backup)
            with self.assertRaises(BackupError):
                restore(backup, backup / "restored")
            import json
            manifest = backup / "backup-manifest.json"
            data = json.loads(manifest.read_text())
            data["scopeDigest"] = "0" * 64
            manifest.write_text(json.dumps(data))
            with self.assertRaises(BackupError):
                verify_backup(backup)
