"""#60 / PRD-009 (AT-014..016/030): link existence, implementation confirmation, execution result and coverage are separate states.
A real copy of the sync_fifo project, real review writes and real evidence import: current PASS, current FAIL, not run, a PASS that
went stale, a synthetic (DEMO) PASS, and the same numbers with and without the unapproved candidate SVA links."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import coverage_report
import evidence
import model_loader
import reviews

REQ = "REQ-FIFO-003-A"
OBLIGATION = "OB-003-01-01"
CHAIN = (REQ, "VP-FIFO-003-01", "TR-VP-003-01-003-A", "TR-RTL-003-A")


class IndependentStates(unittest.TestCase):
    def project(self, drop_sva_candidates=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", self.tmp / "project", ignore=shutil.ignore_patterns(".sael-cache"))
        self.log = b"CP-01: fixture log\n"
        (self.root / "verif" / "result.log").write_bytes(self.log)
        (self.root / ".sael" / "artifacts" / "ART-LOG.json").write_text(json.dumps(dict(
            schemaVersion=1, kind="Artifact", id="ART-LOG", title="Fixture log", revision=1, lifecycle="draft", owner="fixture",
            artifactKind="log", path="verif/result.log", contentHash=hashlib.sha256(self.log).hexdigest(), profiles=["default"])), "utf8")
        if drop_sva_candidates:
            removed = 0
            for path in (self.root / ".sael").rglob("*.json"):
                record = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(record, dict) and record.get("kind") == "Trace" and record.get("to", {}).get("id") == "ART-SVA":
                    path.unlink()
                    removed += 1
            self.assertGreater(removed, 0, "fixture no longer has candidate SVA links")

    def approve(self, targets=CHAIN):
        for target in targets:
            model = model_loader.load(self.root)
            state = reviews.describe(model, model.records[target])
            reviews.write(self.root, model, "/api/v1/reviews", dict(
                profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=target,
                targetDigest=state["targetDigest"], decision="approved", reason="fixture"))

    def run_result(self, status, run_id="RUN-1", provenance="imported"):
        model = model_loader.load(self.root)
        manifest = self.tmp / f"{run_id}.json"
        manifest.write_text(json.dumps(dict(
            kind="EvidenceRun", schemaVersion=1, id="EV-" + run_id, revision=1, runId=run_id, title="Fixture", owner="fixture",
            lifecycle="draft", profileId="default", tool=dict(name="fixture-sim", version="1"), seed=1,
            startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z", provenance=provenance, artifacts=["ART-LOG"],
            results=[dict(patternId="VP-FIFO-003-01", checkpointId="CP-01", artifactId="ART-LOG", reason="fixture", status=status)],
            inputs=dict(evidence.input_digests(model), commandDigest="0" * 64))), "utf8")
        evidence.import_manifest(model, manifest, False)

    def state(self):
        model = model_loader.load(self.root)
        report = coverage_report.report(model, "obligation")
        row = next(r for r in report["rows"] if r["obligationId"] == OBLIGATION)
        counts = report["summary"]["counts"]
        return model, row, {k: counts[k] for k in ("applicable", "plan", "implementation", "evaluated", "passed")}

    def test_existing_links_alone_do_not_confirm_plan_implementation_or_result(self):
        self.project()
        model, row, counts = self.state()
        self.assertTrue(any(model.records[t]["relation"] == "verified_by" for t in CHAIN[1:] if t in model.records and model.records[t]["kind"] == "Trace"))
        self.assertEqual((counts["plan"], counts["implementation"], counts["evaluated"], counts["passed"]), (0, 0, 0, 0))
        self.run_result("pass")                                                           # a run exists, but nothing is approved yet
        model, row, counts = self.state()
        self.assertEqual(model.runs["EV-RUN-1"], "current")
        self.assertEqual((counts["evaluated"], counts["passed"]), (0, 0))
        self.assertIn("plan_unapproved_or_missing", row["reasons"])

    def test_not_run_pass_and_fail_are_three_different_states(self):
        self.project()
        self.approve()
        _, row, counts = self.state()
        self.assertEqual((row["plan"], row["implementation"], row["evaluated"], row["passed"]), (True, True, False, False))
        self.assertIn("evaluation_incomplete", row["reasons"])
        self.assertNotIn("fail", row["reasons"])                                           # not run is not FAIL
        self.assertEqual((counts["plan"], counts["implementation"], counts["evaluated"], counts["passed"]), (1, 1, 0, 0))
        self.run_result("pass")
        _, row, counts = self.state()
        self.assertEqual((row["evaluated"], row["passed"], counts["evaluated"], counts["passed"]), (True, True, 1, 1))
        self.assertNotIn("fail", row["reasons"])
        self.project()
        self.approve()
        self.run_result("fail")
        _, row, counts = self.state()
        self.assertEqual((row["evaluated"], row["passed"], counts["evaluated"], counts["passed"]), (True, False, 1, 0))
        self.assertIn("fail", row["reasons"])

    def test_an_unapproved_implementation_link_keeps_the_plan_but_not_the_implementation_or_the_result(self):
        self.project()
        self.approve(CHAIN[:-1])                                                           # everything except the implemented_by link
        self.run_result("pass")
        model, row, counts = self.state()
        self.assertEqual(model.runs["EV-RUN-1"], "current")
        self.assertEqual((counts["plan"], counts["implementation"], counts["evaluated"], counts["passed"]), (1, 0, 0, 0))
        self.assertIn("implementation_unapproved_or_missing", row["reasons"])

    def test_stale_and_synthetic_pass_do_not_count(self):
        self.project()
        self.approve()
        self.run_result("pass")
        self.assertEqual(self.state()[2]["passed"], 1)
        sva = self.root / "verif" / "fifo_sva.sv"                                          # verification code moves on; approvals stay
        sva.write_text(sva.read_text(encoding="utf-8") + "\n// revised\n", encoding="utf-8")
        model, row, counts = self.state()
        self.assertEqual(model.runs["EV-RUN-1"], "stale")
        self.assertEqual((counts["plan"], counts["implementation"], counts["evaluated"], counts["passed"]), (1, 1, 0, 0))
        self.project()
        self.approve()
        self.run_result("pass", provenance="synthetic")
        model, row, counts = self.state()
        self.assertEqual(model.runs["EV-RUN-1"], "demo")
        self.assertEqual((counts["plan"], counts["implementation"], counts["evaluated"], counts["passed"]), (1, 1, 0, 0))

    def test_candidate_sva_links_change_no_number(self):
        results = {}
        for label, drop in (("with", False), ("without", True)):
            self.project(drop_sva_candidates=drop)
            self.approve()
            self.run_result("pass")
            model, row, counts = self.state()
            results[label] = (row["plan"], row["implementation"], row["evaluated"], row["passed"], counts,
                              model.execution.get(REQ))
        self.assertEqual(results["with"], results["without"])
        self.assertEqual(results["with"][4]["passed"], 1)


if __name__ == "__main__":
    unittest.main()
