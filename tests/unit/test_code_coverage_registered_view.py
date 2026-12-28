"""Exercise local candidate registration against current execution evidence."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from code_coverage_view import read_registered_view


class RegisteredCoverageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.directory = self.root / ".sael-workbench/code-coverage"
        self.directory.mkdir(parents=True)
        digest = "sha256:" + "a" * 64
        self.doc = dict(version="candidate-0.1", snapshotId="S", profileId="P",
                        report=dict(runId="run1", toolId="tool", toolVersion="1",
                                    compileDigest=digest, instrumentationDigest=digest, sourceDigest=digest,
                                    metricDefinitions=[dict(metricKind="branch", toolDefinition={"native": "A"})],
                                    regionRefs=["B1"]),
                        regions=[dict(id="B1", metricKind="branch", instanceRef="top",
                                      artifactRef="RTL", sourceSpans=[dict(startLine=1, endLine=2)],
                                      toolRegionKey="native1", branchOutcome="false")],
                        measurements=[dict(regionRef="B1", status="measured", hitCount=0)])
        evidence = dict(id="E", runId="run1", profileId="P", provenance="real", endedAt="2026-01-01",
                        tool=dict(name="tool", version="1"), results=[dict(status="pass")])
        self.model = SimpleNamespace(root=self.root, snapshot_id="S", profile="P",
                                     by_kind={"EvidenceRun": [evidence]}, runs={"E": "current"})
        self.evidence = evidence

    def save(self, name="report.json"):
        (self.directory / name).write_text(json.dumps(self.doc), encoding="utf8")

    def read(self, run_id=None):
        return read_registered_view(self.model, {"RTL": 10}, run_id)

    def test_current_real_evidence_and_native_definition_are_preserved(self):
        self.save()
        view = self.read()
        self.assertEqual((view["status"], view["runs"]), ("ok", ["run1"]))
        self.assertEqual(view["report"]["regions"][0]["sourceSpans"][0]["artifactRef"], "RTL")
        self.assertEqual(view["report"]["metricDefinitions"][0]["toolDefinition"], {"native": "A"})
        self.assertEqual(view["report"]["measurements"][0]["hitCount"], 0)

    def test_stale_demo_unexecuted_and_wrong_profile_are_not_evidence(self):
        self.save()
        for field, value in (("provenance", "synthetic"), ("results", [{"status": "not_run"}]),
                             ("profileId", "Q"), ("tool", dict(name="tool", version="2"))):
            old = self.evidence[field]
            self.evidence[field] = value
            self.assertIsNone(self.read()["report"])
            self.evidence[field] = old
        self.model.runs["E"] = "stale"
        self.assertIsNone(self.read()["report"])

    def test_duplicate_and_mismatched_reports_are_not_selected(self):
        self.save()
        self.save("duplicate.json")
        self.assertEqual(self.read()["runs"], [])
        (self.directory / "duplicate.json").unlink()
        self.doc["snapshotId"] = "other"
        self.save()
        self.assertEqual(self.read()["diagnostics"][0]["reason"], "snapshot_or_profile_mismatch")
        self.assertEqual(self.read("run1")["status"], "unknown")

    def test_multiple_runs_require_explicit_selection(self):
        self.save()
        self.doc['report']['runId'] = 'run2'
        self.save('second.json')
        self.model.by_kind['EvidenceRun'].append(dict(self.evidence, id='E2', runId='run2'))
        self.model.runs['E2'] = 'current'
        self.assertEqual(self.read()['reason'], 'select_run')
        self.assertEqual(self.read('run2')['report']['runId'], 'run2')
        self.assertEqual(self.read('missing')['reason'], 'run_not_available')

    def test_exclusion_requires_effective_waiver_and_current_artifact(self):
        digest = 'a' * 64
        self.model.records = {'RTL': {'contentHash': digest}}
        self.doc['exclusions'] = [dict(id='EX', snapshotId='S', profileId='P', origin='human',
            approval='approved', artifactDigest='sha256:' + digest,
            anchor=dict(artifactRef='RTL', startLine=1, endLine=2))]
        self.save()
        waiver = dict(id='W', targetId='EX', extensions=dict(risk=dict(category='not_applicable')))
        with patch('sael.verification.verification_waiver_view.read_view') as view:
            view.return_value = dict(waivers=[waiver], evaluations={'W': 'effective'})
            self.assertEqual(self.read()['approvedExclusions'], ['EX'])
            view.return_value['evaluations']['W'] = 'stale'
            self.assertEqual(self.read()['approvedExclusions'], [])
            view.return_value['evaluations']['W'] = 'effective'
            self.model.records['RTL']['contentHash'] = 'b' * 64
            self.assertEqual(self.read()['approvedExclusions'], [])


if __name__ == "__main__":
    unittest.main()
