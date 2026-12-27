import unittest

import coherency_view

SNAP, PROF = "s" * 64, "p1"
OBS = dict(id="O1", kind="LitmusObservation", litmusRef="LIT-1", outcome=dict(r1=1), snapshotId=SNAP, profileId=PROF)
LIT = dict(id="LIT-1", kind="Litmus", allowedOutcomes=[dict(r1=1)], forbiddenOutcomes=[dict(r1=0)],
           snapshotId=SNAP, profileId=PROF, barriers=[])


class LitmusExpectationTest(unittest.TestCase):
    def test_allowed_outcome_passes_and_forbidden_fails(self):
        allowed = coherency_view.litmus_results(LIT, [OBS], SNAP, PROF)
        forbidden = coherency_view.litmus_results(LIT, [dict(OBS, outcome=dict(r1=0))], SNAP, PROF)
        self.assertEqual(allowed[0]["status"], "pass")
        self.assertEqual(forbidden[0]["status"], "fail")

    def test_unlisted_outcome_is_unknown(self):
        rows = coherency_view.litmus_results(LIT, [dict(OBS, outcome=dict(r1=2))], SNAP, PROF)
        self.assertEqual(rows[0]["status"], "unknown")
        self.assertEqual(rows[0]["reason"], "outcome_not_listed")

    def test_other_snapshot_is_unknown(self):
        rows = coherency_view.litmus_results(LIT, [dict(OBS, snapshotId="x")], SNAP, PROF)
        self.assertEqual(rows[0]["reason"], "stale_snapshot_or_profile")


if __name__ == "__main__":
    unittest.main()
