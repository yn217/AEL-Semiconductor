"""#331 bounded arbitration review against explicit candidate policy."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.arbitration_cycle_review import review_cycle

POLICY = dict(snapshot="S1", profile="P1", convention="exclusive-wrap", updateEvent="accept",
              wrapDeclared=True, holdRequired=True, ownerGoneRule="release",
              anchors=dict(selection=["A-rr"], pointer=["A-update"]))
SAMPLE = dict(snapshot="S1", profile="P1", requests=[True, True, True], permits=[True, True, True],
              pointerPre=2, pointerPost=1, previousGrant=None, grant=0, accepted=True, completed=False)


class CycleReviewTests(unittest.TestCase):
    def test_rr_wrap_and_acceptance_use_explicit_policy(self):
        sample = dict(SAMPLE, pointerPost=1)
        result = review_cycle(POLICY, sample)
        self.assertEqual(result["checks"]["selection"]["winner"], 0)
        self.assertEqual(result["checks"]["pointer"]["pointer"], 1)
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(result["findings"], [])

    def test_stall_keeps_grant_and_pointer_until_acceptance(self):
        sample = dict(SAMPLE, previousGrant=1, grant=1, accepted=False, pointerPost=2,
                      higherPriorityArrives=True)
        result = review_cycle(POLICY, sample)
        self.assertEqual(result["checks"]["grant"], "presented_not_accepted")
        self.assertEqual(result["checks"]["stall"], "hold")
        self.assertEqual(result["checks"]["pointer"], dict(status="held", pointer=2))
        bad = review_cycle(POLICY, dict(sample, grant=0, pointerPost=0))
        self.assertEqual([f["rule"] for f in bad["findings"]], ["selection", "pointer"])
        self.assertEqual(bad["findings"][0]["sourceAnchors"], ["A-rr"])

    def test_permit_and_unknown_are_not_inferred(self):
        sample = dict(SAMPLE, permits=[False, True, True], grant=1, pointerPost=2)
        self.assertEqual(review_cycle(POLICY, sample)["checks"]["selection"]["winner"], 1)
        sample["permits"][0] = None
        result = review_cycle(POLICY, sample)
        self.assertEqual(result["checks"]["selection"]["status"], "unknown")
        self.assertEqual(result["status"], "unknown")
        result = review_cycle(dict(POLICY, convention=None), SAMPLE)
        self.assertEqual(result["status"], "unknown")

    def test_complete_event_uses_owner_and_wrap_must_be_declared(self):
        policy = dict(POLICY, updateEvent="complete", wrapDeclared=False)
        sample = dict(SAMPLE, completed=True, completedOwner=2, pointerPost=0)
        result = review_cycle(policy, sample)
        self.assertEqual(result["checks"]["pointer"]["status"], "unknown")
        result = review_cycle(dict(policy, wrapDeclared=True), sample)
        self.assertEqual(result["checks"]["pointer"]["pointer"], 0)

    def test_lock_owner_loss_and_finite_scope(self):
        sample = dict(SAMPLE, locked=True, lockStart=False, lockEnd=False, ownerPresent=False)
        self.assertEqual(review_cycle(POLICY, sample)["checks"]["lock"]["status"], "released")
        result = review_cycle(dict(POLICY, ownerGoneRule=None), sample)
        self.assertEqual(result["checks"]["lock"]["status"], "unknown")
        self.assertEqual(result["status"], "unknown")
        locked = dict(sample, ownerPresent=True, lockOwner=1, grant=1, pointerPost=2)
        result = review_cycle(POLICY, locked)
        self.assertEqual(result["checks"]["selection"]["winner"], 1)
        self.assertEqual(result["checks"]["lock"]["status"], "locked")

    def test_scope_and_invalid_vectors(self):
        for field, value in (("snapshot", "S2"), ("profile", "P2")):
            self.assertEqual(review_cycle(POLICY, dict(SAMPLE, **{field: value}))["status"], "stale")
        self.assertEqual(review_cycle(POLICY, dict(SAMPLE, snapshot=None))["status"], "unknown")
        with self.assertRaises(ValueError):
            review_cycle(POLICY, dict(SAMPLE, permits=[True]))
        with self.assertRaises(ValueError):
            review_cycle(POLICY, dict(SAMPLE, grant=3))
