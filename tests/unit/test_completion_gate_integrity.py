import unittest

from completion_gate import evaluate_gate, set_digest


class CompletionGateIntegrityTest(unittest.TestCase):
    def test_non_applicability_cannot_bypass_integrity(self):
        base = dict(snapshotDigest="S", expected=["A"],
                    notApplicable=dict(basis="scope", approver=dict(kind="human", id="H")))
        for extra, reason in ((dict(sourceHashMismatch=True), "SOURCE_HASH_MISMATCH"),
                              (dict(expectedSetDigest=set_digest(["B"])), "EXPECTED_SET_TAMPERED")):
            result = evaluate_gate("GATE-002", {}, dict(base, **extra), "S", {}, "P")
            self.assertEqual(result["status"], "FAIL")
            self.assertTrue(result["hard"])
            self.assertIn(reason, result["reasonCodes"])
