from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import failure_analysis as fa

SESSION = dict(snapshotId="S1", profileId="P", runId="R1")
RUN = dict(runId="R1", snapshotId="S1", profileId="P", freshness="current", provenance="tool")
ROW = dict(status="fail", checkpointRef="CP-SB", instanceRef="top.sb", eventTime=100, expected=5, actual=4,
           logAnchorRefs=["L1"], waveRefs=["W1"])
EVENTS = [dict(runId="R1", checkpointRef="CP-PTR", instanceRef="top.ptr", eventTime=50),
          dict(runId="R2", checkpointRef="CP-X", instanceRef="top.ptr", eventTime=10),
          dict(runId="R1", checkpointRef="CP-LATE", instanceRef="top.late", eventTime=200)]
GRAPH = {"top.sb": ["top.ptr"], "top.ptr": ["top.sb"]}


class FailureAnalysisTest(unittest.TestCase):
    def test_freshness_blocks(self):
        for change, reason in ((dict(freshness="stale"), "run_stale"), (dict(snapshotId="S0"), "snapshot_mismatch"),
                               (dict(profileId="Q"), "profile_mismatch"), (dict(provenance="synthetic"), "synthetic_run"),
                               (dict(runId="R2"), "run_mismatch")):
            ok, reasons = fa.check_freshness(SESSION, dict(RUN, **change))
            self.assertFalse(ok)
            self.assertIn(reason, reasons)
        self.assertEqual(fa.analyze(SESSION, None, ROW, EVENTS, GRAPH)["state"], "blocked")
        self.assertTrue(fa.check_freshness(SESSION, RUN)[0])

    def test_restore_unknown_and_non_fail(self):
        f = fa.restore_failure(dict(status="fail", checkpointRef="C"), "R1")
        self.assertEqual((f["expected"], f["actual"], f["eventTime"]), ("unknown", "unknown", None))
        with self.assertRaises(ValueError):
            fa.restore_failure(dict(ROW, status="pass"), "R1")

    def test_same_run_only_and_relation(self):
        m = fa.prior_mismatches(fa.restore_failure(ROW, "R1"), EVENTS)
        self.assertEqual([(e["checkpointRef"], e["relation"]) for e in m], [("CP-PTR", "before"), ("CP-LATE", "after")])
        f = fa.restore_failure(dict(ROW, eventTime=None), "R1")
        self.assertEqual({e["relation"] for e in fa.prior_mismatches(f, EVENTS)}, {"unknown"})

    def test_upstream_cycle_safe(self):
        self.assertEqual(fa.upstream_paths(GRAPH, "top.sb"), {"top.ptr": ["top.sb", "top.ptr"]})
        self.assertEqual(fa.upstream_paths({}, "x"), {})

    def test_verify_missing_wave_is_missing_evidence(self):
        f = fa.restore_failure(ROW, "R1")
        v = fa.verify_values(f, None, {"L1": {100: 4}})
        self.assertIn("wave", v["missingEvidence"])
        v = fa.verify_values(f, {"W1": {100: 3}}, {"L1": {100: 4}})
        self.assertEqual([c["result"] for c in v["checks"]], ["differs", "match"])
        v = fa.verify_values(f, {"W1": {}}, {"L1": {100: 4}})
        self.assertIn("W1", v["missingEvidence"])

    def test_candidates_not_confirmed_and_checker_kept(self):
        r = fa.analyze(SESSION, RUN, ROW, EVENTS, GRAPH, {"W1": {100: 4}}, {"L1": {100: 4}})
        self.assertEqual(r["failure"]["checkpointRef"], "CP-SB")
        self.assertEqual(r["mismatches"][0]["checkpointRef"], "CP-PTR")
        self.assertTrue(all(c["reviewState"] == "candidate" for c in r["candidates"]))
        self.assertIn("checker_error", [c["hypothesis"] for c in r["candidates"]])
        self.assertEqual(r["candidates"][0]["upstreamRefs"], ["top.ptr"])
        self.assertEqual(r["failure"]["classification"], "unknown")
        self.assertEqual(r["reproduction"], "requires_explicit_63_operation")

    def test_later_mismatch_has_counter_evidence_and_missing_wave(self):
        r = fa.analyze(SESSION, RUN, ROW, EVENTS, {"top.sb": ["top.late"]}, None, None)
        c = r["candidates"][0]
        self.assertIn("mismatch_not_earlier:after", c["counterEvidenceRefs"])
        self.assertIn("wave", c["missingEvidenceRefs"])

    def test_human_classification(self):
        c = fa.classify(dict(hypothesis="h", reviewState="candidate"), "rtl", "yn217")
        self.assertEqual((c["classification"], c["reviewState"]), ("rtl", "human_classified"))
        self.assertEqual(fa.classify({}, "undetermined", "a")["reviewState"], "undetermined")
        with self.assertRaises(ValueError):
            fa.classify({}, "bogus", "a")
        with self.assertRaises(ValueError):
            fa.classify({}, "rtl", "")


if __name__ == "__main__":
    unittest.main()
