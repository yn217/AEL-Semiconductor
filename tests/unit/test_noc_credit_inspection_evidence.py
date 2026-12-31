import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
from sael.verification.noc_credit_workbench import inspect_noc, receipt_bytes, evidence_manifest


class NocInspectionEvidenceTests(unittest.TestCase):
    def test_boundary_bundle_requires_current_benches_and_all_successes(self):
        sys.path.insert(0, str(ROOT / 'tests'))
        from run_noc_credit_directed import BOUNDARIES, boundary_hashes, validate_boundaries
        bundle = dict(boundaryHashes=boundary_hashes(), boundaryResults={
            name: dict(returncode=0, output=marker + '\n') for name, marker in BOUNDARIES.items()})
        validate_boundaries(bundle)
        for bad in (dict(bundle, boundaryHashes={}), dict(bundle, boundaryResults={}),
                    dict(bundle, boundaryResults={**bundle['boundaryResults'],
                         next(iter(BOUNDARIES)): dict(returncode=1, output='')})):
            with self.assertRaises(ValueError):
                validate_boundaries(bad)

    def test_directed_summary_requires_complete_successful_execution(self):
        from sael.verification.noc_credit_workbench import SMOKE_COUNTS, smoke_checks
        summary = 'SUMMARY ' + ' '.join(name + '=1' for name in SMOKE_COUNTS.values()) + ' errors=0\nPASS\n'
        self.assertEqual(len(smoke_checks(summary, 0)), 11)
        for output, code in ((summary, 1), (summary.replace('tail_stall=1', 'tail_stall=0'), 0),
                             (summary.replace('errors=0', 'errors=1'), 0), ('PASS\n', 0)):
            with self.assertRaises(ValueError):
                smoke_checks(output, code)

    def test_checked_in_receipt_is_current_and_excludes_noncurrent_runs(self):
        model = model_loader.load(ROOT / "examples/noc_credit")
        evidence.evaluate(model)
        run = model.records["EV-NOC-STRUCTURAL-01"]
        self.assertEqual(model.runs[run["id"]], "current")
        self.assertTrue(all(r["status"] == "inconclusive" for r in run["results"]))
        self.assertNotEqual(model.execution.get("REQ-NOC-002"), "pass")
        current = evidence.input_digests(model)
        stale = dict(run, inputs=dict(run["inputs"], rtlDigest="0" * 64))
        demo = dict(run, provenance="synthetic")
        other = dict(run, profileId="other-profile")
        self.assertEqual(evidence.validate_run(model, stale, current)[0], "stale")
        self.assertEqual(evidence.validate_run(model, demo, current)[0], "demo")
        self.assertEqual(evidence.validate_run(model, other, current)[0], "other_profile")

    def test_receipt_import_and_stale_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(ROOT / "examples/noc_credit", Path(tmp) / "noc")
            model = model_loader.load(project)
            receipt = inspect_noc(model)
            self.assertEqual([r["status"] for r in receipt["rows"]], ["pass", "pass"])
            for row in receipt['rows']:
                self.assertEqual(row['executionStatus'], 'not_run')
                self.assertEqual([p['requirementId'] for p in row['paths']], row['requirements'])
                self.assertTrue(all(p['rtlTraceIds'] and p['svaTraceIds'] and p['patternIds']
                                    for p in row['paths']))
            raw = receipt_bytes(receipt)
            (project / "verif/inspection.log").write_bytes(raw)
            log = dict(schemaVersion=1, kind="Artifact", id="ART-INSPECTION", title="Inspection receipt",
                       revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                       path="verif/inspection.log", contentHash=hashlib.sha256(raw).hexdigest(), profiles=["default"])
            (project / ".sael/artifacts/ART-INSPECTION.json").write_text(json.dumps(log), encoding="utf8")
            model = model_loader.load(project)
            run = evidence_manifest(model, receipt, "ART-INSPECTION", "STRUCT-01",
                                    "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z")
            self.assertTrue(all(r["status"] == "inconclusive" for r in run["results"]))
            manifest = Path(tmp) / "run.json"
            manifest.write_text(json.dumps(run), encoding="utf8")
            evidence.import_manifest(model, manifest, False)
            loaded = model_loader.load(project)
            self.assertEqual(loaded.runs["EV-STRUCT-01"], "current")
            self.assertNotEqual(loaded.execution.get("REQ-NOC-002"), "pass")
            with self.assertRaises(ValueError):
                evidence_manifest(loaded, dict(receipt, inputIdentity="bad"), "ART-INSPECTION", "STRUCT-02",
                                  run["startedAt"], run["endedAt"])


if __name__ == "__main__":
    unittest.main()
