import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_verification_generation import validate_candidate, validate_request

REQUEST = {
    "targetKey": {"obligationId": "OBL-1", "profileId": "default-32x8", "caseId": "CASE-1",
                  "expectationId": "EXP-1", "viewpointVersion": "v1"},
    "requirementRefs": ["REQ-1"], "obligationRefs": ["OBL-1"], "caseRef": "CASE-1",
    "expectationRefs": ["EXP-1"], "approvedSpecAnchors": ["ANC-1"], "contextManifestRef": "CTX-1",
    "existingPatternRefs": [], "methodCandidates": ["simulation"],
}
CANDIDATE = {
    "title": "full write rejected", "kind": "VerificationPattern", "requirements": ["REQ-1"],
    "viewpoints": ["BND"], "profiles": ["default-32x8"], "method": "simulation",
    "preconditions": [{"id": "PRE-1", "text": "FIFO full"}],
    "stimulus": [{"id": "STM-1", "event": "wr_en", "repeat": 1, "action": "write while full"}],
    "expected": [{"id": "CHK-1", "stimulusRef": "STM-1", "timing": "same cycle", "expected": "count unchanged",
                  "observables": ["count"], "obligationRefs": ["OBL-1"]}],
    "observables": ["count"], "obligationRefs": ["OBL-1"], "limitations": [],
    "sourceAnchorRefs": ["ANC-1"], "expectedOrigin": "approved_spec",
    "detectionRationale": "detects overflow that increments count",
}


def mutated(base, **changes):
    value = copy.deepcopy(base)
    for key, new in changes.items():
        if new is None:
            value.pop(key, None)
        else:
            value[key] = new
    return value


class GenerationModelTests(unittest.TestCase):
    def status(self, candidate, request=REQUEST):
        return validate_candidate(candidate, request)

    def test_valid_request_and_candidate(self):
        self.assertEqual(validate_request(REQUEST), [])
        self.assertEqual(self.status(CANDIDATE), {"problems": [], "status": "candidate"})

    def test_request_without_case_is_valid(self):
        key = {k: v for k, v in REQUEST["targetKey"].items() if k not in ("caseId", "expectationId")}
        self.assertEqual(validate_request(mutated(REQUEST, targetKey=key, caseRef=None)), [])

    def test_request_rejections(self):
        for name in ("requirementRefs", "contextManifestRef", "methodCandidates", "approvedSpecAnchors"):
            self.assertTrue(validate_request(mutated(REQUEST, **{name: None})), name)
        self.assertTrue(validate_request(mutated(REQUEST, methodCandidates=[])))
        self.assertTrue(validate_request(mutated(REQUEST, extra=1)))
        self.assertTrue(validate_request(mutated(REQUEST, caseRef="CASE-2")))
        self.assertTrue(validate_request(mutated(REQUEST, obligationRefs=["OBL-2"])))
        self.assertTrue(validate_request(mutated(REQUEST, expectationRefs=[])))

    def test_required_pattern_fields(self):
        for name in ("preconditions", "stimulus", "expected", "observables", "obligationRefs",
                     "profiles", "method", "limitations", "sourceAnchorRefs", "expectedOrigin",
                     "detectionRationale"):
            self.assertEqual(self.status(mutated(CANDIDATE, **{name: None}))["status"], "rejected", name)

    def test_stimulus_only_pattern_rejected(self):
        self.assertEqual(self.status(mutated(CANDIDATE, expected=[]))["status"], "rejected")

    def test_tbd_is_never_executable(self):
        tbd = mutated(CANDIDATE, expectedOrigin="TBD", expected=[], limitations=["期待値は仕様未決"])
        self.assertEqual(self.status(tbd), {"problems": [], "status": "not_executable"})
        invented = mutated(tbd, expected=CANDIDATE["expected"])
        self.assertEqual(self.status(invented)["status"], "rejected")
        self.assertEqual(self.status(mutated(tbd, limitations=[]))["status"], "rejected")

    def test_origin_and_anchor_rules(self):
        self.assertEqual(self.status(mutated(CANDIDATE, expectedOrigin="rtl"))["status"], "rejected")
        self.assertEqual(self.status(mutated(CANDIDATE, sourceAnchorRefs=[]))["status"], "rejected")
        self.assertEqual(self.status(mutated(CANDIDATE, sourceAnchorRefs=["ANC-9"]))["status"], "rejected")
        derived = mutated(CANDIDATE, expectedOrigin="derived_candidate", sourceAnchorRefs=[])
        self.assertEqual(self.status(derived)["status"], "candidate")

    def test_blank_rationale_rejected(self):
        self.assertEqual(self.status(mutated(CANDIDATE, detectionRationale=""))["status"], "rejected")

    def test_profile_method_and_reference_mismatch(self):
        self.assertEqual(self.status(mutated(CANDIDATE, profiles=["other"]))["status"], "rejected")
        self.assertEqual(self.status(mutated(CANDIDATE, method="formal"))["status"], "rejected")
        self.assertEqual(self.status(mutated(CANDIDATE, obligationRefs=["OBL-2"]))["status"], "rejected")
        bad = copy.deepcopy(CANDIDATE)
        bad["expected"][0]["stimulusRef"] = "STM-9"
        self.assertEqual(self.status(bad)["status"], "rejected")

    def test_invalid_request_rejects_candidate(self):
        self.assertEqual(self.status(CANDIDATE, mutated(REQUEST, caseRef="CASE-2"))["status"], "rejected")


if __name__ == "__main__":
    unittest.main()
