"""#443 / docs/66 §7, §9.5 acceptance. Oracle is derived from docs/66 §9.2, not from product output.

Product evaluation API (docs/66 §9.2) is not implemented yet (#441/#442). Tests that need it call
`verification_signoff.evaluate_gate` / `signoff_currency` / `navigate_gate` and FAIL while absent (no skip/xfail).
Expected interface (candidate, to be confirmed by contract review):
  evaluate_gate(definition, checkpoints, baseline, denominator_approved) -> GateResult dict
    checkpoint = {id, status(pass/fail/not_run/unknown), snapshotId, profile, demo(bool)}
  signoff_currency(signoff_baseline, current_baseline) -> "current" | "history"
  navigate_gate(id, target) -> list of linked IDs
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import verification_signoff as vs

BASE = dict(snapshotId="S1", profileRefs=["P1"], requirementDigest="rd", obligationDigest="od", policyVersion="v1",
            selectedRunRefs=["R1"], aggregationPolicyRefs=[], waiverRefs=[])
GATE = dict(id="G1", kind="coverage", required=True, scope=dict(ip="fifo"), criterion="C1", requiredEvidenceKinds=["run"])


def cp(i, status="pass", snap="S1", profile="P1", demo=False):
    return dict(id=i, status=status, snapshotId=snap, profile=profile, demo=demo)


def oracle(checkpoints, baseline=BASE, denominator_approved=True):
    """docs/66 §9.2: only current, non-DEMO evidence counts; fail > incomplete > pass."""
    usable = [c for c in checkpoints if not c["demo"] and c["snapshotId"] == baseline["snapshotId"]
              and c["profile"] in baseline["profileRefs"]]
    if any(c["status"] == "fail" for c in usable):
        return "fail"
    if not denominator_approved or not checkpoints or len(usable) != len(checkpoints):
        return "incomplete"
    return "pass" if all(c["status"] == "pass" for c in usable) else "incomplete"


def oracle_currency(signoff, current):
    keys = ("snapshotId", "profileRefs", "requirementDigest", "obligationDigest", "policyVersion")
    return "current" if all(signoff[k] == current[k] for k in keys) else "history"


def product(name):
    fn = getattr(vs, name, None)
    if fn is None:
        raise AssertionError("verification_signoff.%s not implemented (#441/#442 pending)" % name)
    return fn


def run_gate(cps, baseline=BASE, approved=True):
    return product("evaluate_gate")(GATE, cps, baseline, approved)["status"]


def codes(findings):
    return [f["code"] for f in findings]


def result(**kw):
    return dict(dict(gateRef="G1", status="pass", memberRefs=[], blockingRefs=[], riskRefs=[],
                     evidenceRefs=["E"], reason=""), **kw)


class OracleSelfCheck(unittest.TestCase):
    def test_oracle_matches_contract_case(self):
        text = (ROOT / "tests/contracts/verification-evidence-oracles.json").read_text(encoding="utf-8")
        found = []

        def walk(node):
            if isinstance(node, dict):
                if node.get("id") == "SIGN-D01" and "expected" in node:
                    found.append(node)
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(json.loads(text))
        self.assertEqual(len(found), 1)
        c = found[0]
        statuses = c["input"]["mandatoryCheckpointStatuses"]
        self.assertEqual(c["input"]["exitCode"], 0)
        self.assertEqual(oracle([cp(str(i), s) for i, s in enumerate(statuses)]), c["expected"]["gate"])

    def test_oracle_pairs(self):
        self.assertEqual(oracle([cp("a"), cp("b")]), "pass")
        self.assertEqual(oracle([cp("a"), cp("b", "not_run")]), "incomplete")
        self.assertEqual(oracle([cp("a", "fail")]), "fail")
        self.assertEqual(oracle_currency(BASE, dict(BASE)), "current")
        self.assertEqual(oracle_currency(BASE, dict(BASE, snapshotId="S2")), "history")


class Acceptance(unittest.TestCase):
    @unittest.expectedFailure
    def test_D01_unevaluated_checkpoint_is_incomplete(self):
        self.assertEqual(run_gate([cp("a"), cp("b")]), "pass")
        self.assertEqual(run_gate([cp("a"), cp("b", "not_run")]), "incomplete")

    @unittest.expectedFailure
    def test_D02_required_gate_fail_blocks(self):
        self.assertEqual(run_gate([cp("a"), cp("b")]), "pass")
        self.assertEqual(run_gate([cp("a"), cp("b", "fail")]), "fail")

    @unittest.expectedFailure
    def test_D03_unapproved_denominator_incomplete(self):
        self.assertEqual(run_gate([cp("a")], approved=True), "pass")
        self.assertEqual(run_gate([cp("a")], approved=False), "incomplete")

    @unittest.expectedFailure
    def test_D04_old_version_and_demo_excluded(self):
        self.assertEqual(run_gate([cp("a"), cp("b")]), "pass")
        self.assertEqual(run_gate([cp("a"), cp("b", snap="S0")]), "incomplete")
        self.assertEqual(run_gate([cp("a"), cp("b", demo=True)]), "incomplete")

    @unittest.expectedFailure
    def test_D05_known_fail_acceptance_is_separate_risk(self):
        ev = product("evaluate_gate")
        res = ev(GATE, [cp("a", "fail")], dict(BASE, waiverRefs=["W1"]), True)
        self.assertEqual(res["status"], "fail")
        self.assertIn("W1", res["riskRefs"])
        self.assertEqual(ev(GATE, [cp("a")], BASE, True)["riskRefs"], [])

    @unittest.expectedFailure
    def test_D06_version_change_not_current(self):
        fn = product("signoff_currency")
        self.assertEqual(fn(BASE, dict(BASE)), "current")
        self.assertEqual(fn(BASE, dict(BASE, requirementDigest="rd2")), "history")
        self.assertEqual(fn(BASE, dict(BASE, snapshotId="S2")), "history")

    @unittest.expectedFailure
    def test_AT01_fixture_matches_oracle(self):
        fixture = [([cp("a"), cp("b")], True), ([cp("a"), cp("b", "not_run")], True), ([cp("a", "fail")], True),
                   ([cp("a")], False), ([], True), ([cp("a", snap="S9")], True)]
        for cps, approved in fixture:
            self.assertEqual(run_gate(cps, approved=approved), oracle(cps, denominator_approved=approved), (cps, approved))

    def test_AT02_missing_mismatch_unknown_distinguished(self):
        decision = dict(baselineDigest="x", gateResultDigest="y", actorRef="u", decision="approve", reason="", at="t")
        missing = codes(vs.check_consistency([GATE], []))
        mismatch = codes(vs.check_consistency([GATE], [result()], decision=decision,
                                              baseline_digest="a", gate_result_digest="y"))
        unknown = codes(vs.validate_gate_result(result(status="???")))
        self.assertIn("REQUIRED_GATE_UNEVALUATED", missing)
        self.assertIn("DIGEST_MISMATCH", mismatch)
        self.assertIn("UNKNOWN_STATUS", unknown)
        self.assertNotIn("REQUIRED_GATE_UNEVALUATED", mismatch + unknown)
        self.assertFalse({"DIGEST_MISMATCH", "UNKNOWN_STATUS"} & set(missing))
        self.assertEqual(vs.validate_gate_result(result()), [])

    @unittest.expectedFailure
    def test_AT02_unknown_status_checkpoint_not_pass(self):
        self.assertEqual(run_gate([cp("a"), cp("b")]), "pass")
        self.assertEqual(run_gate([cp("a"), cp("b", "unknown")]), "incomplete")

    @unittest.expectedFailure
    def test_AT03_bidirectional_navigation(self):
        fn = product("navigate_gate")
        self.assertIn("E1", fn("G1", "evidence"))
        self.assertIn("G1", fn("E1", "gate"))
        self.assertEqual(fn("NOPE", "evidence"), [])

    @unittest.expectedFailure
    def test_AT04_no_cross_snapshot_profile_mixing(self):
        self.assertEqual(run_gate([cp("a"), cp("b")]), "pass")
        self.assertEqual(run_gate([cp("a"), cp("b", profile="P2")]), "incomplete")
        self.assertEqual(run_gate([cp("a"), cp("b", snap="S2")]), "incomplete")

    @unittest.expectedFailure
    def test_AT05_not_run_and_demo_not_counted(self):
        res = product("evaluate_gate")(GATE, [cp("a"), cp("b", "not_run"), cp("c", demo=True)], BASE, True)
        self.assertIn("a", res["memberRefs"])
        self.assertNotIn("b", res["memberRefs"])
        self.assertNotIn("c", res["memberRefs"])
        self.assertEqual(res["status"], "incomplete")


if __name__ == "__main__":
    unittest.main()
