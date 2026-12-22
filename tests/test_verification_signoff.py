import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_signoff import STAGES, baseline_digest, evaluate

BASE = {"snapshotId": "S1", "profileRefs": ["P1"], "requirementDigest": "r", "obligationDigest": "o",
        "policyVersion": "1", "selectedRunRefs": ["run1"], "aggregationPolicyRefs": [], "waiverRefs": []}


def gate(stage, **kw):
    g = {"id": f"g-{stage}", "stage": stage, "status": "pass", "snapshotId": "S1", "profileRef": "P1",
         "evidenceRefs": ["e1"]}
    if stage == "coverage":
        g.update(threshold=90, measured=95)
    g.update(kw)
    return g


class SignoffTest(unittest.TestCase):
    def make(self):
        return {"baseline": copy.deepcopy(BASE), "gates": [gate(x) for x in STAGES[:-1]],
                "scopeApproval": {"baselineDigest": baseline_digest(BASE)}}

    def approve(self, s):
        r = evaluate(s)
        s["review"] = {"baselineDigest": r["baselineDigest"], "gateResultDigest": r["gateResultDigest"],
                       "actorRef": "alice", "actorType": "human", "decision": "approved"}
        return evaluate(s)

    def gate(self, s, stage):
        return next(g for g in s["gates"] if g["stage"] == stage)

    def test_all_pass_with_review(self):
        self.assertEqual(self.approve(self.make())["verdict"], "pass")

    def test_no_review_incomplete(self):
        self.assertEqual(evaluate(self.make())["verdict"], "incomplete")

    def test_required_fail(self):
        s = self.make(); self.gate(s, "checkpoint")["status"] = "fail"
        self.assertEqual(self.approve(s)["verdict"], "fail")

    def test_incomplete_unknown_stale_not_pass(self):
        for st in ("incomplete", "unknown", "stale", None, "not_run"):
            s = self.make(); self.gate(s, "links")["status"] = st
            self.assertEqual(self.approve(s)["verdict"], "incomplete", st)

    def test_threshold_undefined_incomplete_and_no_blanket_100(self):
        s = self.make(); self.gate(s, "coverage")["threshold"] = None
        self.assertEqual(self.approve(s)["verdict"], "incomplete")
        self.assertEqual(self.approve(self.make())["verdict"], "pass")  # 95 < 100 yet passes 90 criterion

    def test_threshold_boundary(self):
        s = self.make(); g = self.gate(s, "coverage"); g["measured"] = 90
        self.assertEqual(self.approve(s)["verdict"], "pass")
        g["measured"] = 89.9
        self.assertEqual(self.approve(s)["verdict"], "fail")
        g["measured"] = None
        self.assertEqual(self.approve(s)["verdict"], "incomplete")

    def test_na_needs_approval(self):
        s = self.make(); g = self.gate(s, "waiver"); g["status"] = "NA"
        self.assertEqual(self.approve(s)["verdict"], "incomplete")
        g["naApprovalRef"] = "appr-1"
        self.assertEqual(self.approve(s)["verdict"], "pass")

    def test_known_fail_acceptance_not_pass(self):
        for st in ("fail", "pass"):
            s = self.make(); g = self.gate(s, "checkpoint"); g["acceptedKnownFail"] = True; g["status"] = st
            r = self.approve(s)
            self.assertEqual(r["verdict"], "fail")
            self.assertEqual(r["exceptionCandidates"], ["g-checkpoint"])

    def test_other_snapshot_profile_demo_excluded(self):
        for k, v in (("snapshotId", "S0"), ("profileRef", "P2"), ("evidenceKind", "demo"), ("evidenceRefs", [])):
            s = self.make(); self.gate(s, "checkpoint")[k] = v
            self.assertEqual(self.approve(s)["verdict"], "incomplete", k)

    def test_unapproved_scope(self):
        s = self.make(); s["scopeApproval"] = {}
        self.assertEqual(self.approve(s)["verdict"], "incomplete")

    def test_missing_stage_incomplete(self):
        s = self.make(); s["gates"] = [g for g in s["gates"] if g["stage"] != "gap"]
        self.assertEqual(self.approve(s)["verdict"], "incomplete")

    def test_changing_runs_after_review_invalidates(self):
        s = self.make(); self.approve(s)
        s["baseline"]["selectedRunRefs"] = ["run2"]
        s["scopeApproval"] = {"baselineDigest": baseline_digest(s["baseline"])}
        self.assertEqual(evaluate(s)["verdict"], "incomplete")

    def test_dropping_or_unrequiring_gate_invalidates_review(self):
        s = self.make(); s["gates"].append(gate("links", id="extra"))
        self.assertEqual(self.approve(s)["verdict"], "pass")
        self.gate(s, "links")["required"] = False
        self.assertEqual(evaluate(s)["verdict"], "incomplete")
        s["gates"] = [g for g in s["gates"] if g["id"] != "extra"]
        self.assertEqual(evaluate(s)["verdict"], "incomplete")

    def test_review_requires_identified_human_and_approval(self):
        s = self.make(); self.approve(s)
        for k, v in (("actorRef", " "), ("actorType", "ai")):
            t = copy.deepcopy(s); t["review"][k] = v
            self.assertEqual(evaluate(t)["verdict"], "incomplete", k)
        s["review"]["decision"] = "rejected"
        self.assertEqual(evaluate(s)["verdict"], "fail")

    def test_unknown_stage_not_ignored(self):
        s = self.make(); s["gates"].append(gate("bogus", id="x"))
        r = self.approve(s)
        self.assertEqual(r["unknownStageGates"], ["x"])
        self.assertNotEqual(r["verdict"], "pass")


if __name__ == "__main__":
    unittest.main()
