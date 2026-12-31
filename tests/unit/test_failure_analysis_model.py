import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import failure_analysis_model as fa


def event(**kw):
    base = dict(runId="RUN-1", checkpointRef="CP-1", instanceRef="top.dut",
                expected=dict(state="known", value=0), actual=dict(state="known", value=1),
                logAnchorRefs=["LOG-1"], waveRefs=[], classification="unknown")
    base.update(kw)
    return base


def candidate(**kw):
    base = dict(failureRef="FE-1", upstreamRefs=["FE-0"], dependencyPaths=["a->b"],
                observedMismatchRefs=["FE-0"], hypothesis="h", counterEvidenceRefs=[],
                missingEvidenceRefs=[], reviewState="unreviewed")
    base.update(kw)
    return base


def session(**kw):
    base = dict(id="DS-1", snapshotId="S", profileId="default", runId="RUN-1",
                selectedFailureRef="FE-1", investigationHistory=[])
    base.update(kw)
    return base


class FailureAnalysisModelTest(unittest.TestCase):
    def test_valid_records(self):
        self.assertEqual(fa.check_failure_event(event()), [])
        self.assertEqual(fa.check_failure_event(event(eventTime=0)), [])
        self.assertEqual(fa.check_causal_candidate(candidate()), [])
        self.assertEqual(fa.check_debug_session(session()), [])

    def test_missing_event_time_is_unknown_not_zero(self):
        self.assertEqual(fa.event_time_state(event()), "unknown")
        self.assertEqual(fa.event_time_state(event(eventTime=0)), "known")

    def test_unavailable_differs_from_zero(self):
        self.assertEqual(fa.check_failure_event(event(actual=dict(state="unavailable"))), [])
        self.assertTrue(fa.check_failure_event(event(actual=dict(state="unavailable", value=0))))
        self.assertTrue(fa.check_failure_event(event(actual=dict(state="known"))))
        self.assertTrue(fa.check_failure_event(event(actual=dict(state="known", value=None))))
        self.assertTrue(fa.check_failure_event(event(actual=0)))

    def test_event_errors(self):
        e = event()
        del e["runId"]
        self.assertIn("missing runId", fa.check_failure_event(e))
        self.assertTrue(fa.check_failure_event(event(eventTime=-1)))
        self.assertTrue(fa.check_failure_event(event(eventTime=True)))
        self.assertTrue(fa.check_failure_event(event(classification="guess")))
        self.assertTrue(fa.check_failure_event(event(logAnchorRefs="LOG-1")))
        self.assertTrue(fa.check_failure_event(event(extra=1)))
        self.assertTrue(fa.check_failure_event([]))

    def test_candidate_not_confirmed_without_review_or_with_missing_evidence(self):
        self.assertEqual(fa.candidate_display_state(candidate()), "unconfirmed")
        self.assertEqual(fa.candidate_display_state(candidate(reviewState="approved")), "confirmed")
        bad = candidate(reviewState="approved", missingEvidenceRefs=["LOG-X"])
        self.assertEqual(fa.candidate_display_state(bad), "invalid")
        self.assertEqual(fa.candidate_display_state(candidate(reviewState="approved", observedMismatchRefs=[])), "invalid")
        self.assertEqual(fa.candidate_display_state(candidate(upstreamRefs=["FE-0"], hypothesis="")), "invalid")

    def test_session_cross_run_and_missing_refs(self):
        events = [dict(event(), id="FE-1")]
        self.assertEqual(fa.check_session_consistency(session(), events, [candidate()]), [])
        self.assertTrue(fa.check_session_consistency(session(runId="RUN-2"), events))
        self.assertTrue(fa.check_session_consistency(session(selectedFailureRef="FE-9"), events))
        self.assertTrue(fa.check_session_consistency(session(), events, [candidate(failureRef="FE-9")]))
        self.assertTrue(fa.check_session_consistency(session(profileId=""), events))

    def test_session_snapshot_and_profile_mismatch(self):
        events = [dict(event(), id="FE-1")]
        same = dict(snapshotId="S", profileId="default")
        self.assertEqual(fa.check_session_consistency(session(), [dict(events[0], **same)], [candidate(**same)]), [])
        self.assertEqual(fa.check_session_consistency(session(), events, [candidate()]), [])
        for key, other in (("snapshotId", "S2"), ("profileId", "other")):
            self.assertIn(f"candidate {key} differs from session",
                          fa.check_session_consistency(session(), events, [candidate(**{key: other})]))
            self.assertIn(f"selectedFailureRef {key} differs from session",
                          fa.check_session_consistency(session(), [dict(events[0], **{key: other})]))
            self.assertIn(f"candidate failure event {key} differs from session",
                          fa.check_session_consistency(session(), [dict(events[0], **{key: other})], [candidate()]))
        self.assertTrue(fa.check_session_consistency(session(snapshotId=""), events))

    def test_schema_matches_field_lists(self):
        defs = json.loads((ROOT / "contracts" / "schemas" / "failure-analysis-candidate.schema.json").read_text(encoding="utf-8"))["$defs"]
        for name, spec in (("FailureEvent", fa.FAILURE_EVENT), ("CausalCandidate", fa.CAUSAL_CANDIDATE),
                           ("DebugSession", fa.DEBUG_SESSION)):
            self.assertEqual(set(defs[name]["required"]), set(spec["required"]))
            self.assertEqual(set(defs[name]["properties"]), set(spec["required"]) | set(spec["optional"]))
        self.assertEqual(set(defs["FailureEvent"]["properties"]["classification"]["enum"]), set(fa.CLASSIFICATIONS))


if __name__ == "__main__":
    unittest.main()
