"""Exercise the version-pinned AXI inspection on an isolated project copy."""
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
import evidence
from sael.verification.axi_arbiter_workbench import inspect_arbiter, evidence_manifest, receipt_bytes


class ArbiterInspection(unittest.TestCase):
    def test_source_links_and_receipt_binding(self):
        source = Path(os.environ.get("SAEL_AXI_TEST_PROJECT", ROOT / "examples/axi_write_arbiter"))
        with TemporaryDirectory() as folder:
            project = shutil.copytree(source, Path(folder) / "axi",
                                      ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
            model = model_loader.load(project)
            receipt = inspect_arbiter(model)
            self.assertEqual(len(receipt["rows"]), 7)
            self.assertEqual({p for row in receipt["rows"] for p in row["patternIds"]},
                             {f"VP-AWA-{i:02}" for i in range(1, 11)})
            raw = receipt_bytes(receipt)
            (project / "verif/inspection.log").write_bytes(raw)
            artifact = dict(schemaVersion=1, kind="Artifact", id="ART-INSPECTION", title="Inspection",
                            revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                            path="verif/inspection.log", contentHash=hashlib.sha256(raw).hexdigest(),
                            profiles=["default"])
            (project / ".sael/artifacts/ART-INSPECTION.json").write_text(json.dumps(artifact), encoding="utf8")
            model = model_loader.load(project)
            run = evidence_manifest(model, receipt, "ART-INSPECTION", "AWA-INSPECTION",
                                    "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z")
            self.assertEqual({r["status"] for r in run["results"]}, {"inconclusive"})
            with self.assertRaises(ValueError):
                evidence_manifest(model, dict(receipt, inputIdentity="wrong"), "ART-INSPECTION",
                                  "AWA-INSPECTION", run["startedAt"], run["endedAt"])
            from sael.cli.main import main
            output = Path(folder) / "manifest.json"
            with redirect_stdout(io.StringIO()):
                code = main(["--project", str(project), "evidence", "axi-manifest", "--artifact", "ART-INSPECTION",
                             "--run", "AWA-INSPECTION", "--started-at", run["startedAt"],
                             "--ended-at", run["endedAt"], "--output", str(output)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.read_text(encoding="utf8")), run)
            result = evidence.import_manifest(model, output, False)
            self.assertEqual(result["state"], "current")
            loaded = model_loader.load(project)
            evidence.evaluate(loaded)
            self.assertEqual(loaded.runs[run["id"]], "current")
            self.assertNotEqual(loaded.execution.get("REQ-AWA-002"), "pass")
            current = evidence.input_digests(loaded)
            self.assertEqual(evidence.validate_run(loaded, dict(run, provenance="synthetic"), current)[0], "demo")
            self.assertEqual(evidence.validate_run(loaded, dict(run, profileId="other-profile"), current)[0], "other_profile")
            stale = dict(run, inputs=dict(run["inputs"], rtlDigest="0" * 64))
            self.assertEqual(evidence.validate_run(loaded, stale, current)[0], "stale")


if __name__ == "__main__":
    unittest.main()
