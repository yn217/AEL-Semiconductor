import unittest

from candidate_conflict import Candidate, ConflictHold


def cand(i, digest, version="v1", target="T"):
    return Candidate(i, target, version, digest, "agent-" + i, ("ev-" + i,))


class CandidateConflictTests(unittest.TestCase):
    def setUp(self):
        self.hold = ConflictHold()
        self.hold.open_target("T", "v1")

    def test_compatible_control_no_hold(self):
        self.assertFalse(self.hold.submit(cand("A", "d1"))["hold"])
        r = self.hold.submit(cand("B", "d1"))
        self.assertEqual((r["classification"], r["hold"]), ("compatible", False))
        self.assertFalse(self.hold.report("T")["needsHuman"])

    def test_incompatible_and_stale_are_held_and_distinguished(self):
        self.hold.submit(cand("A", "d1"))
        self.assertEqual(self.hold.submit(cand("B", "d2"))["classification"], "conflict_candidate")
        self.assertEqual(self.hold.submit(cand("C", "d1", "v0"))["classification"], "stale")
        rep = self.hold.report("T")
        self.assertEqual(rep["heldForHuman"], ["A", "B", "C"])
        self.assertTrue(rep["needsHuman"])
        self.assertEqual(rep["first"], "A")

    def test_late_result_does_not_overwrite_approval_or_first(self):
        self.hold.submit(cand("A", "d1"))
        self.hold.approve("T", "A", human=True)
        self.hold.submit(cand("B", "d2"))
        rep = self.hold.report("T")
        self.assertEqual((rep["first"], rep["approved"]), ("A", "A"))
        self.assertTrue(rep["needsHuman"])
        self.assertEqual(rep["heldForHuman"], ["A", "B"])
        self.assertEqual(rep["candidates"]["A"]["evidence"], ["ev-A"])
        self.assertEqual(rep["candidates"]["B"]["evidence"], ["ev-B"])
        with self.assertRaises(ValueError):
            self.hold.approve("T", "B", human=True)

    def test_abnormal_inputs(self):
        self.hold.submit(cand("A", "d1"))
        self.hold.submit(cand("B", "d2"))
        with self.assertRaises(PermissionError):
            self.hold.approve("T", "A", human=False)
        with self.assertRaises(ValueError):
            self.hold.approve("T", "B", human=True)
        with self.assertRaises(ValueError):
            self.hold.submit(cand("A", "d1"))
        with self.assertRaises(ValueError):
            self.hold.submit(cand("Z", "d1", target="NOPE"))
        with self.assertRaises(PermissionError):
            self.hold.approve("T", "A", human="yes")
        with self.assertRaises(ValueError):
            self.hold.submit(Candidate("M", "T", "v1", "d1", "agent", (["mutable"],)))


if __name__ == "__main__":
    unittest.main()

class InvalidCandidateIdentityTest(unittest.TestCase):
    def test_missing_digest_cannot_become_first_candidate(self):
        from sael.review.candidate_conflict import Candidate, ConflictHold
        ledger = ConflictHold()
        ledger.open_target("T", "v1")
        with self.assertRaises(ValueError):
            ledger.submit(Candidate("C", "T", "v1", "", "agent"))
        self.assertIsNone(ledger.report("T")["first"])
