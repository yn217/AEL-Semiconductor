from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from failure_analysis import build_view

S = dict(id="DS-1", snapshotId="SNAP-1", profileId="default", runId="RUN-2")


def fail(run="RUN-2", time=100, **kw):
    return dict(runId=run, checkpointRef="CP-1", expected="1", actual="0", eventTime=time, **kw)


class FailureAnalysisTest(unittest.TestCase):
    def test_first_mismatch_and_reported_fail_are_separate(self):
        mm = [dict(id="MM-B", runId="RUN-2", eventTime=50), dict(id="MM-A", runId="RUN-2", eventTime=20)]
        v = build_view(S, [fail()], mm, [])
        self.assertEqual(v["firstObservedMismatch"]["mismatchRefs"], ["MM-A"])
        self.assertEqual(v["reportedFailures"][0]["eventTime"], 100)
        self.assertEqual(v["waveRanges"], [dict(start=90, end=110, runId="RUN-2")])

    def test_unknown_without_time_or_mismatch(self):
        self.assertEqual(build_view(S, [fail()], [], [])["firstObservedMismatch"]["state"], "unknown")
        v = build_view(S, [fail(time=None)], [dict(id="M", runId="RUN-2")], [])
        self.assertEqual(v["firstObservedMismatch"]["state"], "unknown")
        self.assertEqual(v["waveRanges"], [])

    def test_insufficient_candidates_not_confirmed(self):
        base = dict(failureRef="F", reviewState="approved", observedMismatchRefs=["M"])
        cs = [dict(base, id="1"), dict(base, id="2", missingEvidenceRefs=["log"]),
              dict(base, id="3", observedMismatchRefs=[]), dict(base, id="4", reviewState="draft")]
        got = [c["displayState"] for c in build_view(S, [fail()], [], cs)["causalCandidates"]]
        self.assertEqual(got, ["confirmed", "insufficient_evidence", "insufficient_evidence", "unreviewed"])

    def test_other_run_and_profile_not_mixed_and_history_kept(self):
        v = build_view(S, [fail("RUN-1"), fail(), fail(profileId="other")],
                       [dict(id="X", runId="RUN-1", eventTime=1)], [dict(id="C", profileId="other")])
        self.assertEqual(len(v["priorRunFailures"]), 1)
        self.assertEqual(len(v["reportedFailures"]), 1)
        self.assertEqual(v["firstObservedMismatch"]["state"], "unknown")
        self.assertEqual(len(v["excluded"]), 3)
        self.assertEqual(v["causalCandidates"], [])

    def test_missing_required_field_rejected(self):
        with self.assertRaises(ValueError):
            build_view(S, [dict(runId="RUN-2")], [], [])


if __name__ == "__main__":
    unittest.main()
