"""GUI-011 判定核の試験。期待値はissue本文(SEQ/T17-T49の一部)から手で書いたもの。
GUI描画・ブラウザ操作・視線評価は対象外(未実施)。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import behavior_exploration as be

E = be.make_event


class RelationTests(unittest.TestCase):
    def test_interval_gap_and_exclusive_end_interruption(self):
        start, end = E("s", "k", "i", "clk", 2), E("e", "k", "i", "clk", 6)
        iv = be.make_interval(start, end, end_inclusive=False)
        last = E("last", "k", "i", "clk", 5)
        later = E("later", "k", "i", "clk", 8)
        self.assertEqual(be.check_relation(iv, last, "interrupted_by")["status"], "satisfied")
        self.assertEqual(be.check_relation(iv, later, "before", min_gap=3, max_gap=3)["status"], "satisfied")
        self.assertEqual(be.check_relation(iv, later, "before", max_gap=2)["status"], "violated")

    def test_interval_non_overlap_and_overlap(self):  # T22
        a = be.make_interval(E("a0", "x", "i", "clk", 0), E("a1", "x", "i", "clk", 1))
        b = be.make_interval(E("b0", "x", "i", "clk", 3), E("b1", "x", "i", "clk", 4))
        self.assertEqual(be.check_relation(a, b, "overlap")["status"], "violated")
        c = be.make_interval(E("c0", "x", "i", "clk", 1), E("c1", "x", "i", "clk", 4))
        self.assertEqual(be.check_relation(a, c, "overlap")["status"], "satisfied")

    def test_endpoint_inclusion(self):  # T23
        a = be.make_interval(E("a0", "x", "i", "clk", 0), E("a1", "x", "i", "clk", 2), end_inclusive=False)
        c = be.make_interval(E("c0", "x", "i", "clk", 2), E("c1", "x", "i", "clk", 4))
        self.assertEqual(be.check_relation(a, c, "overlap")["status"], "violated")
        a2 = be.make_interval(a["start"], a["end"], end_inclusive=True)
        self.assertEqual(be.check_relation(a2, c, "overlap")["status"], "satisfied")

    def test_same_edge_before_after_and_gap(self):
        x, y = E("x", "k", "i", "clk", 3), E("y", "k", "i", "clk", 3)
        z = E("z", "k", "i", "clk", 5)
        self.assertEqual(be.check_relation(x, y, "same_edge")["status"], "satisfied")
        self.assertEqual(be.check_relation(x, y, "before")["status"], "violated")
        self.assertEqual(be.check_relation(x, z, "before", min_gap=2, max_gap=2)["status"], "satisfied")
        self.assertEqual(be.check_relation(x, z, "before", max_gap=1)["status"], "violated")
        self.assertEqual(be.check_relation(z, x, "after")["status"], "satisfied")
        self.assertEqual(be.check_relation(x, y, "same_edge", min_gap=1)["status"], "violated")
        with self.assertRaises(ValueError):
            be.check_relation(x, z, "before", min_gap=3, max_gap=1)

    def test_unspecified_time_is_not_zero(self):
        x, y = E("x", "k", "i", "clk", None), E("y", "k", "i", "clk", 0)
        self.assertEqual(be.check_relation(x, y, "same_edge")["status"], "unknown")

    def test_cross_domain_needs_timebase(self):  # T19
        x, y = E("x", "k", "i", "clkA", 1), E("y", "k", "i", "clkB", 1)
        r = be.check_relation(x, y, "same_edge")
        self.assertEqual((r["status"], r["reason"]), ("unknown", "cross-domain-timebase-required"))

    def test_during_and_interrupted_by(self):
        iv = be.make_interval(E("s", "k", "i", "clk", 2), E("e", "k", "i", "clk", 6))
        self.assertEqual(be.check_relation(E("p", "k", "i", "clk", 4), iv, "during")["status"], "satisfied")
        self.assertEqual(be.check_relation(E("p", "k", "i", "clk", 7), iv, "during")["status"], "violated")
        self.assertEqual(be.check_relation(iv, E("r", "reset", "i", "clk", 4), "interrupted_by")["status"], "satisfied")
        self.assertEqual(be.check_relation(iv, E("r", "reset", "i", "clk", 6), "interrupted_by")["status"], "violated")
        self.assertEqual(be.check_relation(iv, E("r", "reset", "i", "clk", 9), "interrupted_by")["status"], "violated")

    def test_invalid_relation_rejected(self):
        with self.assertRaises(ValueError):
            be.check_relation(E("x", "k", "i", "c", 0), E("y", "k", "i", "c", 1), "next")

    def test_preview_origin_marked(self):
        self.assertEqual(E("x", "k", "i", "c", 0)["origin"], "spec-model-preview")


class ValueAndStateTests(unittest.TestCase):
    def test_four_state_kinds_distinct(self):  # T20
        kinds = {be.classify_value(v) for v in ("0", "1", "X", "Z", None, "undefined", "?")}
        self.assertEqual(len(kinds), 7)
        self.assertEqual(be.compare_value("1", "1")["status"], "match")
        self.assertEqual(be.compare_value("1", "0")["status"], "mismatch")
        self.assertEqual(be.compare_value("1", "X")["status"], "unknown")
        self.assertEqual(be.compare_value("?", "X")["status"], "match")
        with self.assertRaises(ValueError):
            be.classify_value("abc")

    def test_undefined_next_state_not_hold(self):  # T21
        tr = {("IDLE", "go"): {"next": "RUN"}, ("RUN", "wait"): {"hold": True, "sourceRef": "ANC-1"},
              ("RUN", "bad"): {"hold": True}}
        self.assertEqual(be.next_state(tr, "IDLE", "go"), {"status": "defined", "state": "RUN"})
        self.assertEqual(be.next_state(tr, "RUN", "wait"), {"status": "defined", "state": "RUN"})
        self.assertEqual(be.next_state(tr, "IDLE", "stop")["status"], "undefined")
        self.assertEqual(be.next_state(tr, "RUN", "bad")["status"], "undefined")

    def test_bounded_unsat_and_timeout(self):  # T28 T29
        r = be.reachability_claim("unsat", bound={"depth": 6}, assumptions=["rst_n=1"])
        self.assertEqual(r["status"], "no-witness-within-bound")
        self.assertFalse(r["unreachable"])
        self.assertNotIn("unreachableCandidate", r)
        r2 = be.reachability_claim("unsat", bound={"depth": 6}, assumptions=["a"], evidence="PROOF-1")
        self.assertTrue(r2["unreachableCandidate"])
        self.assertEqual(be.reachability_claim("unsat")["status"], "unknown")
        self.assertEqual(be.reachability_claim("timeout")["reason"], "timeout")


class ExplorationTests(unittest.TestCase):
    def test_counts(self):  # T30
        self.assertEqual(be.raw_sequence_count(1, 8, 6), 262144)
        self.assertEqual(be.raw_sequence_count(1, 8, 3), 512)
        self.assertEqual(be.raw_sequence_count(1, 8, 3, up_to=True), 584)
        self.assertEqual(be.raw_sequence_count(1, 8, 0), 1)
        self.assertEqual(be.raw_sequence_count(1, 8, 0, up_to=True), 0)
        self.assertIsNone(be.raw_sequence_count(None, 8, 3))

    def test_lazy_paging_and_resume(self):  # T30 T31
        plan = {"id": "P1", "revision": 1, "alphabet": list("abcdefgh"), "horizon": 6}
        p1 = be.page_sequences(plan, 0, 5)
        self.assertEqual(len(p1["items"]), 5)
        self.assertEqual(p1["items"][0][1], tuple("aaaaaa"))
        self.assertEqual(p1["items"][4][1], tuple("aaaaae"))
        self.assertEqual(p1["frontier"]["remaining"], 262144 - 5)
        self.assertEqual(p1["frontier"]["status"], "partial")
        r = be.resume(plan, p1["frontier"])
        p2 = be.page_sequences(plan, r["cursor"], 5)
        self.assertEqual(p2["items"][0][1], tuple("aaaaaf"))
        small = {"id": "P2", "revision": 1, "alphabet": ["x", "y"], "horizon": 2}
        self.assertEqual(be.page_sequences(small, 0, 10)["frontier"]["status"], "complete")
        self.assertEqual(be.page_sequences(small, 3, 10)["items"], [(3, ("y", "y"))])

    def test_stale_frontier_and_no_double_count(self):  # T31 T33 SEQ16
        plan = {"id": "P1", "revision": 2, "alphabet": ["a"], "horizon": 1}
        old = {"planRef": "P1", "revision": 1, "nextChildOrdinal": 1}
        self.assertEqual(be.resume(plan, old)["status"], "stale")
        m = be.merge_results([{"sequenceId": "S1", "v": 1}, {"sequenceId": "S2", "v": 1}],
                             [{"sequenceId": "S2", "v": 2}, {"sequenceId": "S3", "v": 2}])
        self.assertEqual(len(m["results"]), 3)
        self.assertEqual(m["replaced"], 1)

    def test_partial_order_reduction_needs_evidence(self):  # T27
        self.assertTrue(be.can_reduce_order({"independence": {"noMutualEnable": True, "equivalentState": True,
                                                              "noTimingDependency": True}}, {})["reduce"])
        r = be.can_reduce_order({"independence": {"noMutualEnable": True}}, {})
        self.assertTrue(r["keepBoth"])
        self.assertEqual(r["missing"], ["equivalentState", "noTimingDependency"])
        self.assertTrue(be.can_reduce_order({}, {})["keepBoth"])

    def test_dma_reset_candidates(self):  # T24
        c = be.reset_insertion_candidates({"mid_W": {"awResources": "released"}})
        self.assertEqual(len(c), 8)
        self.assertEqual(len({x["sequenceId"] for x in c}), 8)
        self.assertEqual([x["position"] for x in c][:2], ["before_AW", "same_edge_AW"])
        mid = next(x for x in c if x["position"] == "mid_W")
        self.assertEqual(mid["status"], "defined")
        und = [x for x in c if x["status"] == "undefined-by-spec"]
        self.assertEqual(len(und), 7)
        self.assertTrue(all(x["expected"] == "undefined" for x in und))


class ViewAndSaveTests(unittest.TestCase):
    def test_async_not_snapped(self):  # T35
        self.assertEqual(be.snap_cycle(12.4, domain_period=10, asynchronous=True), {"time": 12.4, "snapped": False})
        self.assertEqual(be.snap_cycle(12.4, domain_period=10, asynchronous=False), {"time": 10, "snapped": True})

    def test_downsample_reports_loss(self):  # T37
        self.assertEqual(be.downsample([1, 3, 0, 2]), {"buckets": 4, "lostTransitions": 3, "aggregated": True})
        self.assertFalse(be.downsample([1, 1])["aggregated"])

    def test_external_send_default_off(self):  # T39
        self.assertFalse(be.assert_external_send({}, {"a": 1})["allowed"])
        self.assertTrue(be.assert_external_send({"externalSendEnabled": True}, {"a": 1})["allowed"])

    def test_ai_does_not_change_focus_or_approve(self):  # T38
        v = {"focus": "ev1", "cursor": 5}
        out = be.apply_ai_result(v, {"verdict": "ok"})
        self.assertEqual((out["focus"], out["cursor"]), ("ev1", 5))
        self.assertFalse(out["aiResults"][0]["approved"])
        self.assertNotIn("aiResults", v)

    def test_cas_idempotency_draft(self):  # T40 T41
        f = {"sequenceId": "S1", "eventId": "e1", "clockDomain": "clk", "samplePhase": "post",
             "condition": "rst=1", "snapshotId": "snap1", "anchor": "ANC-1"}
        s = be.FindingStore()
        self.assertEqual(s.save(f, expected_version=0, idempotency_key="k1")["status"], "saved")
        self.assertEqual(s.save(f, expected_version=0, idempotency_key="k1")["status"], "duplicate")
        self.assertEqual(len(s.items), 1)
        c = s.save(f, expected_version=0, idempotency_key="k2")
        self.assertEqual((c["status"], c["draftKept"]), ("conflict", True))
        self.assertIn("k2", s.drafts)
        self.assertEqual(s.save(f, expected_version=1, idempotency_key="k2")["status"], "saved")
        self.assertNotIn("k2", s.drafts)
        bad = s.save({"sequenceId": "S1"}, expected_version=2, idempotency_key="k3")
        self.assertEqual(bad["status"], "rejected")
        self.assertIn("anchor", bad["missing"])

    def test_old_run_not_substituted(self):  # T32 T33
        exp = {"runId": "R1", "snapshotId": "s1"}
        self.assertEqual(be.match_run(exp, {"runId": "R2", "snapshotId": "s1"})["status"], "unknown")
        self.assertEqual(be.match_run(exp, {"runId": "R1", "snapshotId": "s0"})["status"], "stale")
        self.assertEqual(be.match_run(exp, {"runId": "R1", "snapshotId": "s1"})["status"], "ok")


if __name__ == "__main__":
    unittest.main()
