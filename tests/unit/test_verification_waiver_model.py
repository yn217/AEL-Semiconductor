from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import verification_waiver as vw

UTC = timezone.utc
EXP = datetime(2027, 1, 1, tzinfo=UTC)
SCOPE = dict(ruleId="RULE-1", entityRef="OBL-1", profileId="default", subjectDigest="a" * 64)
RISK = dict(category="known_defect", rationale="r", evidenceRefs=["EV-1"], impact="i", mitigation="m",
            owner="o", approvalRef="REV-1", expiresAt="2027-01-01T00:00:00Z", recheckConditions=["rtl change"])
SUBJECT = dict(SCOPE)


def run(risk=None, subject=None, now=EXP - timedelta(seconds=1), scope=None, **kw):
    return vw.evaluate(scope or SCOPE, dict(RISK, **(risk or {})), dict(SUBJECT, **(subject or {})), now, **kw)


class WaiverModel(unittest.TestCase):
    def test_valid_shapes(self):
        vw.validate("waiverScope", SCOPE)
        vw.validate("waiverScope", dict(SCOPE, instanceRef="top.u0", metricKind="coverage"))
        for cat in ("not_applicable", "unreachable", "known_defect", "tool_limitation"):
            vw.validate("riskRecord", dict(RISK, category=cat))

    def test_rejects_malformed(self):
        for name, obj in [("waiverScope", {k: v for k, v in SCOPE.items() if k != "subjectDigest"}),
                          ("waiverScope", dict(SCOPE, extra=1)),
                          ("waiverScope", dict(SCOPE, subjectDigest="A" * 64)),
                          ("riskRecord", dict(RISK, category="other")),
                          ("riskRecord", {k: v for k, v in RISK.items() if k != "expiresAt"}),
                          ("riskRecord", dict(RISK, expiresAt="2027-01-01T00:00:00")),
                          ("riskRecord", dict(RISK, expiresAt="2027-13-01T00:00:00Z")),
                          ("riskRecord", dict(RISK, evidenceRefs=[])),
                          ("riskRecord", dict(RISK, approvalRef=""))]:
            with self.assertRaises(ValueError, msg=str(obj)):
                vw.validate(name, obj)

    def test_wvr_d01_expiry_boundary(self):
        self.assertEqual(run(now=EXP - timedelta(microseconds=1), approved=True)["state"], "valid")
        self.assertEqual(run(now=EXP, approved=True)["state"], "expired")
        jst = timezone(timedelta(hours=9))
        self.assertEqual(run(now=EXP.astimezone(jst), approved=True)["state"], "expired")
        with self.assertRaises(ValueError):
            run(now=datetime(2026, 1, 1))

    def test_wvr_d02_profile_mismatch(self):
        r = run(subject=dict(profileId="other"), approved=True)
        self.assertEqual((r["state"], r["effect"]), ("scope_mismatch:profileId", "none"))

    def test_scope_optional_fields(self):
        scope = dict(SCOPE, instanceRef="top.u0")
        self.assertEqual(run(scope=scope, subject=dict(instanceRef="top.u1"), approved=True)["effect"], "none")
        self.assertEqual(run(scope=scope, subject=dict(instanceRef="top.u0"), approved=True)["state"], "valid")

    def test_wvr_d03_digest_change(self):
        self.assertEqual(run(subject=dict(subjectDigest="b" * 64), approved=True)["state"], "reapproval_required")

    def test_wvr_d04_known_defect_never_pass(self):
        r = run(approved=True)
        self.assertEqual(r["effect"], "risk_accepted")

    def test_wvr_d05_tool_limitation_not_na(self):
        r = run(risk=dict(category="tool_limitation"), approved=True)
        self.assertNotEqual(r["effect"], "exclude_from_denominator")

    def test_wvr_d06_unapproved_stays_in_denominator(self):
        for cat in ("not_applicable", "known_defect"):
            self.assertEqual(run(risk=dict(category=cat))["effect"], "none")

    def test_na_excludes_only_when_approved(self):
        self.assertEqual(run(risk=dict(category="not_applicable"), approved=True)["effect"], "exclude_from_denominator")

    def test_unreachable_unknown_without_confirmation(self):
        r = run(risk=dict(category="unreachable"), approved=True)
        self.assertEqual((r["state"], r["effect"]), ("unknown", "none"))
        self.assertEqual(run(risk=dict(category="unreachable"), approved=True, assumptions_confirmed=True)["state"], "valid")

    def test_inputs_not_mutated(self):
        risk = deepcopy(RISK)
        vw.evaluate(SCOPE, risk, SUBJECT, EXP - timedelta(days=1), approved=True)
        self.assertEqual(risk, RISK)


if __name__ == "__main__":
    unittest.main()
