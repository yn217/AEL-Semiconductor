"""Check MSHR source links and version binding without asserting simulation."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stdout
import io

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
from sael.verification.mshr_workbench import inspect_mshr, evidence_manifest, receipt_bytes


class MshrInspection(unittest.TestCase):
    def test_source_links_and_receipt_binding(self):
        source = Path(os.environ.get("SAEL_MSHR_TEST_PROJECT", ROOT / "examples/l2_mshr"))
        with TemporaryDirectory() as folder:
            project = shutil.copytree(source, Path(folder) / "mshr",
                                      ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
            model = model_loader.load(project)
            receipt = inspect_mshr(model)
            chains = receipt['caseTraceability']
            self.assertEqual(chains['FX-06']['executionStatus'], 'not_run')
            self.assertEqual({p['requirementId'] for p in chains['FX-06']['paths']},
                             {'REQ-MSHR-003', 'REQ-MSHR-006'})
            self.assertTrue(all(p['rtlArtifacts'] and p['patternIds'] for p in chains['FX-06']['paths']))
            self.assertEqual(len(receipt["rows"]), 7)
            self.assertEqual({p for row in receipt["rows"] for p in row["patternIds"]},
                             {f"VP-MSHR-{i:02}" for i in range(1, 11)})
            raw = receipt_bytes(receipt)
            (project / "verif/inspection.log").write_bytes(raw)
            artifact = dict(schemaVersion=1, kind="Artifact", id="ART-INSPECTION", title="Inspection",
                            revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                            path="verif/inspection.log", contentHash=hashlib.sha256(raw).hexdigest(),
                            profiles=["default"])
            (project / ".sael/artifacts/ART-INSPECTION.json").write_text(json.dumps(artifact), encoding="utf8")
            model = model_loader.load(project)
            run = evidence_manifest(model, receipt, "ART-INSPECTION", "MSHR-INSPECTION",
                                    "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z")
            self.assertEqual({r["status"] for r in run["results"]}, {"inconclusive"})
            with self.assertRaises(ValueError):
                evidence_manifest(model, dict(receipt, inputIdentity="wrong"), "ART-INSPECTION",
                                  "MSHR-INSPECTION", run["startedAt"], run["endedAt"])
            from sael.cli.main import main
            output = Path(folder) / "manifest.json"
            with redirect_stdout(io.StringIO()):
                code = main(["--project", str(project), "evidence", "mshr-manifest", "--artifact", "ART-INSPECTION",
                             "--run", "MSHR-INSPECTION", "--started-at", run["startedAt"],
                             "--ended-at", run["endedAt"], "--output", str(output)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.read_text(encoding="utf8")), run)


if __name__ == "__main__":
    unittest.main()
