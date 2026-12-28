from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import verification_waiver as vw

D = "a" * 64
NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)


def waiver(**kw):
    w = {"id": "W1", "ruleId": "R1", "targetId": "OBL-1", "targetDigest": D, "profileId": "p1",
         "revision": 1, "expiresAt": "2026-12-23T00:00:00Z", "category": "not_applicable",
         "approvalRef": "A1"}
    w.update(kw)
    return w


TARGET = {"id": "OBL-1", "ruleId": "R1", "profileId": "p1", "digest": D}
APPROVAL = {"id": "A1", "status": "approved", "waiverId": "W1", "revision": 1,
            "approver": "bob", "category": "not_applicable"}


def check(w=None, target=None, approvals=(APPROVAL,), now=NOW, **kw):
    return vw.check_waiver(w or waiver(), target or TARGET, now, approvals, **kw)


class WaiverValidityTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(check()["state"], "valid")

    def test_expiry_boundary_wvr_d01(self):
        self.assertEqual(check(waiver(expiresAt="2026-12-22T00:00:00Z"))["state"], "expired")
        self.assertEqual(check(waiver(expiresAt="2026-12-22T00:00:01Z"))["state"], "valid")
        self.assertEqual(check(waiver(expiresAt="2026-12-22T09:00:00+09:00"))["state"], "expired")

    def test_naive_times_not_guessed(self):
        self.assertEqual(check(waiver(expiresAt="2026-12-30T00:00:00"))["state"], "invalid")
        self.assertEqual(check(now=datetime(2026, 1, 1))["state"], "unknown")

    def test_no_expiry_not_added(self):
        w = waiver()
        del w["expiresAt"]
        self.assertEqual(check(w)["state"], "unknown")

    def test_profile_mismatch_wvr_d02(self):
        r = check(target={**TARGET, "profileId": "p2"})
        self.assertEqual(r["state"], "invalid")
        self.assertIn("profile_mismatch", r["reasons"])

    def test_rule_and_target_mismatch(self):
        self.assertIn("rule_mismatch", check(target={**TARGET, "ruleId": "R2"})["reasons"])
        self.assertIn("target_id_mismatch", check(target={**TARGET, "id": "OBL-2"})["reasons"])

    def test_digest_change_requires_reapproval_wvr_d03(self):
        r = check(target={**TARGET, "digest": "b" * 64})
        self.assertEqual(r["state"], "invalid")
        self.assertTrue(r["reapprovalRequired"])

    def test_evidence_loss_and_assumption_change(self):
        r = check(waiver(evidenceRefs=["E1"]), {**TARGET, "evidenceIds": []})
        self.assertTrue(r["reapprovalRequired"])
        self.assertIn("evidence_lost", r["reasons"])
        r = check(waiver(assumptionDigest="x"), {**TARGET, "assumptionDigest": "y"})
        self.assertIn("assumption_changed", r["reasons"])

    def test_instance_required(self):
        w = waiver(instanceRef="u0")
        self.assertIn("instance_missing", check(w)["reasons"])
        self.assertEqual(check(w, {**TARGET, "instances": ["u0"]})["state"], "valid")

    def test_approval_history(self):
        for bad in ((), ({**APPROVAL, "status": "proposed"},), ({**APPROVAL, "revision": 2},),
                    ({**APPROVAL, "approver": ""},), ({**APPROVAL, "category": "known_defect"},)):
            self.assertIn("approval_missing", check(approvals=bad)["reasons"])

    def test_revocation_and_mismatched_approval_scope(self):
        revoked = {**APPROVAL, "id": "A2", "status": "revoked"}
        self.assertIn("approval_missing", check(approvals=(APPROVAL, revoked))["reasons"])
        self.assertIn("approval_missing", check(approvals=({**APPROVAL, "targetDigest": "other"},))["reasons"])
        earlier = {**revoked, "reviewedAt": "2026-12-20T00:00:00Z"}
        renewed = {**APPROVAL, "reviewedAt": "2026-12-21T00:00:00Z"}
        self.assertEqual(check(approvals=(renewed, earlier))["state"], "valid")

    def test_unreachable_checks_91_60_assumptions_and_evidence(self):
        ap = ({**APPROVAL, "category": "unreachable"},)
        full = waiver(category="unreachable", assumptionDigest="x", evidenceRefs=["E1"])
        proof = dict(status="unreachable", complete=True, targetId="OBL-1", ruleId="R1", profileId="p1",
                     targetDigest=D, assumptionDigest="x", evidenceRef="E1")
        tgt = {**TARGET, "assumptionDigest": "x", "evidenceIds": ["E1"], "reachabilityProof": proof}
        self.assertEqual(check(full, tgt, approvals=ap)["state"], "valid")
        r = check(waiver(category="unreachable"), tgt, approvals=ap)
        self.assertEqual(r["state"], "unknown")
        self.assertIn("unreachable_assumption_missing", r["reasons"])
        self.assertIn("unreachable_evidence_missing", r["reasons"])
        wrong = {**tgt, "reachabilityProof": {**proof, "profileId": "p2"}}
        self.assertIn("unreachable_proof_scope_unverified", check(full, wrong, approvals=ap)["reasons"])
        r = check(full, {**TARGET, "evidenceIds": ["E1"]}, approvals=ap)
        self.assertEqual((r["state"], r["reasons"]), ("invalid", ["assumption_changed"]))
        r = check(full, {**tgt, "assumptionDigest": "y"}, approvals=ap)
        self.assertEqual(r["state"], "invalid")
        self.assertTrue(r["reapprovalRequired"])
        r = check(full, {**tgt, "evidenceIds": []}, approvals=ap)
        self.assertIn("evidence_lost", r["reasons"])

    def test_unknown_category(self):
        self.assertEqual(check(waiver(category="other"))["state"], "unknown")


class ApplyTests(unittest.TestCase):
    ITEMS = [{**TARGET, "status": "FAIL"}, {"id": "OBL-2", "status": "FAIL"},
             {"id": "OBL-3", "status": "unknown"}, {"id": "OBL-4", "status": "PASS"}]

    def run_apply(self, cat, approved=True, **kw):
        w = waiver(category=cat, **kw)
        ap = ({**APPROVAL, "category": cat},) if approved else ()
        res = vw.check_waiver(w, TARGET, NOW, ap)
        return vw.apply_waivers(self.ITEMS, [(w, res)], now=NOW)

    def test_approved_na_excluded(self):
        out = self.run_apply("not_applicable")
        self.assertEqual((out["denominatorBefore"], out["denominatorAfter"]), (4, 3))

    def test_checked_waiver_cannot_apply_after_target_changes(self):
        w = waiver()
        result = vw.check_waiver(w, TARGET, NOW, (APPROVAL,))
        for changed in ({"digest": "new"}, {"profileId": "other"}, {"ruleId": "other"}):
            out = vw.apply_waivers([{**TARGET, "status": "FAIL", **changed}], [(w, result)], now=NOW)
            self.assertEqual(out["denominatorAfter"], 1)

    def test_checked_waiver_expires_before_application(self):
        w = waiver()
        result = vw.check_waiver(w, TARGET, NOW, (APPROVAL,))
        expired = datetime(2026, 12, 23, tzinfo=timezone.utc)
        self.assertEqual(vw.apply_waivers(self.ITEMS, [(w, result)], now=expired)["excluded"], 0)
        self.assertEqual(vw.check_waiver(w, TARGET, NOW, ({**APPROVAL, "reviewedAt": "2026-12-23T00:00:00Z"},))["state"], "invalid")

    def test_unapproved_stays_in_denominator_wvr_d06(self):
        self.assertEqual(self.run_apply("not_applicable", approved=False)["denominatorAfter"], 4)

    def test_expired_not_excluded(self):
        out = self.run_apply("not_applicable", expiresAt="2026-12-22T00:00:00Z")
        self.assertEqual(out["denominatorAfter"], 4)

    def test_known_defect_keeps_fail_wvr_d04(self):
        out = self.run_apply("known_defect")
        row = out["rows"][0]
        self.assertEqual((row["status"], row["riskAccepted"], row["excluded"]), ("FAIL", True, False))
        self.assertEqual(out["denominatorAfter"], 4)

    def test_tool_limitation_not_na_wvr_d05(self):
        out = self.run_apply("tool_limitation")
        self.assertFalse(out["rows"][0]["excluded"])
        self.assertEqual(out["denominatorAfter"], 4)

    def test_unreachable_not_excluded(self):
        self.assertEqual(self.run_apply("unreachable")["denominatorAfter"], 4)


if __name__ == "__main__":
    unittest.main()
