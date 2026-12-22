import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verification_signoff as so

BASE = dict(snapshotId="s1", profileRefs=["p1"], requirementDigest="r", obligationDigest="o",
            policyVersion="1", selectedRunRefs=["run1"], aggregationPolicyRefs=["agg1"], waiverRefs=["w1"])


def ev(status="pass", **kw):
    return dict(dict(ref="E1", kind="sim", status=status, snapshotId="s1", profile="p1",
                     runRef="run1", executed=True), **kw)


def member(i="O1", **kw):
    return dict(dict(id=i, approved=True, checkpointRef="C1", sourceAnchor="A1", codeRef="rtl:1",
                     evidence=[ev()]), **kw)


def gate(members, **kw):
    return dict(dict(id="G1", kind="obl", required=True, scope=dict(ip="fifo", profile="p1"),
                     criterion=dict(threshold=1), requiredEvidenceKinds=["sim"], ownerRef="u1",
                     members=members), **kw)


def one(g, base=BASE):
    return so.evaluate(base, [g])["gates"][0]


class SignoffTest(unittest.TestCase):
    def test_pass_with_ratio(self):
        r = one(gate([member()]))
        self.assertEqual((r["status"], r["numerator"], r["denominator"]), ("pass", 1, 1))

    def test_unevaluated_checkpoint_incomplete_D01(self):
        r = one(gate([member(), member("O2", evidence=[])]))
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(r["blockingRefs"], ["O2"])

    def test_fail_blocks_D02(self):
        e = so.evaluate(BASE, [gate([member(evidence=[ev("fail")])])])
        self.assertEqual((e["gates"][0]["status"], e["overall"]), ("fail", "fail"))

    def test_unapproved_denominator_D03(self):
        r = one(gate([member(), member("O2", approved=False)]))
        self.assertEqual((r["status"], r["unapprovedRefs"]), ("incomplete", ["O2"]))

    def test_old_snapshot_demo_unexecuted_excluded_D04(self):
        for bad in (ev(snapshotId="s0"), ev(demo=True), ev(executed=False), ev(profile="p2"), ev(runRef="x")):
            self.assertEqual(one(gate([member(evidence=[bad])]))["status"], "incomplete")

    def test_waived_fail_stays_fail_D05(self):
        r = one(gate([member(evidence=[ev("fail")], waiverRef="w1")]))
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["acceptedRiskRefs"], ["O1"])

    def test_undefined_threshold_and_empty_denominator_incomplete(self):
        self.assertEqual(one(gate([member()], criterion={}))["status"], "incomplete")
        self.assertEqual(one(gate([member()], criterion=dict(threshold=2)))["status"], "incomplete")
        self.assertEqual(one(gate([]))["status"], "incomplete")

    def test_unknown_status_is_not_pass(self):
        self.assertEqual(one(gate([member(evidence=[ev("weird")])]))["status"], "incomplete")

    def test_na_needs_approval(self):
        self.assertEqual(one(gate([], na=dict(reason="x")))["status"], "incomplete")
        r = one(gate([], na=dict(reason="x", approvalRef="a1")))
        self.assertEqual((r["status"], r["numerator"]), ("NA", None))

    def test_table_and_drill_down(self):
        g = gate([member(), member("O2", sourceAnchor=None)])
        e = so.evaluate(BASE, [g])
        row = so.gate_table(e)[0]
        self.assertEqual((row["ratio"], row["ownerRef"], row["ip"]), ("2/2", "u1", "fifo"))
        dd = so.drill_down(g, e["gates"][0])
        self.assertEqual(dd[1]["missing"], ["sourceAnchor"])

    def test_export_and_version_change_keeps_history_D06(self):
        g = gate([member()])
        e = so.evaluate(BASE, [g])
        dec = dict(baselineDigest=e["baselineDigest"], gateResultDigest=e["gateResultDigest"],
                   actorRef="u2", decision="approve", reason="ok", at="t")
        out = so.export(BASE, [g], [dec])
        self.assertTrue(out["signedOff"])
        for k in ("baselineDigest", "aggregationPolicyRefs", "gates", "unresolved", "approvals", "approvalHistory"):
            self.assertIn(k, out)
        json.dumps(out)
        out2 = so.export(dict(BASE, snapshotId="s2"), [g], [dec])
        self.assertFalse(out2["signedOff"])
        self.assertEqual(out2["overall"], "incomplete")
        self.assertEqual(len(out2["approvalHistory"]), 1)
        self.assertFalse(out2["approvalHistory"][0]["current"])

    def test_pass_without_human_decision_not_signed_off(self):
        out = so.export(BASE, [gate([member()])], [])
        self.assertEqual((out["overall"], out["signedOff"]), ("pass", False))


if __name__ == "__main__":
    unittest.main()
