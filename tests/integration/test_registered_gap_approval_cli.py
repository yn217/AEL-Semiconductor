import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from gap_policy_fixture import install_gap_policy
from sael.source import model_loader


class RegisteredGapApprovalCliTest(unittest.TestCase):
    def test_registered_action_requires_current_snapshot(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))
        records = {c["id"]: copy.deepcopy(c["record"]) for c in cases["cases"] if c["valid"]}
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            install_gap_policy(project)
            base = model_loader.load(project, verify=True).snapshot_id
            table, clock, gap, action = (records[k] for k in
                                         ("FORM-OK-1", "CAT-OK-1", "FORM-OK-6", "FORM-OK-7"))
            # The fixture uses a synthetic component; bind it to the copied project.
            def bind(value):
                if isinstance(value, dict):
                    return {k: bind(v) for k, v in value.items()}
                if isinstance(value, list):
                    return [bind(v) for v in value]
                return {"COMP-FIFO": "CMP-FIFO", "ANC-REQ-007": "ANC-SPEC-007",
                        "ANC-REQ-003": "ANC-SPEC-003"}.get(value, value)

            table, clock, gap, action = map(bind, (table, clock, gap, action))
            gap["sourceAnchorRefs"] = ["ANC-SPEC-007"]
            gap["baseSnapshotId"] = base
            action["gapDigest"] = model_loader.digest(gap)
            action["relatedRefs"] = ["ANC-SPEC-007"]
            for record in (table, clock, gap, action):
                record["baseSnapshotId"] = base
                (project / ".sael" / (record["id"] + ".json")).write_text(
                    json.dumps(record), encoding="utf8")
            model = model_loader.load(project, verify=True)
            self.assertFalse(model.fatal)
            self.assertIn(action["id"], model.records)
            from sael.combination.gap_record import gap_record_issues
            self.assertEqual(gap_record_issues(model, gap, registered=True), [])
            command = [sys.executable, str(ROOT / "sael.py"), "--project", str(project),
                       "--format", "json", "gap-approve-record", action["id"], "--actor", "reviewer",
                       "--expected-digest", model_loader.digest(gap), "--apply", "--expected-snapshot"]
            stale = subprocess.run(command + [base], capture_output=True, text=True, encoding="utf8")
            self.assertNotEqual(stale.returncode, 0)
            journal = project / ".sael-workbench/canonical-gap-actions.sqlite"
            self.assertFalse(journal.exists())
            current = subprocess.run(command + [model.snapshot_id], capture_output=True, text=True, encoding="utf8")
            self.assertEqual(current.returncode, 0, current.stdout + current.stderr)
            self.assertTrue(json.loads(current.stdout)["applied"])
            self.assertTrue(journal.exists())


if __name__ == "__main__":
    unittest.main()
