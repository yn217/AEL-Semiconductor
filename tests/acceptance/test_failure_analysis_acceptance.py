"""docs/62 acceptance (V62-AT-01..05, DBG-D01..D06). Expected values are hand-written from the spec text,
not copied from implementation output. Unimplemented features fail; nothing is skipped."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import failure_analysis as fa
import failure_analysis_model as fm

SESSION = dict(snapshotId="S1", profileId="P", runId="R1")
RUN = dict(runId="R1", snapshotId="S1", profileId="P", freshness="current", provenance="tool")
# fixture: read pointer mismatch observed at t=50, scoreboard FAIL reported later at t=100
SB = dict(status="fail", checkpointRef="CP-SB", instanceRef="top.sb", eventTime=100, expected=5, actual=4,
          logAnchorRefs=["L1"], waveRefs=["W1"])
PTR = dict(runId="R1", snapshotId="S1", profileId="P", checkpointRef="CP-PTR", instanceRef="top.ptr", eventTime=50)
OTHER_RUN = dict(runId="R2", checkpointRef="CP-X", instanceRef="top.ptr", eventTime=10)
GRAPH = {"top.sb": ["top.ptr"]}
WAVE, LOG = {"W1": {100: 4}}, {"L1": {100: 4}}


def run(row=SB, events=(PTR,), wave=WAVE, log=LOG, session=SESSION, run_=RUN, graph=GRAPH):
    return fa.analyze(session, run_, row, list(events), graph, wave, log)


def hyps(result):
    return [c["hypothesis"] for c in result["candidates"]]


class AcceptanceTest(unittest.TestCase):
    # --- DBG-D01 / V62-AT-01
    def test_d01_both_kept(self):
        r = run()
        self.assertEqual(r["state"], "analyzed")
        self.assertEqual(r["failure"]["checkpointRef"], "CP-SB")
        self.assertEqual([(m["checkpointRef"], m["relation"]) for m in r["mismatches"]], [("CP-PTR", "before")])
        up = [c for c in r["candidates"] if c["hypothesis"] == "upstream_mismatch"]
        self.assertEqual(len(up), 1)
        self.assertEqual(up[0]["observedMismatchRefs"], ["CP-PTR"])
        self.assertEqual(up[0]["failureRef"], "CP-SB")

    def test_d01_fault_pointer_mismatch_absent(self):
        r = run(events=())
        self.assertEqual(r["mismatches"], [])
        self.assertNotIn("upstream_mismatch", hyps(r))
        self.assertEqual(r["failure"]["checkpointRef"], "CP-SB")

    # --- DBG-D02
    def test_d02_earlier_not_confirmed(self):
        r = run()
        self.assertTrue(r["candidates"])
        for c in r["candidates"]:
            self.assertEqual(c["reviewState"], "candidate")
            self.assertEqual(fm.candidate_display_state(dict(c)), "unconfirmed")

    def test_d02_fault_later_mismatch_has_counter_evidence(self):
        late = dict(PTR, eventTime=200)
        c = [x for x in run(events=(late,))["candidates"] if x["hypothesis"] == "upstream_mismatch"][0]
        self.assertIn("mismatch_not_earlier:after", c["counterEvidenceRefs"])
        self.assertEqual(c["reviewState"], "candidate")

    # --- DBG-D03 / V62-AT-02 (missing)
    def test_d03_missing_log_is_missing_evidence(self):
        r = run(log=None)
        self.assertIn("log", r["verification"]["missingEvidence"])
        for c in r["candidates"]:
            self.assertIn("log", c["missingEvidenceRefs"])
            self.assertEqual(c["reviewState"], "candidate")

    def test_d03_fault_present_log_not_missing(self):
        self.assertEqual(run()["verification"]["missingEvidence"], [])

    # --- V62-AT-02: missing / mismatch / unknown are distinct
    def test_at02_three_states_distinct(self):
        missing = fa.verify_values(fa.restore_failure(SB, "R1"), WAVE, None)
        mismatch = fa.verify_values(fa.restore_failure(SB, "R1"), {"W1": {100: 3}}, LOG)
        unknown = fa.verify_values(fa.restore_failure(dict(SB, eventTime=None), "R1"), WAVE, LOG)
        self.assertIn("log", missing["missingEvidence"])
        self.assertIn("differs", [c["result"] for c in mismatch["checks"]])
        self.assertEqual(mismatch["missingEvidence"], [])
        self.assertEqual({c["result"] for c in unknown["checks"]}, {"unknown"})

    def test_at02_unavailable_vs_zero(self):
        ev = dict(runId="R1", checkpointRef="C", instanceRef="i", expected=dict(state="unavailable"),
                  actual=dict(state="known", value=0), logAnchorRefs=[], waveRefs=[], classification="unknown")
        self.assertEqual(fm.check_failure_event(ev), [])
        self.assertTrue(fm.check_failure_event(dict(ev, expected=dict(state="unavailable", value=0))))
        self.assertEqual(fm.event_time_state(ev), "unknown")
        self.assertEqual(fm.event_time_state(dict(ev, eventTime=0)), "known")

    # --- DBG-D04 / V62-AT-04
    def test_d04_other_run_excluded(self):
        r = run(events=(PTR, OTHER_RUN))
        self.assertEqual([m["checkpointRef"] for m in r["mismatches"]], ["CP-PTR"])

    def test_d04_fault_cross_run_session_rejected(self):
        ev = dict(id="F1", runId="R2")
        session = dict(id="D", snapshotId="S1", profileId="P", runId="R1", selectedFailureRef="F1",
                       investigationHistory=[])
        self.assertIn("selectedFailureRef belongs to a different run", fm.check_session_consistency(session, [ev]))
        self.assertEqual(fm.check_session_consistency(session, [dict(ev, runId="R1")]), [])

    def test_at04_snapshot_profile_not_mixed(self):
        for change in (dict(snapshotId="S0"), dict(profileId="Q"), dict(runId="R2")):
            r = run(run_=dict(RUN, **change))
            self.assertEqual(r["state"], "blocked")
            self.assertEqual(r["candidates"], [])
        self.assertEqual(run()["state"], "analyzed")

    # --- DBG-D05
    def test_d05_checker_error_candidate_kept(self):
        self.assertIn("checker_error", hyps(run()))
        self.assertIn("checker_error", hyps(run(events=())))

    def test_d05_fault_checker_class_needs_human(self):
        c = [x for x in run()["candidates"] if x["hypothesis"] == "checker_error"][0]
        self.assertEqual(c["reviewState"], "candidate")
        with self.assertRaises(ValueError):
            fa.classify(c, "verification_env", "")
        done = fa.classify(c, "verification_env", "yn217")
        self.assertEqual((c["reviewState"], done["reviewState"]), ("candidate", "human_classified"))

    # --- DBG-D06: original FAIL survives later PASS
    def test_d06_classify_does_not_erase_fail(self):
        r = run()
        before = deepcopy(r["failure"])
        fa.classify(r["failure"], "rtl", "yn217")
        self.assertEqual(r["failure"], before)

    def test_d06_fix_run_pass_keeps_original_fail(self):
        fn = getattr(fa, "record_rerun", None)
        self.assertIsNotNone(fn, "history API for fixed-run PASS (docs/62 9.3) is not implemented")
        history = fn([run()["failure"]], dict(runId="R3", status="pass", checkpointRef="CP-SB"))
        self.assertIn("R1", [h["runId"] for h in history])
        self.assertIn("R3", [h["runId"] for h in history])

    def test_d06_fault_rerun_history_rejects_reuse_and_incomplete(self):
        original = run()["failure"]
        with self.assertRaises(ValueError):
            fa.record_rerun([original], dict(runId="R1", status="pass"))
        with self.assertRaises(ValueError):
            fa.record_rerun([original], dict(runId="R3"))
        history = fa.record_rerun([original], dict(runId="R3", status="pass"))
        self.assertEqual(history[0], original)
        self.assertEqual(history[1]["status"], "pass")

    def test_d02_fault_approved_with_missing_evidence_not_confirmed(self):
        c = dict([x for x in run(log=None)["candidates"] if x["hypothesis"] == "upstream_mismatch"][0])
        c["reviewState"] = "approved"
        self.assertNotEqual(fa.candidate_state(c), "confirmed")

    # --- V62-AT-03: bidirectional navigation
    def test_at03_bidirectional_links(self):
        fn = getattr(fa, "navigation_links", None)
        self.assertIsNotNone(fn, "source/code/evidence bidirectional navigation is not implemented")
        links = fn(run()["failure"])
        self.assertTrue(links.get("forward") and links.get("backward"))

    def test_at03_fault_unknown_refs_not_linked(self):
        links = fa.navigation_links(fa.restore_failure(dict(SB, instanceRef=None, logAnchorRefs=[], waveRefs=[]), "R1"))
        self.assertEqual([l["kind"] for l in links["forward"]], ["checkpoint"])
        links = fa.navigation_links(run()["failure"])
        self.assertEqual({(l["kind"], l["ref"]) for l in links["forward"]},
                         {(l["kind"], l["ref"]) for l in links["backward"]})
        self.assertIn(("log", "L1"), {(l["kind"], l["ref"]) for l in links["forward"]})

    def test_at03_view_carries_links_for_reported_fail(self):
        fail = dict(SB, id="F1", runId="R1", snapshotId="S1", profileId="P", provenance="tool")
        view = fa.build_view(dict(SESSION, id="D1"), [fail], [], [])
        links = view["reportedFailures"][0]["navigation"]
        self.assertIn(("log", "L1"), {(l["kind"], l["ref"]) for l in links["forward"]})
        self.assertEqual(links["backward"][0]["failure"], dict(runId="R1", checkpointRef="CP-SB"))

    def test_at03_fault_prior_run_history_has_no_links(self):
        prior = dict(SB, id="F0", runId="R0", snapshotId="S1", profileId="P", provenance="tool")
        fail = dict(SB, id="F1", runId="R1", snapshotId="S1", profileId="P", provenance="tool")
        view = fa.build_view(dict(SESSION, id="D1"), [prior, fail], [], [])
        self.assertEqual(len(view["priorRunFailures"]), 1)
        self.assertNotIn("navigation", view["priorRunFailures"][0])

    # 未実装: 原文・コードのanchor契約が未確定(docs/19/89)のため、FAILから原文・コードへの経路はない
    @unittest.expectedFailure
    def test_at03_source_and_code_navigation_not_implemented(self):
        fail = dict(SB, sourceAnchorRefs=["SRC-1"], codeRefs=["rtl/top.sv:10"])
        links = fa.navigation_links(fa.restore_failure(fail, "R1"))
        self.assertEqual({l["kind"] for l in links["forward"]} & {"source", "code"}, {"source", "code"})
        self.assertEqual({l["kind"] for l in links["backward"]} & {"source", "code"}, {"source", "code"})

    # --- V62-AT-05: not_run / DEMO excluded
    def test_at05_synthetic_blocked(self):
        for prov in ("synthetic", "demo"):
            r = run(run_=dict(RUN, provenance=prov))
            self.assertEqual(r["state"], "blocked", prov)
        self.assertEqual(run(run_=dict(RUN, provenance="tool"))["state"], "analyzed")

    def test_at05_not_run_freshness_blocked(self):
        self.assertEqual(run(run_=dict(RUN, freshness="not_run"))["state"], "blocked")


if __name__ == "__main__":
    unittest.main()
