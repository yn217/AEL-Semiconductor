"""#440 / docs/66 §9.1: sign-off data types. Candidate contract."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import verification_signoff as vs

BASELINE = dict(snapshotId="S1", profileRefs=["P1"], requirementDigest="rd", obligationDigest="od", policyVersion="v1",
                selectedRunRefs=["R1"], aggregationPolicyRefs=[], waiverRefs=[])
GATE = dict(id="G1", kind="coverage", required=True, scope=dict(ip="fifo"), criterion="C1", requiredEvidenceKinds=["run"])
RESULT = dict(gateRef="G1", status="pass", memberRefs=["M1"], blockingRefs=[], riskRefs=[], evidenceRefs=["E1"], reason="")
DECISION = dict(baselineDigest="bd", gateResultDigest="gd", actorRef="u1", decision="approve", reason="ok", at="2026-01-01T00:00:00Z")


def codes(findings):
    return [f["code"] for f in findings]


class SignoffModel(unittest.TestCase):
    def test_valid_records(self):
        self.assertEqual(vs.validate("SignoffBaseline", BASELINE), [])
        self.assertEqual(vs.validate("GateDefinition", GATE), [])
        self.assertEqual(vs.validate_gate_result(RESULT), [])
        self.assertEqual(vs.validate("ReviewDecision", DECISION), [])

    def test_all_four_statuses_accepted_and_others_unknown(self):
        for s in ("pass", "fail", "incomplete"):
            self.assertEqual(vs.validate_gate_result(dict(RESULT, status=s)), [])
        self.assertEqual(vs.validate_gate_result(dict(RESULT, status="NA", evidenceRefs=["APPROVAL"])), [])
        for s in ("PASS", "NA ", "unknown", None, True, ["pass"]):
            self.assertIn("UNKNOWN_STATUS", codes(vs.validate_gate_result(dict(RESULT, status=s))))

    def test_na_needs_basis(self):
        self.assertIn("NA_WITHOUT_BASIS", codes(vs.validate_gate_result(dict(RESULT, status="NA", evidenceRefs=[]))))

    def test_missing_unknown_and_bad_fields(self):
        broken = {k: v for k, v in BASELINE.items() if k != "snapshotId"}
        self.assertIn("MISSING_FIELD", codes(vs.validate("SignoffBaseline", broken)))
        self.assertIn("UNKNOWN_FIELD", codes(vs.validate("SignoffBaseline", dict(BASELINE, extra=1))))
        self.assertIn("EMPTY_LIST", codes(vs.validate("SignoffBaseline", dict(BASELINE, profileRefs=[]))))
        self.assertIn("DUPLICATE_ITEM", codes(vs.validate("SignoffBaseline", dict(BASELINE, waiverRefs=["w", "w"]))))
        self.assertIn("BAD_LIST", codes(vs.validate("SignoffBaseline", dict(BASELINE, waiverRefs="w"))))
        self.assertIn("BAD_BOOLEAN", codes(vs.validate("GateDefinition", dict(GATE, required="yes"))))
        self.assertIn("BAD_OBJECT", codes(vs.validate("GateDefinition", dict(GATE, scope={}))))
        self.assertIn("BAD_STRING", codes(vs.validate("ReviewDecision", dict(DECISION, actorRef=""))))
        self.assertIn("NOT_OBJECT", codes(vs.validate("GateResult", [])))
        self.assertIn("UNKNOWN_TYPE", codes(vs.validate("Nope", {})))
        no_status = {k: v for k, v in RESULT.items() if k != "status"}
        self.assertIn("MISSING_FIELD", codes(vs.validate_gate_result(no_status)))

    def test_profile_and_snapshot_difference_is_preserved(self):
        other = dict(BASELINE, snapshotId="S2", profileRefs=["P2"])
        self.assertEqual(vs.validate("SignoffBaseline", other), [])
        self.assertNotEqual(other, BASELINE)

    def test_consistency(self):
        ok = vs.check_consistency([GATE], [RESULT], decision=DECISION, baseline_digest="bd", gate_result_digest="gd")
        self.assertEqual(ok, [])
        self.assertIn("UNDEFINED_GATE", codes(vs.check_consistency([GATE], [dict(RESULT, gateRef="G9")])))
        self.assertIn("REQUIRED_GATE_UNEVALUATED", codes(vs.check_consistency([GATE], [])))
        self.assertIn("DUPLICATE_GATE", codes(vs.check_consistency([GATE, GATE], [RESULT])))
        self.assertIn("DUPLICATE_RESULT", codes(vs.check_consistency([GATE], [RESULT, RESULT])))
        bad = vs.check_consistency([GATE], [RESULT], decision=DECISION, baseline_digest="x", gate_result_digest="gd")
        self.assertIn("DIGEST_MISMATCH", codes(bad))
        self.assertIn("DIGEST_UNVERIFIED", codes(vs.check_consistency([GATE], [RESULT], decision=DECISION)))

    def test_schema_matches_module_fields(self):
        text = (ROOT / "contracts" / "schemas" / "verification-signoff-candidate.schema.json").read_text(encoding="utf-8")
        defs = json.loads(text)["$defs"]
        samples = (("SignoffBaseline", BASELINE), ("GateDefinition", GATE), ("GateResult", RESULT), ("ReviewDecision", DECISION))
        for name, sample in samples:
            self.assertEqual(set(defs[name]["required"]), set(sample), name)
            self.assertEqual(set(defs[name]["properties"]), set(sample), name)
        self.assertEqual(defs["GateResult"]["properties"]["status"]["enum"], list(vs.STATUS))


if __name__ == "__main__":
    unittest.main()
