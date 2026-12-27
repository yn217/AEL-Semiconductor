"""docs/65 7 / 9.5 acceptance (#439). Expected values are hand-derived from the spec, not copied from outputs."""
import json
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import coverage_dashboard_model as cdm
import domain_model
import verification_waiver as vw

UTC = timezone.utc
EXP = datetime(2026, 12, 31, tzinfo=UTC)
NOW = datetime(2026, 12, 22, tzinfo=UTC)
D1, D2 = "a" * 64, "b" * 64
ORACLES = {c["id"]: c for c in json.loads((ROOT / "tests/contracts/verification-evidence-oracles.json").read_text("utf8"))["cases"]}


def scope(entity="OB1", digest=D1, profile="P"):
    return dict(ruleId="COV-1", entityRef=entity, profileId=profile, subjectDigest=digest)


def risk(category="not_applicable", expires="2026-12-31T00:00:00Z", evidence=("EV1",)):
    return dict(category=category, rationale="r", evidenceRefs=list(evidence), impact="i", mitigation="m",
                owner="o", approvalRef="REV1", expiresAt=expires, recheckConditions=["rtl change"])


def effect(entity="OB1", category="not_applicable", now=NOW, approved=True, subject_digest=D1, profile="P",
           expires="2026-12-31T00:00:00Z", **kw):
    subject = scope(entity, subject_digest, profile)
    return vw.evaluate(scope(entity), risk(category, expires), subject, now, approved=approved, **kw)


def node(script, payload):
    src = ("import('" + (ROOT / "viewer/features/verification-plan/verification-waiver.mjs").as_uri()
           + "').then(m=>{const p=JSON.parse(process.argv[1]);" + script + "})")
    out = subprocess.run(["node", "-e", src, json.dumps(payload)], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


def jwaiver(**extra):
    base = dict(id="W1", lifecycle="approved", targetId="OB1", targetDigest=D1, profileId="P", reason="x", reviewer="alice",
                expiresAt="2026-12-31T00:00:00Z",
                extensions=dict(risk=dict(category="not_applicable", impact="none", recheckConditions="c")))
    base.update(extra)
    return base


def jeval(waivers, now="2026-12-22T00:00:00Z", profile="P", digests=None):
    ctx = dict(profileId=profile, now=now, digests=digests if digests is not None else {"OB1": D1})
    return node("console.log(JSON.stringify(m.evaluateWaivers(p.w,p.i,p.c)))",
                dict(w=waivers, i=[{"id": "OB1"}, {"id": "OB2"}], c=ctx))


class At01Fixture(unittest.TestCase):
    """Fixture: OB1 approved NA, OB2 approved known defect (FAIL), OB3 expired NA, OB4 no waiver.
    Hand-derived: 4 items, only OB1 excluded -> denominator 3, numerator 0."""

    def members(self, approve_ob1=True):
        spec = [("OB1", "not_applicable", "2026-12-31T00:00:00Z", approve_ob1),
                ("OB2", "known_defect", "2026-12-31T00:00:00Z", True),
                ("OB3", "not_applicable", "2026-12-01T00:00:00Z", True),
                ("OB4", None, None, False)]
        out = []
        for ref, cat, exp, ok in spec:
            if cat is None:
                out.append({"ref": ref, "status": "unmet"})
                continue
            e = effect(ref, cat, expires=exp, approved=ok)
            out.append({"ref": ref, "status": "excluded" if e["effect"] == "exclude_from_denominator" else "unmet"})
        return out

    def test_expected_counts(self):
        s = cdm.metric_slice({"p": "P"}, "obligation", self.members(), "POL")
        self.assertEqual((s["denominator"], s["excludedCount"], s["numerator"]), (3, 1, 0))
        self.assertEqual(s["memberRefs"], ["OB1", "OB2", "OB3", "OB4"])

    def test_fault_unapproved_exclusion_keeps_denominator(self):
        s = cdm.metric_slice({"p": "P"}, "obligation", self.members(approve_ob1=False), "POL")
        self.assertEqual((s["denominator"], s["excludedCount"]), (4, 0))

    def test_known_fail_not_converted_to_pass(self):
        self.assertEqual(effect("OB2", "known_defect")["effect"], "risk_accepted")


class At02Distinct(unittest.TestCase):
    def test_python_states_are_distinct(self):
        got = {
            "digest_changed": effect(subject_digest=D2)["state"],
            "other_profile": effect(profile="Q")["state"],
            "unknown": effect(category="unreachable")["state"],
            "expired": effect(now=EXP)["state"],
            "unapproved": effect(approved=False)["state"],
            "valid": effect()["state"],
        }
        self.assertEqual(got, {"digest_changed": "reapproval_required", "other_profile": "scope_mismatch:profileId",
                               "unknown": "unknown", "expired": "expired", "unapproved": "unapproved", "valid": "valid"})

    def test_view_states_are_distinct(self):
        st = lambda **kw: jeval([jwaiver()], **kw)["rows"][0]["status"]
        self.assertEqual(st(digests={"OB1": D2}), "stale")
        self.assertEqual(st(digests={}), "unknown")
        self.assertEqual(st(now="bad"), "unknown")
        self.assertEqual(st(), "effective")
        self.assertEqual(st(profile="Q"), "profile_mismatch")

    def test_no_waivers_changes_nothing(self):
        r = jeval([])
        self.assertEqual((r["before"], r["after"], r["rows"]), (2, 2, []))


class At03Navigation(unittest.TestCase):
    """Evidence refs on rows and evidence -> waiver reverse lookup (#438)."""

    def test_forward_row_exposes_evidence_refs(self):
        w = jwaiver(extensions=dict(risk=dict(category="known_defect", evidenceRefs=["EV1"])))
        row = jeval([w])["rows"][0]
        self.assertEqual(row.get("evidenceRefs"), ["EV1"], "waiver row must expose evidence refs for navigation")

    def test_reverse_lookup_from_evidence_to_waiver(self):
        w = jwaiver(extensions=dict(risk=dict(category="known_defect", evidenceRefs=["EV1"])))
        rows = jeval([w, jwaiver(id="W2")])["rows"]
        got = node("console.log(JSON.stringify(m.waiversForRef(p,'EV1').map(r=>r.id)))", rows)
        self.assertEqual(got, ["W1"])
        self.assertEqual(node("console.log(JSON.stringify(m.waiversForRef(p,'NONE')))", rows), [])


    def test_fault_missing_or_malformed_evidence_refs_not_linked(self):
        rows = jeval([jwaiver(), jwaiver(id="W3", extensions=dict(risk=dict(category="known_defect", evidenceRefs="EV1")))])["rows"]
        self.assertEqual([r["evidenceRefs"] for r in rows], [None, None])
        self.assertEqual(node("console.log(JSON.stringify(m.waiversForRef(p,'EV1')))", rows), [])
        self.assertEqual(node("console.log(JSON.stringify(m.waiversForRef(p,'EV1')))", None), [])


class At04NoMixing(unittest.TestCase):
    def test_snapshot_and_mode(self):
        w = dict(id="W1", snapshotId="S1", mode="rtl", expires="2026-12-31")
        self.assertTrue(domain_model.check_evidence(w, snapshot="S1", mode="rtl", today="2026-12-22")["valid"])
        bad = domain_model.check_evidence(w, snapshot="S2", mode="rtl", today="2026-12-22")
        self.assertFalse(bad["valid"])
        self.assertIn("SNAPSHOT_MISMATCH", bad["problems"])

    def test_profile_rejected_in_both_implementations(self):
        self.assertEqual(effect()["effect"], "exclude_from_denominator")
        self.assertEqual(effect(profile="Q")["effect"], "none")
        self.assertEqual(jeval([jwaiver()], profile="Q")["after"], 2)
        self.assertEqual(jeval([jwaiver()])["after"], 1)


class At05NotRunAndDemo(unittest.TestCase):
    def test_synthetic_unknown_and_stale_not_counted(self):
        base = [{"ref": "A", "status": "met"}, {"ref": "B", "status": "unmet"}]
        s0 = cdm.metric_slice({}, "obligation", base, "POL")
        extra = [{"ref": "C", "status": "synthetic"}, {"ref": "D", "status": "unknown"}, {"ref": "E", "status": "stale"}]
        s1 = cdm.metric_slice({}, "obligation", base + extra, "POL")
        self.assertEqual((s0["numerator"], s0["denominator"]), (1, 2))
        self.assertEqual((s1["numerator"], s1["denominator"], s1["syntheticCount"], s1["unknownCount"], s1["staleCount"]),
                         (1, 2, 1, 1, 1))

    def test_only_unexecuted_has_no_rate(self):
        s = cdm.metric_slice({}, "obligation", [{"ref": "A", "status": "unknown"}], "POL")
        self.assertIsNone(cdm.rate(s))


class Wvr(unittest.TestCase):
    def test_d01(self):
        o = ORACLES["WVR-D01"]
        now = datetime.fromisoformat(o["input"]["now"].replace("Z", "+00:00"))
        exp = o["input"]["expiresAt"]
        self.assertEqual(effect(now=now, expires=exp)["state"] == "valid", o["expected"]["valid"])
        self.assertEqual(effect(now=now - timedelta(seconds=1), expires=exp)["state"], "valid")
        self.assertEqual(jeval([jwaiver()], now="2026-12-31T00:00:00Z")["rows"][0]["status"], "expired")
        self.assertEqual(jeval([jwaiver()], now="2026-12-30T23:59:59Z")["rows"][0]["status"], "effective")

    def test_d02(self):
        self.assertEqual(effect(profile="Q")["state"], "scope_mismatch:profileId")
        self.assertEqual(jeval([jwaiver()], profile="Q")["rows"][0]["status"], "profile_mismatch")
        self.assertEqual(effect()["state"], "valid")

    def test_d03(self):
        self.assertEqual(effect(subject_digest=D2)["state"], "reapproval_required")
        r = jeval([jwaiver()], digests={"OB1": D2})
        self.assertEqual((r["rows"][0]["status"], r["after"], r["restoredIds"]), ("stale", 2, ["OB1"]))
        self.assertEqual(jeval([jwaiver()])["rows"][0]["status"], "effective")

    def test_d04(self):
        self.assertEqual(effect(category="known_defect")["effect"], "risk_accepted")
        r = jeval([jwaiver(extensions=dict(risk=dict(category="known_defect")))])
        self.assertEqual((r["after"], r["rows"][0]["riskAccepted"], r["rows"][0]["excludes"]), (2, True, False))

    def test_d05(self):
        self.assertNotEqual(effect(category="tool_limitation")["effect"], "exclude_from_denominator")
        r = jeval([jwaiver(extensions=dict(risk=dict(category="tool_limitation")))])
        self.assertEqual(r["after"], 2)
        self.assertEqual(jeval([jwaiver()])["after"], 1)

    def test_d06(self):
        self.assertEqual(effect(approved=False)["effect"], "none")
        self.assertEqual(jeval([jwaiver(lifecycle="reviewed")])["after"], 2)
        self.assertEqual(jeval([jwaiver()])["after"], 1)


if __name__ == "__main__":
    unittest.main()
