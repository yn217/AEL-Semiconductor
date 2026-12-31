from pathlib import Path
import sys
import unittest
import tempfile
import hashlib
import json
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gui_acceptance_gate as gate

D = "a" * 64


def ob(i, severity="critical", rev="r1", expected="FIFO Full=1 write is rejected"):
    return {**{f: "x" for f in gate.OBLIGATION_FIELDS}, "obligationId": i, "severity": severity,
            "specRevision": rev, "expected": expected + i, "assertionOracle": {"reject": False}}


def run(ids, result="PASS", rev="r1", **extra):
    base = {**{f: "x" for f in gate.MANIFEST_FIELDS}, "obligationIds": ids, "result": result,
            "specRevision": rev, "seed": 0, "logDigest": D,
            "startedAt": "2026-01-01T00:00:00Z", "finishedAt": "2026-01-01T00:01:00Z"}
    return {**base, **extra}


class GateTest(unittest.TestCase):
    def test_invalid_obligation_blocks_even_with_pass(self):
        baseline = dict(commitSha="a"*40, specRevision="r1", fixtureDigest="b"*64)
        specs = {g: dict(dependsOn=[], obligationIds=["O1"]) for g in gate.GUI_GATES}
        invalid = ob("O1")
        del invalid["sourceAnchor"]
        report = gate.evaluate_gui_gates([invalid], [run(["O1"], **baseline)], [], specs, baseline)
        self.assertIn("INVALID_OBLIGATION", report["gates"]["G0"]["reasons"])
        self.assertEqual(report["status"], "BLOCKED")

    def test_gui_gate_dependencies_and_human_evidence(self):
        baseline = dict(commitSha="a"*40, specRevision="r1", fixtureDigest="b"*64,
                        implementationAuthorIds=["author"])
        specs = {g: dict(dependsOn=[] if i == 0 else ["G%d" % (i-1)], obligationIds=["O1"])
                 for i, g in enumerate(gate.GUI_GATES)}
        manifests = [run(["O1"], **baseline)]
        report = gate.evaluate_gui_gates([ob("O1")], manifests, [], specs, baseline)
        self.assertIn("HUMAN_EVALUATION_REQUIRED", report["gates"]["G7"]["reasons"])
        self.assertIn("DEPENDENCY_BLOCKED", report["gates"]["G8"]["reasons"])
        human = dict(provenance="human_approval", reviewerType="human", result="approved",
                     reviewerId="reviewer", **{k: baseline[k] for k in ("commitSha", "specRevision", "fixtureDigest")})
        reviews = [dict(human, gateId=g) for g in ("G7", "G8")]
        self.assertIn('EXPECTED_SET_PROVISIONAL', gate.evaluate_gui_gates(
            [ob('O1')], manifests, [], specs, baseline, reviews)['gates']['G0']['reasons'])
        self.assertIn('DENOMINATOR_REVIEW_REQUIRED', gate.evaluate_gui_gates(
            [ob('O1')], manifests, [], specs, baseline, reviews, provisional=False)['gates']['G0']['reasons'])
        baseline['denominatorReview'] = dict(human, scopeComplete=True,
            obligationSetDigest=gate.obligation_set_digest([ob('O1')]))
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory) / "run.log"
            evidence.write_bytes(b"fixture evidence")
            manifests[0]["logDigest"] = hashlib.sha256(evidence.read_bytes()).hexdigest()
            manifests[0]["evidenceFiles"] = {"logDigest": "run.log"}
            report = {k: manifests[0][k] for k in
                      ("runId", "commitSha", "specRevision", "fixtureDigest", "testVersion", "browser")}
            report["results"] = [dict(obligationId="O1", result="PASS", testId="test-fifo",
                                      testMethod="x", assertions=[dict(id="reject", result="PASS",
                                                                      expected=False, actual=False)])]
            report_path = Path(directory) / "results.json"
            report_path.write_text(json.dumps(report), encoding="utf8")
            manifests[0]["executionReportDigest"] = hashlib.sha256(report_path.read_bytes()).hexdigest()
            manifests[0]["evidenceFiles"]["executionReportDigest"] = "results.json"
            review_file = Path(directory) / 'review.txt'
            review_file.write_text('Independent review fixture', encoding='utf8')
            for review in reviews:
                gid = review['gateId']
                review['gateReviewDigest'] = gate.gate_review_digest(gid, specs[gid], [ob('O1')], manifests, baseline)
                review['reviewEvidence'] = dict(path='review.txt', digest=hashlib.sha256(review_file.read_bytes()).hexdigest())
            self.assertEqual(gate.evaluate_gui_gates([ob("O1")], manifests, [], specs, baseline, reviews,
                provisional=False, evidence_root=directory,
                test_inventory={"before": {"T1": dict(skip=False, expectedFailure=False, sourceDigest="a"*64)},
                                "after": {"T1": dict(skip=False, expectedFailure=False, sourceDigest="a"*64)}})["status"], "PASS")
            review_file.write_text('Changed review', encoding='utf8')
            self.assertIn('INDEPENDENT_REVIEW_REQUIRED', gate.evaluate_gui_gates(
                [ob('O1')], manifests, [], specs, baseline, reviews, provisional=False,
                evidence_root=directory)['gates']['G8']['reasons'])
            review_file.write_text('Independent review fixture', encoding='utf8')
            report["results"][0]["assertions"][0]["actual"] = True
            report_path.write_text(json.dumps(report), encoding="utf8")
            manifests[0]["executionReportDigest"] = hashlib.sha256(report_path.read_bytes()).hexdigest()
            self.assertIn("EXECUTION_ASSERTIONS_UNVERIFIED", gate.evaluate_gui_gates(
                [ob("O1")], manifests, [], specs, baseline, reviews, provisional=False,
                evidence_root=directory)["gates"]["G0"]["reasons"])
            report["results"][0]["assertions"][0]["actual"] = False
            report["results"][0]["assertions"][0].update(expected=True, actual=True)
            report_path.write_text(json.dumps(report), encoding="utf8")
            manifests[0]["executionReportDigest"] = hashlib.sha256(report_path.read_bytes()).hexdigest()
            self.assertIn("EXECUTION_ASSERTIONS_UNVERIFIED", gate.evaluate_gui_gates(
                [ob("O1")], manifests, [], specs, baseline, reviews, provisional=False,
                evidence_root=directory)["gates"]["G0"]["reasons"])
            report["results"][0]["assertions"][0].update(expected=False, actual=False)
            report_path.write_text(json.dumps(report), encoding="utf8")
            manifests[0]["executionReportDigest"] = hashlib.sha256(report_path.read_bytes()).hexdigest()
            evidence.write_bytes(b"changed evidence")
            blocked = gate.evaluate_gui_gates([ob("O1")], manifests, [], specs, baseline, reviews,
                provisional=False, evidence_root=directory)
            self.assertIn("EVIDENCE_FILES_UNVERIFIED", blocked["gates"]["G1"]["reasons"])
            manifests[0]["evidenceFiles"]["logDigest"] = "../outside.log"
            self.assertTrue(gate.verify_evidence_files(manifests[0], directory))
        self.assertIn('DENOMINATOR_REVIEW_REQUIRED', gate.evaluate_gui_gates(
            [ob('O1', expected='changed')], manifests, [], specs, baseline, reviews,
            provisional=False)['gates']['G0']['reasons'])
        reviews[1]["reviewerId"] = "author"
        self.assertEqual(gate.evaluate_gui_gates([ob("O1")], manifests, [], specs, baseline, reviews)["status"], "BLOCKED")
        specs["G0"]["dependsOn"] = ["G8"]
        with self.assertRaisesRegex(ValueError, "CYCLE"):
            gate.evaluate_gui_gates([ob("O1")], manifests, [], specs, baseline, reviews)

    def test_gate_policy_cannot_omit_an_expected_obligation(self):
        baseline = dict(commitSha="a"*40, specRevision="r1", fixtureDigest="b"*64)
        specs = {g: dict(dependsOn=[], obligationIds=["O1"]) for g in gate.GUI_GATES}
        result = gate.evaluate_gui_gates([ob("O1"), ob("O2")], [], [], specs, baseline)
        self.assertEqual(result["unassignedObligations"], ["O2"])
        self.assertIn("GATE_POLICY_COVERAGE_INCOMPLETE", result["gates"]["G0"]["reasons"])

    def test_coverage_indexes_run_members_once(self):
        obs = [ob("O%d" % i) for i in range(100)]
        runs = [run([o["obligationId"] for o in obs]),
                run(["O2"], rev="old", finishedAt="2026-01-01T00:02:00Z")]
        with patch.object(gate, "validate_manifest", wraps=gate.validate_manifest) as validate:
            cov = gate.coverage(obs, runs)
        self.assertEqual(validate.call_count, 2)
        self.assertEqual(cov["results"]["O2"], "STALE")
        self.assertEqual(cov["passRate"], 0.99)

    def test_obligation_validation(self):
        self.assertEqual(gate.validate_obligation(ob("O1")), [])
        bad = ob("O1"); bad["expected"] = "T01-T24"; del bad["fixtureId"]
        self.assertEqual(len(gate.validate_obligation(bad)), 2)
        self.assertIn("invalid severity", gate.validate_obligation({**ob("O1"), "severity": "x"}))

    def test_duplicates_are_linked_not_merged(self):
        a, b = ob("O1"), ob("O2")
        b["expected"] = a["expected"]
        self.assertEqual(gate.find_duplicate_obligations([a, b, ob("O3")]), [["O1", "O2"]])

    def test_manifest_rules(self):
        self.assertEqual(gate.validate_manifest(run(["O1"])), [])
        self.assertIn("PASS without evidence digest", gate.validate_manifest(run(["O1"], logDigest=None)))
        self.assertIn("failure reason required", gate.validate_manifest(run(["O1"], "FAIL")))
        self.assertIn("invalid result", gate.validate_manifest(run(["O1"], "OK")))
        retry = run(["O1"], attempts=[{"result": "FAIL", "failureReason": "assertion"}, {"result": "PASS"}])
        self.assertTrue(gate.validate_manifest(retry))
        self.assertEqual(gate.validate_manifest({**retry, "flaky": True}), [])
        flaky = {**retry, "flaky": True}
        self.assertEqual(gate.coverage([ob("O1")], [flaky])["results"]["O1"], "FLAKY")
        self.assertFalse(gate.coverage([ob("O1")], [flaky])["closable"])
        self.assertIn("flaky PASS requires failure history", gate.validate_manifest(run(["O1"], flaky=True)))
        self.assertIn("invalid attempt history", gate.validate_manifest(run(["O1"], attempts=["PASS"])))
        self.assertIn("final attempt does not match result", gate.validate_manifest(
            run(["O1"], attempts=[{"result": "FAIL", "failureReason": "timeout"}])))

    def test_coverage_separates_sets_and_stale(self):
        obs = [ob("O1"), ob("O2"), ob("O3"), ob("O4")]
        runs = [run(["O1"]), run(["O2"], rev="old"), run(["O3"], "WAIVED")]
        approval = dict(obligationId="O4", reviewerId="me", reviewerType="human",
                        provenance="human_approval", result="approved", notApplicable=True,
                        specRevision="r1", evidenceDigest=D, reason="Outside scope")
        self.assertFalse(gate.coverage([ob("O4")], [], [dict(approval, specRevision="old")])["closable"])
        self.assertFalse(gate.coverage([ob("O4")], [], [dict(approval, reviewerType="ai")])["closable"])
        cov = gate.coverage(obs, runs, [approval])
        self.assertEqual(cov["results"]["O2"], "STALE")
        self.assertEqual(cov["passRate"], 0.25)
        self.assertEqual(cov["executionRate"], 0.5)
        self.assertEqual(cov["remaining"], ["O2", "O3"])
        self.assertFalse(cov["closable"])
        self.assertEqual(gate.gate_blockers(obs, cov), ["O2", "O3"])

    def test_zero_denominator_and_provisional(self):
        cov = gate.coverage([], [])
        self.assertIsNone(cov["passRate"])
        self.assertFalse(cov["closable"])
        obs = [ob("O1")]
        self.assertTrue(gate.coverage(obs, [run(["O1"])])["closable"])
        self.assertFalse(gate.coverage(obs, [run(["O1"])], provisional=True)["closable"])

    def test_invalid_pass_manifest_cannot_close_gate(self):
        obs = [ob("O1")]
        cov = gate.coverage(obs, [run(["O1"], logDigest=None)])
        self.assertEqual(cov["results"]["O1"], "UNKNOWN")
        self.assertFalse(cov["closable"])
        self.assertEqual(gate.gate_blockers(obs, cov), ["O1"])

    def test_unrun_not_pass_and_minor_not_blocking(self):
        obs = [ob("O1"), ob("O2", "minor")]
        cov = gate.coverage(obs, [])
        self.assertEqual(gate.gate_blockers(obs, cov), ["O1"])

    def test_relaxation_detection(self):
        before = {"a": {}, "b": {}}
        after = {"a": {"skip": True}}
        self.assertEqual(gate.detect_test_relaxation(before, after), ["removed b", "skip added to a"])
        self.assertEqual(gate.detect_test_relaxation(
            {"a": {"expectedDigest": "old"}}, {"a": {"expectedDigest": "new"}}),
            ["expectedDigest changed for a"])


if __name__ == "__main__":
    unittest.main()

    def test_overlapping_runs_cannot_pass_by_input_order(self):
        baseline = dict(commitSha="a"*40, specRevision="r1", fixtureDigest="b"*64)
        specs = {g: dict(dependsOn=[], obligationIds=["O1"]) for g in gate.GUI_GATES}
        failed = run(["O1"], result="FAIL", failureReason="mismatch",
                     runId="failed", finishedAt="2026-12-01T02:00:00Z", **baseline)
        passed = run(["O1"], runId="passed", finishedAt="2026-12-01T01:00:00Z", **baseline)
        for rows in ([failed, passed], [passed, failed]):
            report = gate.evaluate_gui_gates([ob("O1")], rows, [], specs, baseline)
            self.assertIn("OBLIGATIONS_REMAIN", report["gates"]["G0"]["reasons"])
        passed["finishedAt"] = failed["finishedAt"]
        report = gate.evaluate_gui_gates([ob("O1")], [failed, passed], [], specs, baseline)
        self.assertIn("RUN_ORDER_AMBIGUOUS", report["gates"]["G0"]["reasons"])
        with self.assertRaisesRegex(ValueError, 'unique run IDs'):
            gate.evaluate_gui_gates([ob('O1')], [passed, passed], [], specs, baseline)
        with self.assertRaisesRegex(ValueError, 'unknown or duplicate obligations'):
            gate.evaluate_gui_gates([ob('O1')], [run(['missing'], **baseline)], [], specs, baseline)
        passed['result'] = 'PASS'
        other = dict(passed, runId='other')
        report = gate.evaluate_gui_gates([ob('O1')], [passed, other], [], specs, baseline)
        self.assertIn('RUN_ORDER_AMBIGUOUS', report['gates']['G0']['reasons'])
