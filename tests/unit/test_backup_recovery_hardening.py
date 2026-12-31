import json
from pathlib import Path
import tempfile
import unittest
import subprocess
from unittest.mock import patch

import backup_recovery as backup
from backup_recovery_model import check_manifest
from model_loader import check_soc_evaluation_fixture
from soc_evaluation_fixture import propose_topology


class BackupHardening(unittest.TestCase):
    def test_ignored_source_is_not_treated_as_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".gitignore").write_text("generated/\n", encoding="utf8")
            (root / "generated").mkdir()
            (root / "generated" / "dirty.sv").write_text("module m; endmodule", encoding="utf8")
            plan = backup.plan_backup(root, [dict(path="generated/dirty.sv", kind="source")], root.parent)
            self.assertFalse(plan["ok"])
            self.assertEqual(plan["dirtySources"], ["generated/dirty.sv"])

    def test_git_dirty_scope_requires_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.sv").write_text("changed")
            with patch("backup_recovery._git_dirty", return_value={"a.sv"}):
                plan = backup.plan_backup(root, [dict(path="a.sv", kind="source")], root.parent)
                self.assertFalse(plan["ok"])
                included = backup.plan_backup(root, [dict(path="a.sv", kind="source")], root.parent,
                                              include_dirty=True)
                self.assertEqual(included["dirtySources"], ["a.sv"])

    def test_manifest_is_candidate_and_scope_tamper_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            (project / "a.sv").write_text("module a; endmodule")
            manifest = backup.create_backup(project, [dict(path="a.sv", kind="source")],
                                            root / "backups", destination_approved=True,
                                            project_id="P", profile_id="profile")
            self.assertEqual(check_manifest(manifest)["findings"], [])
            folder = root / "backups" / manifest["backupId"]
            self.assertTrue(backup.verify_backup(folder)[0])
            data = json.loads((folder / "manifest.json").read_text())
            data["files"][0]["kind"] = "config"
            (folder / "manifest.json").write_text(json.dumps(data))
            self.assertFalse(backup.verify_backup(folder)[0])
            report = backup.restore(folder, root / "restored", supported_formats=(1,),
                                    supported_schemas={"backupManifest": "1"})
            self.assertEqual(report["activationState"], "not-activated")

    def test_unsafe_manifest_never_reads_outside_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / ("BKP-" + "a" * 32)
            folder.mkdir()
            manifest = dict(backupId=folder.name, formatVersion=1, projectId="P",
                            files=[dict(relativePath="../outside", kind="source",
                                        byteLength=1, sha256="0" * 64, required=True)])
            (folder / "manifest.json").write_text(json.dumps(manifest))
            (root / "outside").write_text("x")
            self.assertFalse(backup.verify_backup(folder)[0])
            self.assertEqual(backup.restore(folder, root / "out", supported_formats=(1,))["activationState"],
                             "not-activated")

    def test_soc_proposal_never_claims_acceptance_or_execution(self):
        self.assertEqual(propose_topology("MVP")["status"], "not_required")
        plan = propose_topology(accepted_fixtures=["sync_fifo"])
        self.assertEqual(check_soc_evaluation_fixture(plan["candidate"]), [])
        self.assertIn("async_fifo", plan["pendingAcceptance"])
        self.assertEqual(plan["candidate"]["bridges"][0]["status"], "unresolved")
        self.assertEqual(plan["candidate"]["executionStatus"], "not_implemented")
