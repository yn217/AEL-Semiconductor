import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace

from sael.analysis import failure_analysis as failure
from sael.server.api_read import View
from sael.verification import regression_management as management
from sael.verification.regression_project import project_view, public_command


class RegressionProjectTest(unittest.TestCase):
    def test_redact_embedded_headers_and_url_credentials(self):
        argv = ['sim', '--header=Authorization: Bearer private', 'https://user:private@host/x',
                '+password=private', '--token', 'private']
        result = public_command(dict(argv=argv, env={'TOKEN': 'private'}))
        self.assertNotIn('private', json.dumps(result))
        self.assertEqual(result['argv'][1], '--header=Authorization: ***')

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / "analysis" / "regression-management.json"
        self.path.parent.mkdir()
        target = dict(testRef="T", profileId="P", seed=7, compileDigest="C", runOptionsDigest="O")
        key = management.target_key(target)
        plan = dict(id="B", revision=1, snapshotId="S", profileRefs=["P"], testRefs=["T"],
                    seedPolicy={}, runnerPolicy={}, requiredTargets=[target])
        attempts = [dict(attemptId="A1", targetKey=key, runId="R1", start="2026-01-01T00:00:00Z",
                         executionStatus="completed", exitCode=1, diagnostics=[]),
                    dict(attemptId="A2", targetKey=key, runId="R2", retryOf="A1",
                         start="2026-01-01T00:01:00Z", executionStatus="completed", exitCode=0, diagnostics=[])]
        manifests = [dict(target, runId=r, snapshotId="S", revision=1, compileOk=True,
                          command=dict(argv=["sim", "--token", "private", "--seed=7"], env={"SECRET": "private"},
                                       version="v1")) for r in ("R1", "R2")]
        runs = [dict(runId=r, snapshotId="S", profileId="P", provenance="tool",
                     results=[dict(patternId="p", checkpointId="c", status=status)])
                for r, status in (("R1", "fail"), ("R2", "pass"))]
        self.data = dict(kind="regression-management-candidate", snapshotId="S", manifests=manifests,
                         evidenceRuns=runs, batches=[dict(plan=plan, attempts=attempts,
                         requiredCheckpointIds={key: ["p/c"]})])

    def view(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        return project_view(self.root, "S", "P")

    def test_history_and_redaction(self):
        view = self.view()
        self.assertEqual(view["status"], "ok")
        a, b = view["batches"][0]["attempts"]
        self.assertEqual([a["checkpoints"][0]["status"], b["checkpoints"][0]["status"]], ["fail", "pass"])
        self.assertEqual(b["retryOf"], "A1")
        self.assertEqual(a["command"]["argv"], ["sim", "--token", "***", "--seed=7"])
        self.assertNotIn("private", json.dumps(view))

    def test_conflicts_and_foreign_evidence_are_rejected(self):
        self.data["manifests"].append(dict(self.data["manifests"][0], compileOk=False))
        self.assertEqual(self.view()["status"], "rejected")
        self.data["manifests"].pop()
        self.data["evidenceRuns"][0]["profileId"] = "Q"
        self.assertEqual(self.view()["status"], "rejected")

    def test_demo_not_projected_as_checkpoint_evidence(self):
        self.data["evidenceRuns"][0]["provenance"] = "demo"
        a = self.view()["batches"][0]["attempts"][0]
        self.assertEqual(a["checkpoints"], [])
        self.assertIsNone(a["compileOk"])

    def test_missing_target_binding_cannot_supply_current_evidence(self):
        del self.data['manifests'][0]['seed']
        attempt = self.view()['batches'][0]['attempts'][0]
        self.assertEqual(attempt['evidenceBinding'], 'incomplete')
        self.assertEqual(attempt['incompleteBindingFields'], ['seed'])
        self.assertEqual(attempt['checkpoints'], [])
        self.assertIsNone(attempt['compileOk'])

    def test_snapshot_read_envelope(self):
        self.view()
        view = View.__new__(View)
        view.model = SimpleNamespace(root=self.root, profile="P", diagnostics=[])
        view.snapshot = "S"
        status, response = view.get("/api/v1/regression-management", dict(snapshot="S", profile="P"))
        self.assertEqual(status, 200)
        self.assertEqual(response["data"]["batches"][0]["id"], "B")
        status, response = view.get("/api/v1/regression-management",
                                    dict(snapshot="S", profile="P", targetProfile="Q"))
        self.assertEqual((status, response["data"]["status"], response["data"]["batches"]), (200, "rejected", []))


class FailureCoverageTest(unittest.TestCase):
    def test_foreign_checkpoint_and_gap_block_claims(self):
        session = dict(runId="R", snapshotId="S", profileId="P")
        run = dict(session, freshness="current", provenance="tool")
        row = dict(status="fail", checkpointRef="C", instanceRef="top", eventTime=10,
                   expected=1, actual=0, waveRefs=["W"], logAnchorRefs=[])
        self.assertEqual(failure.analyze(session, run, dict(row, runId="other"), [], {})["state"], "blocked")
        wave = dict(session, coveredRanges=[[0, 5], [8, 20]], values={"W": {1: 0}})
        result = failure.analyze(session, run, row, [], {}, wave=wave)
        self.assertIn("W", result["verification"]["missingEvidence"])
        wave["values"]["W"]["9"] = 0
        result = failure.analyze(session, run, row, [], {}, wave=wave)
        self.assertEqual(result["verification"]["checks"][0]["result"], "match")


if __name__ == "__main__":
    unittest.main()
