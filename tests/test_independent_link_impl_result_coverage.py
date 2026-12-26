"""#60 / PRD-009 (AT-014..016/030): link existence, implementation confirmation, execution result and coverage are separate states.
A real copy of the sync_fifo project, real review writes and real evidence import: current PASS, current FAIL, not run, a PASS that
went stale, a synthetic (DEMO) PASS, functional coverage measurements, and the same numbers with and without candidate links."""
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
    def project(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", self.tmp / "project", ignore=shutil.ignore_patterns(".sael-cache"))
        self.log = b"CP-01: fixture log\n"
        (self.root / "verif" / "result.log").write_bytes(self.log)
        (self.root / ".sael" / "artifacts" / "ART-LOG.json").write_text(json.dumps(dict(
            schemaVersion=1, kind="Artifact", id="ART-LOG", title="Fixture log", revision=1, lifecycle="draft", owner="fixture",
            artifactKind="log", path="verif/result.log", contentHash=hashlib.sha256(self.log).hexdigest(), profiles=["default"])), "utf8")
        self.coverage = b"bins 3/4\n"
        (self.root / "verif" / "coverage.txt").write_bytes(self.coverage)
        (self.root / ".sael" / "artifacts" / "ART-COV.json").write_text(json.dumps(dict(
            schemaVersion=1, kind="Artifact", id="ART-COV", title="Fixture coverage", revision=1, lifecycle="draft", owner="fixture",
            artifactKind="coverage", path="verif/coverage.txt", contentHash=hashlib.sha256(self.coverage).hexdigest(), profiles=["default"])), "utf8")
    def approve(self, targets=CHAIN):
        for target in targets:
            model = model_loader.load(self.root)
            state = reviews.describe(model, model.records[target])
            reviews.write(self.root, model, "/api/v1/reviews", dict(
                profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=target,
                targetDigest=state["targetDigest"], decision="approved", reason="fixture"))

    def run_result(self, status, run_id="RUN-1", provenance="imported", checkpoints=("CP-01",), measured=False, old_version=False):
        model = model_loader.load(self.root)
        statuses = status if isinstance(status, tuple) else (status,) * len(checkpoints)
        manifest = self.tmp / f"{run_id}.json"
        data = dict(
            kind="EvidenceRun", schemaVersion=1, id="EV-" + run_id, revision=1, runId=run_id, title="Fixture", owner="fixture",
            lifecycle="draft", profileId="default", tool=dict(name="fixture-sim", version="1"), seed=1,
            startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z", provenance=provenance, artifacts=["ART-LOG", "ART-COV"],
            results=[dict(patternId="VP-FIFO-003-01", checkpointId=cp, artifactId="ART-LOG", reason="fixture", status=st)
                     for cp, st in zip(checkpoints, statuses)],
            inputs=dict(evidence.input_digests(model), commandDigest="0" * 64))
        if old_version:
            data["inputs"]["testDigest"] = "1" * 64                                        # recorded against an earlier test version
        if measured:
            data["coverageMeasurements"] = [dict(id="COV-" + run_id, requirementId=REQ, artifactId="ART-COV",
                contentHash=hashlib.sha256(self.coverage).hexdigest(), metric="bins", covered=3, total=4)]
        manifest.write_text(json.dumps(data), "utf8")
        evidence.import_manifest(model, manifest, False)

    def add_trace(self, trace_id, target, relation, anchor, role):
        (self.root / ".sael" / "traces" / (trace_id + ".json")).write_text(json.dumps(dict(
            schemaVersion=1, id=trace_id, title=trace_id, revision=1, lifecycle="draft", owner="fixture", kind="Trace",
            **{"from": {"id": REQ}, "to": {"id": target}}, relation=relation, anchors=[dict(anchorId=anchor, role=role, order=0)], role=role,
            rationale="fixture candidate", scope=["default"], origin="manual")), "utf8")

    def state(self):
        model = model_loader.load(self.root)
        report = coverage_report.report(model, "obligation")
        row = next(r for r in report["rows"] if r["obligationId"] == OBLIGATION)
        counts = report["summary"]["counts"]
        self.functional = [(m["runId"], m["covered"], m["total"], m["percent"]) for m in coverage_report.measurements(model)]
        return model, row, {k: counts[k] for k in ("applicable", "plan", "implementation", "evaluated", "passed")}

    def test_existing_links_alone_do_not_confirm_plan_implementation_or_result(self):
        self.project()
        model, row, counts = self.state()
        for link in CHAIN[2:]:
            self.assertIn(link, model.valid_traces)                                        # the links really exist and are usable
        self.assertEqual((counts["plan"], counts["implementation"], counts["evaluated"], counts["passed"]), (0, 0, 0, 0))
        self.assertIsNone(model.execution.get(REQ))                                        # nothing ran
        self.run_result("pass")
        model, row, counts = self.state()
        self.assertEqual(model.runs["EV-RUN-1"], "current")
        self.assertEqual((counts["evaluated"], counts["passed"], model.execution.get(REQ)), (0, 0, "incomplete"))
        self.assertIn("plan_unapproved_or_missing", row["reasons"])

    def test_each_approval_is_needed_for_the_plan_and_the_implementation(self):
        self.project()
        self.approve()
        self.run_result("pass")
        self.assertEqual(self.state()[2], dict(applicable=32, plan=1, implementation=1, evaluated=1, passed=1))
        reviews_dir = self.root / ".sael" / "reviews"
        expected = {CHAIN[0]: (0, 0, "plan_unapproved_or_missing"), CHAIN[1]: (0, 0, "plan_unapproved_or_missing"),
                    CHAIN[2]: (0, 0, "plan_unapproved_or_missing"), CHAIN[3]: (1, 0, "implementation_unapproved_or_missing")}
        for target, (plan, implementation, reason) in expected.items():
            with self.subTest(unapproved=target):
                held = {p: p.read_bytes() for p in reviews_dir.glob("*.json") if json.loads(p.read_bytes())["targetId"] == target}
                self.assertEqual(len(held), 1)
                for path in held:
                    path.unlink()
                _, row, counts = self.state()
                self.assertEqual((counts["plan"], counts["implementation"], counts["evaluated"], counts["passed"]),
                                 (plan, implementation, 0, 0))
                self.assertIn(reason, row["reasons"])
                for path, data in held.items():
                    path.write_bytes(data)

    def test_not_run_pass_fail_and_other_outcomes_are_different_states(self):
        self.project()
        self.approve()
        model, row, counts = self.state()
        self.assertEqual((row["plan"], row["implementation"], row["evaluated"], row["passed"]), (True, True, False, False))
        self.assertNotIn("fail", row["reasons"])                                           # not run is not FAIL
        self.assertIsNone(model.execution.get(REQ))
        cases = dict(PASS=("pass", True, True, "incomplete"), FAIL=("fail", True, False, "fail"),
                     NOT_RUN=("not_run", False, False, "incomplete"), BLOCKED=("blocked", False, False, "incomplete"),
                     INCONCLUSIVE=("inconclusive", False, False, "incomplete"))
        for label, (status, evaluated, passed, execution) in cases.items():
            with self.subTest(status=label):
                self.project()
                self.approve()
                self.run_result(status)
                model, row, counts = self.state()
                self.assertEqual((row["evaluated"], row["passed"]), (evaluated, passed))
                self.assertEqual("fail" in row["reasons"], status == "fail")
                self.assertEqual(model.execution.get(REQ), execution)

    def test_one_project_holding_pass_fail_stale_pass_and_demo_pass_aggregates_them_apart(self):
        self.project()
        chain_b = ("REQ-FIFO-003-B", "TR-VP-003-01-003-B", "TR-RTL-003-B")
        chain_c = ("REQ-FIFO-003-C", "TR-VP-003-01-003-C", "TR-RTL-003-C")
        self.approve(CHAIN + chain_b + chain_c)
        self.run_result("pass", run_id="RUN-OLD", checkpoints=("CP-03",), measured=True, old_version=True)
        self.run_result(("pass", "fail"), run_id="RUN-NEW", checkpoints=("CP-01", "CP-02"), measured=True)
        self.run_result("pass", run_id="RUN-DEMO", provenance="synthetic", checkpoints=("CP-03",), measured=True)
        model, row, counts = self.state()
        self.assertEqual({k: model.runs[k] for k in ("EV-RUN-OLD", "EV-RUN-NEW", "EV-RUN-DEMO")},
                         {"EV-RUN-OLD": "stale", "EV-RUN-NEW": "current", "EV-RUN-DEMO": "demo"})
        self.assertEqual((counts["plan"], counts["implementation"], counts["evaluated"], counts["passed"]), (3, 3, 2, 1))
        self.assertEqual((model.execution.get(REQ), model.execution.get("REQ-FIFO-003-B"), model.execution.get("REQ-FIFO-003-C")),
                         ("incomplete", "fail", "stale"))
        self.assertEqual(self.functional, [("RUN-NEW", 3, 4, 75.0)])                       # only the current real measurement
        self.assertEqual(coverage_report.report(model, "obligation")["summary"]["functionalCoverage"]["measurements"], 1)

    def test_not_run_requirement_inside_a_mixed_project_is_counted_as_unexecuted_not_failed_or_passed(self):
        self.project()
        chain_b = ("REQ-FIFO-003-B", "TR-VP-003-01-003-B", "TR-RTL-003-B")
        chain_c = ("REQ-FIFO-003-C", "TR-VP-003-01-003-C", "TR-RTL-003-C")
        self.approve(CHAIN + chain_b + chain_c)
        self.run_result(("pass", "fail"), run_id="RUN-NEW", checkpoints=("CP-01", "CP-02"))
        self.run_result("pass", run_id="RUN-DEMO", provenance="synthetic", checkpoints=("CP-03",))     # DEMO must not count for C
        model, _, counts = self.state()
        report = coverage_report.report(model, "obligation")
        rows = {r["requirementId"]: r for r in report["rows"] if r["requirementId"] in (REQ, chain_b[0], chain_c[0]) and r["implementation"]}
        self.assertEqual({k: (r["implementation"], r["evaluated"], r["passed"]) for k, r in rows.items()},
                         {REQ: (True, True, True), chain_b[0]: (True, True, False), chain_c[0]: (True, False, False)})
        self.assertIn("fail", rows[chain_b[0]]["reasons"])
        self.assertNotIn("fail", rows[chain_c[0]]["reasons"])                                  # not run is not FAIL
        self.assertIn("evaluation_incomplete", rows[chain_c[0]]["reasons"])
        self.assertEqual((counts["implementation"], counts["evaluated"], counts["passed"]), (3, 2, 1))
        gaps = report["summary"]["gaps"]
        self.assertEqual((gaps["unexecuted"], gaps["failed"]), (1, 1))
        self.assertEqual(model.runs["EV-RUN-DEMO"], "demo")

    def test_unapproved_and_approved_candidate_links_change_no_number(self):
        results = []
        for variant in ("none", "candidates", "approved-sva"):
            self.project()
            if variant != "none":
                self.add_trace("TR-CAND-SVA", "ART-SVA", "verified_by", "ANC-SVA-A-READ-VALID", "check")   # candidate SVA link
                self.add_trace("TR-CAND-IMPL", "ART-RTL", "implemented_by", "ANC-RTL-WR-ACCEPT", "implementation")   # second candidate
            self.approve(CHAIN + (("TR-CAND-SVA",) if variant == "approved-sva" else ()))
            self.run_result("pass")
            model, row, counts = self.state()
            if variant != "none":
                self.assertIn("TR-CAND-SVA", model.valid_traces)
                self.assertIn("TR-CAND-IMPL", model.valid_traces)
            results.append((row["plan"], row["implementation"], row["evaluated"], row["passed"], counts, model.execution.get(REQ)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])
        self.assertEqual((results[0][4]["passed"], results[0][5]), (1, "incomplete"))

    def test_mixed_project_counts_and_functional_coverage_match_with_and_without_candidate_sva(self):
        chain_b = ("REQ-FIFO-003-B", "TR-VP-003-01-003-B", "TR-RTL-003-B")
        chain_c = ("REQ-FIFO-003-C", "TR-VP-003-01-003-C", "TR-RTL-003-C")
        results = []
        for variant in ("none", "candidate-sva"):
            with self.subTest(variant=variant):
                self.project()
                if variant != "none":
                    self.add_trace("TR-CAND-SVA", "ART-SVA", "verified_by", "ANC-SVA-A-READ-VALID", "check")
                self.approve(CHAIN + chain_b + chain_c)
                self.run_result("pass", run_id="RUN-OLD", checkpoints=("CP-03",), measured=True, old_version=True)
                self.run_result(("pass", "fail"), run_id="RUN-NEW", checkpoints=("CP-01", "CP-02"), measured=True)
                self.run_result("pass", run_id="RUN-DEMO", provenance="synthetic", checkpoints=("CP-03",), measured=True)
                self.run_result("not_run", run_id="RUN-NR", checkpoints=("CP-03",))
                model, row, counts = self.state()
                report = coverage_report.report(model, "obligation")
                results.append(dict(
                    counts=counts,
                    execution={r: model.execution.get(r) for r in (REQ, chain_b[0], chain_c[0])},
                    runs={k: model.runs[k] for k in ("EV-RUN-OLD", "EV-RUN-NEW", "EV-RUN-DEMO", "EV-RUN-NR")},
                    functional=self.functional,
                    functionalCoverage=report["summary"]["functionalCoverage"],
                    gaps=report["summary"]["gaps"]))
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]["functional"], [("RUN-NEW", 3, 4, 75.0)])
        self.assertEqual(results[0]["counts"]["passed"], 1)
        self.assertEqual(results[0]["execution"][chain_b[0]], "fail")
        self.assertEqual(results[0]["execution"][REQ], "incomplete")

if __name__ == "__main__":
    unittest.main()
