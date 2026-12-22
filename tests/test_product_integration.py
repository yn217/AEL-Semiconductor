import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from product_integration import evaluate_gate, validate_evidence


def evidence(**over):
    base = dict(testId="t", commit="c1", fixtureDigest="f1", environment="env", command="cmd",
                expected="e", actual="a", result="pass",
                artifactRefs=[{"kind": "execution_log", "ref": "log.txt"}])
    base.update(over)
    return base


def gate(**over):
    base = dict(requirementId="PRD-1", acceptanceId="AT-1", devTaskId="DEV-1", stage="M2",
                applicability="required", status="pass", evidenceRefs=["e1"], blockingReason=None)
    base.update(over)
    return base


def run(g, ev=None, approvals=None, commit="c1", fixture="f1"):
    return evaluate_gate(g, {"e1": ev if ev is not None else evidence()}, commit, fixture, approvals)


class ProductIntegrationTest(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(run(gate())["status"], "pass")

    def test_fail_result(self):
        self.assertEqual(run(gate(), evidence(result="fail"))["status"], "fail")

    def test_stale_commit_and_fixture(self):
        self.assertEqual(run(gate(), commit="c2")["status"], "stale")
        self.assertEqual(run(gate(), fixture="f2")["status"], "stale")

    def test_no_evidence_is_not_run(self):
        self.assertEqual(run(gate(evidenceRefs=[]))["status"], "not_run")

    def test_missing_evidence_incomplete(self):
        self.assertEqual(run(gate(evidenceRefs=["zzz"]))["status"], "incomplete")

    def test_test_spec_only_not_counted(self):
        ev = evidence(artifactRefs=[{"kind": "test_spec", "ref": "spec.md"}])
        self.assertTrue(validate_evidence(ev))
        self.assertEqual(run(gate(), ev)["status"], "incomplete")

    def test_screenshot_and_json_alone_not_execution(self):
        ev = evidence(artifactRefs=[{"kind": "screenshot", "ref": "a.png"},
                                    {"kind": "json_expectation", "ref": "x.json"}])
        self.assertEqual(run(gate(), ev)["status"], "incomplete")

    def test_invalid_evidence_fields(self):
        self.assertTrue(validate_evidence(evidence(artifactRefs=[{"kind": "video", "ref": "v"}])))
        self.assertTrue(validate_evidence(evidence(command="")))
        self.assertTrue(validate_evidence(evidence(result="maybe")))
        self.assertTrue(validate_evidence(evidence(reviewRef="")))
        self.assertTrue(validate_evidence("x"))
        self.assertEqual(validate_evidence(evidence(reviewRef="rev-1")), [])

    def test_declared_pass_without_support_is_not_pass(self):
        self.assertNotEqual(run(gate(), evidence(command=""))["status"], "pass")

    def test_declared_status_not_trusted(self):
        self.assertEqual(run(gate(status="fail"))["status"], "incomplete")

    def test_invalid_status_unknown(self):
        self.assertEqual(run(gate(status="passed"))["status"], "unknown")
        self.assertEqual(run(gate(requirementId=""))["status"], "unknown")
        self.assertEqual(evaluate_gate(None, {}, "c", "f")["status"], "unknown")

    def test_na_needs_approval_and_rationale(self):
        g = gate(status="NA", applicability="not_applicable", evidenceRefs=[], naApprovalRef="ap")
        self.assertEqual(run(g)["status"], "unknown")
        self.assertEqual(run(g, approvals={"ap": {"approver": "yn217"}})["status"], "unknown")
        self.assertEqual(run(g, approvals={"ap": {"approver": "yn217", "rationale": "out of scope"}})["status"], "NA")

    def test_not_applicable_with_pass_status_unknown(self):
        self.assertEqual(run(gate(applicability="NA"))["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
