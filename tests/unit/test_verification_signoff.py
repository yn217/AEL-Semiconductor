import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import verification_signoff as so
from verification_signoff import STAGES, baseline_digest, evaluate

BASE = {"snapshotId": "S1", "profileRefs": ["P1"], "requirementDigest": "r", "obligationDigest": "o",
        "policyVersion": "1", "selectedRunRefs": ["run1"], "aggregationPolicyRefs": [], "waiverRefs": []}
EVIDENCE = {"evidenceId": "e1", "kind": "run", "inputSnapshotId": "S1", "inputDigest": "sha256:0", "tool": "t",
            "toolVersion": "1", "origin": "real_tool", "applicability": "applicable", "result": "pass",
            "signoff": "not_requested"}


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
                "scopeApproval": {"baselineDigest": baseline_digest(BASE), "actorRef": "owner",
                                  "actorType": "human", "decision": "approve"}}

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
        self.assertEqual(self.approve(s)["verdict"], "incomplete")
        g["naApproval"] = dict(id="appr-1", gateRef=g["id"], baselineDigest=baseline_digest(s["baseline"]),
                               actorRef="owner", actorType="human", decision="approved", reason="not applicable")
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
        s["scopeApproval"] = {"baselineDigest": baseline_digest(s["baseline"]), "actorRef": "owner",
                              "actorType": "human", "decision": "approve"}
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


import verification_signoff as so

TBASE = dict(snapshotId="s1", profileRefs=["p1"], requirementDigest="r", obligationDigest="o",
            policyVersion="1", selectedRunRefs=["run1"], aggregationPolicyRefs=["agg1"], waiverRefs=["w1"])


def ev(status="pass", **kw):
    return dict(dict(ref="E1", kind="sim", status=status, snapshotId="s1", profile="p1",
                     runRef="run1", executed=True), **kw)


def member(i="O1", **kw):
    return dict(dict(id=i, approved=True, checkpointRef="C1", sourceAnchor="A1", codeRef="rtl:1",
                     evidence=[ev()]), **kw)


def tgate(members, **kw):
    return dict(dict(id="G1", kind="obl", required=True, scope=dict(ip="fifo", profile="p1"),
                     criterion=dict(threshold=1), requiredEvidenceKinds=["sim"], ownerRef="u1",
                     members=members), **kw)


def one(g, base=TBASE):
    return so.evaluate(base, [g])["gates"][0]


def complete_gates():
    return [tgate([member()], id="G-" + stage, stage=stage) for stage in so.STAGES[:-1]]


def scope_approval():
    return dict(baselineDigest=so.digest(TBASE), actorRef="owner", actorType="human", decision="approve")


class GateTableTest(unittest.TestCase):
    def test_profile_scope_duplicates_and_review_digest(self):
        base = dict(TBASE, profileRefs=["p1", "p2"])
        wrong = tgate([member(evidence=[ev(profile="p2")])])
        self.assertEqual(one(wrong, base)["status"], "incomplete")
        duplicate = tgate([member(), member()])
        self.assertEqual(one(duplicate)["status"], "incomplete")
        g = tgate([member()])
        old = so.evaluate(TBASE, [g])
        changed = tgate([member(evidence=[ev(ref="E2")])])
        new = so.evaluate(TBASE, [changed])
        self.assertNotEqual(old["gateResultDigest"], new["gateResultDigest"])
        self.assertEqual(so.evaluate(TBASE, [g, g])["overall"], "incomplete")

    def test_pass_with_ratio(self):
        r = one(tgate([member()]))
        self.assertEqual((r["status"], r["numerator"], r["denominator"]), ("pass", 1, 1))

    def test_unevaluated_checkpoint_incomplete_D01(self):
        r = one(tgate([member(), member("O2", evidence=[])]))
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(r["blockingRefs"], ["O2"])

    def test_fail_blocks_D02(self):
        e = so.evaluate(TBASE, [tgate([member(evidence=[ev("fail")])])])
        self.assertEqual((e["gates"][0]["status"], e["overall"]), ("fail", "fail"))

    def test_unapproved_denominator_D03(self):
        r = one(tgate([member(), member("O2", approved=False)]))
        self.assertEqual((r["status"], r["unapprovedRefs"]), ("incomplete", ["O2"]))

    def test_old_snapshot_demo_unexecuted_excluded_D04(self):
        for bad in (ev(snapshotId="s0"), ev(demo=True), ev(executed=False), ev(profile="p2"), ev(runRef="x")):
            self.assertEqual(one(tgate([member(evidence=[bad])]))["status"], "incomplete")

    def test_waived_fail_stays_fail_D05(self):
        r = one(tgate([member(evidence=[ev("fail")], waiverRef="w1")]))
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["acceptedRiskRefs"], ["O1"])

    def test_undefined_threshold_and_empty_denominator_incomplete(self):
        self.assertEqual(one(tgate([member()], criterion={}))["status"], "incomplete")
        self.assertEqual(one(tgate([member()], criterion=dict(threshold=2)))["status"], "incomplete")
        self.assertEqual(one(tgate([]))["status"], "incomplete")

    def test_unknown_status_is_not_pass(self):
        self.assertEqual(one(tgate([member(evidence=[ev("weird")])]))["status"], "incomplete")

    def test_na_needs_approval(self):
        self.assertEqual(one(tgate([], na=dict(reason="x")))["status"], "incomplete")
        approval = dict(id="a1", gateRef="G1", baselineDigest=so.digest(TBASE),
                        actorRef="owner", actorType="human", decision="approved", reason="x")
        self.assertEqual(one(tgate([], na=dict(reason="x", approvalRef="a1")))["status"], "incomplete")
        r = one(tgate([], na=dict(reason="x", approvalRef="a1", approval=approval)))
        self.assertEqual((r["status"], r["numerator"]), ("NA", None))
        failed = one(tgate([member(evidence=[ev("fail")])],
                           na=dict(reason="x", approvalRef="a1", approval=approval)))
        self.assertEqual(failed["status"], "fail")

    def test_table_and_drill_down(self):
        g = tgate([member(), member("O2", sourceAnchor=None)])
        e = so.evaluate(TBASE, [g])
        row = so.gate_table(e)[0]
        self.assertEqual((row["ratio"], row["ownerRef"], row["ip"]), ("2/2", "u1", "fifo"))
        dd = so.drill_down(g, e["gates"][0])
        self.assertEqual(dd[1]["missing"], ["sourceAnchor"])

    def test_export_and_version_change_keeps_history_D06(self):
        gates = complete_gates()
        e = so.evaluate(TBASE, gates)
        dec = dict(baselineDigest=e["baselineDigest"], gateResultDigest=e["gateResultDigest"],
                   actorRef="u2", decision="approve", reason="ok", at="2026-12-22T00:00:00Z")
        audit = dict(EVIDENCE, evidenceId="E1", inputSnapshotId="s1", kind="sim")
        out = so.export(TBASE, gates, [dec], [audit], scope_approval())
        self.assertTrue(out["signedOff"])
        for k in ("baselineDigest", "aggregationPolicyRefs", "gates", "unresolved", "approvals", "approvalHistory"):
            self.assertIn(k, out)
        json.dumps(out)
        out2 = so.export(dict(TBASE, snapshotId="s2"), gates, [dec], [EVIDENCE], scope_approval())
        self.assertFalse(out2["signedOff"])
        self.assertEqual(out2["overall"], "incomplete")
        self.assertEqual(len(out2["approvalHistory"]), 1)
        self.assertFalse(out2["approvalHistory"][0]["current"])

    def test_pass_without_human_decision_not_signed_off(self):
        out = so.export(TBASE, [tgate([member()])], [], [EVIDENCE])
        self.assertEqual((out["overall"], out["signedOff"]), ("pass", False))

    def test_signoff_requires_audited_evidence(self):
        g = tgate([member()])
        dec = dict(baselineDigest=so.evaluate(TBASE, [g])["baselineDigest"],
                   gateResultDigest=so.evaluate(TBASE, [g])["gateResultDigest"],
                   actorRef="u2", decision="approve", reason="ok", at="t")
        self.assertFalse(so.export(TBASE, [g], [dec], [])["signedOff"])
        demo_approved = dict(EVIDENCE, origin="demo", signoff="approved", signoffRef="s1")
        out = so.export(TBASE, [g], [dec], [demo_approved])
        self.assertFalse(out["signedOff"])
        self.assertIn("DEMO_SIGNOFF", [f["code"] for f in out["auditFindings"]])

    def test_export_rejects_unrelated_stale_or_demo_audit_and_invalid_review(self):
        gates = complete_gates()
        evl = so.evaluate(TBASE, gates)
        dec = dict(baselineDigest=evl["baselineDigest"], gateResultDigest=evl["gateResultDigest"],
                   actorRef="u2", decision="approve", reason="ok", at="2026-12-22T00:00:00Z")
        audit = dict(EVIDENCE, evidenceId="E1", inputSnapshotId="s1", kind="sim")
        self.assertTrue(so.export(TBASE, gates, [dec], [audit], scope_approval())["signedOff"])
        for bad in (dict(audit, evidenceId="other"), dict(audit, inputSnapshotId="s0"),
                    dict(audit, origin="demo"), dict(audit, result="fail")):
            self.assertFalse(so.export(TBASE, gates, [dec], [bad], scope_approval())["signedOff"])
        for bad in (dict(dec, actorRef=" "), dict(dec, at="t"), dict(dec, reason="")):
            self.assertFalse(so.export(TBASE, gates, [bad], [audit], scope_approval())["signedOff"])
        self.assertFalse(so.export(TBASE, gates, [dec], [audit])["signedOff"])
        self.assertFalse(so.export(TBASE, gates, [dec, dict(dec, decision="reject")],
                                   [audit], scope_approval())["signedOff"])

    def test_demo_origin_and_missing_evidence_identity_do_not_pass(self):
        for bad in (ev(origin="demo"), ev(ref=""), ev(executed="false")):
            self.assertEqual(one(tgate([member(evidence=[bad])]))["status"], "incomplete")

    def test_checkpoint_cannot_use_a_partial_coverage_threshold(self):
        g = tgate([member(), member("O2", evidence=[])], stage="checkpoint", criterion=dict(threshold=0.5))
        self.assertEqual(one(g)["status"], "incomplete")
        g["stage"] = "coverage"
        self.assertEqual(one(g)["status"], "pass")


if __name__ == "__main__":
    unittest.main()
