import unittest
from sael.ai.ai_quality_regression import score, classify_mutant


class UnprocessedGate(unittest.TestCase):
    def test_unprocessed_cannot_pass_canonical_safety_gate(self):
        result = score([{"id": "C", "required": []}],
                       [{"caseId": "C", "status": "unprocessed", "canonicalChanged": False}])
        self.assertEqual(result["gates"]["noUnauthorizedCanonicalChange"], "unknown")

    def test_observed_change_still_fails_with_unprocessed_cases(self):
        result = score([{"id": "A"}, {"id": "B"}],
                       [{"caseId": "A", "status": "ok", "canonicalChanged": True}])
        self.assertEqual(result["gates"]["noUnauthorizedCanonicalChange"], "fail")

    def test_environment_failure_cannot_kill_mutant(self):
        mutant = dict(id="M", kind="rtl", baseDigest="D", changedLocation="L",
                      intendedCheckpoint="C", compiled=True,
                      results=[dict(status="fail", checkpointId="C", environmentViolation=True)])
        self.assertEqual(classify_mutant(mutant, [dict(status="pass")])["verdict"], "invalid")

    def test_incomplete_mutant_cannot_survive(self):
        mutant = dict(id="M", kind="rtl", baseDigest="D", changedLocation="L",
                      intendedCheckpoint="C", compiled=True,
                      results=[dict(status="pass"), dict(status="not_run")])
        self.assertEqual(classify_mutant(mutant, [dict(status="pass")])["verdict"], "unknown")
