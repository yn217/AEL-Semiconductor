import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import verification_impl_review as v


class T(unittest.TestCase):
    def test_placeholders_cannot_establish_semantic_match(self):
        result = v.compare_role_aspects('ASSERTION', {'observation': 'TBD', 'latency': [1, None]},
                                        {'observation': 'TBD', 'latency': [1, None]})
        states = {row['aspect']: row['state'] for row in result['aspects']}
        self.assertEqual(states['observation'], 'UNKNOWN')
        self.assertEqual(states['latency'], 'UNKNOWN')
        self.assertIn('CLOCK_UNKNOWN', v.sva_property_check({}, {}))

    def test_explicit_aspect_comparison_keeps_unknown_and_review_separate(self):
        result = v.compare_role_aspects("ASSERTION", {"observation": "q", "latency": 1},
                                        {"observation": "q", "latency": 2})
        states = {r["aspect"]: r["state"] for r in result["aspects"]}
        self.assertEqual(states["observation"], "MATCH_CANDIDATE")
        self.assertEqual(states["latency"], "MISMATCH_CANDIDATE")
        self.assertEqual(states["vacuity"], "UNKNOWN")
        self.assertEqual((result["humanReview"], result["execution"]), ("UNREVIEWED", "NOT_INFERRED"))

    def test_sva_temporal_and_scoreboard_duplicate_checks(self):
        spec = dict(operator="|->", clock="clk", disable_iff="reset", sample_phase="pre",
                    delay_range=[1, 3], consequent="ack")
        self.assertEqual(v.sva_property_check(dict(spec, delay_range=[1, 4]), spec), ["DELAY_RANGE_MISMATCH"])
        flags, _ = v.scoreboard_flags(["a"], ["a", "a"], ["a", "a"])
        self.assertIn("DUPLICATE_ACTUAL_TRANSACTION", flags)
        self.assertIn("DUPLICATE_COMPARED_TRANSACTION", flags)

    def test_roles_and_validation(self):
        self.assertEqual(len(v.ROLES), 12)
        with self.assertRaises(ValueError):
            v.make_impl("a", ["o1"], "BOGUS", "r1")
        with self.assertRaises(ValueError):
            v.make_impl("a", [], "TEST", "r1")
        im = v.make_impl("a", ["o1", "o2"], "DRIVER", "r1")
        self.assertEqual(len(im.obligation_ids), 2)

    def test_unresolved_config_is_unknown(self):
        im = v.make_impl("a", ["o"], "TEST", "r", unresolved=["factory_override"])
        self.assertEqual(v.config_state(im), "UNKNOWN")
        self.assertEqual(v.config_state(v.make_impl("b", ["o"], "TEST", "r")), "YES")

    def test_static_vs_runtime(self):
        self.assertEqual(v.connection_kind(True, False), "STATIC_CANDIDATE")
        self.assertEqual(v.connection_kind(True, True), "RUNTIME_CONFIRMED")
        self.assertEqual(v.connection_kind(False, False), "NONE")

    def test_generated_not_driven_and_req_not_accept(self):
        self.assertEqual(v.stimulus_state(True, False), "GENERATABLE")
        self.assertEqual(v.stimulus_state(True, True), "DRIVEN")
        self.assertEqual(v.handshake_state(True, False), "REQUESTED")
        self.assertEqual(v.handshake_state(True, True), "ACCEPTED")

    def test_sva_operator_phase_disable(self):
        spec = dict(operator="|->", clock="posedge clk", disable_iff="!rst_n",
                    sample_phase="NBA")
        prop = dict(spec, sample_phase="preponed")
        self.assertEqual(v.sva_property_check(prop, spec), ["SAMPLE_PHASE_MISMATCH"])
        prop2 = dict(spec, operator="|=>", disable_iff=None)
        self.assertEqual(v.sva_property_check(prop2, spec),
                         ["OPERATOR_MISMATCH", "DISABLE_IFF_MISMATCH"])
        self.assertEqual(v.sva_property_check(spec, spec), [])

    def test_vacuity_fifo_example(self):
        self.assertEqual(v.sva_vacuity(100, 0, 0), "VACUOUS")
        self.assertFalse(v.sva_counts_toward_obligation(100, 0, 0))
        self.assertTrue(v.sva_counts_toward_obligation(100, 5, 0))
        self.assertEqual(v.sva_vacuity(0, 0, 0), "NOT_ATTEMPTED")
        self.assertEqual(v.sva_vacuity(10, 3, 1), "FAILED")
        self.assertEqual(v.sva_vacuity(1, 2, 0), "UNKNOWN")
        self.assertFalse(v.sva_counts_toward_obligation(-1, 0, 0))

    def test_coverage_hit_not_pass(self):
        self.assertEqual(v.coverage_bin_verdict(10), "OBSERVED")
        self.assertEqual(v.coverage_bin_verdict(0), "NOT_OBSERVED")

    def test_circular_oracle(self):
        self.assertTrue(v.circular_oracle(["dut.wr_accept"], ["dut.wr_accept"]))
        self.assertFalse(v.circular_oracle(["spec.model"], ["dut.wr_accept"]))

    def test_scoreboard(self):
        f, n = v.scoreboard_flags([1, 2, 3], [1, 2, 4], [1])
        self.assertEqual(set(f), {"UNCOMPARED", "MISSING_ACTUAL", "UNEXPECTED_ACTUAL"})
        self.assertEqual(n, 2)
        f, _ = v.scoreboard_flags([1, 2], [2, 1], [1, 2], [1, 2], [2, 1])
        self.assertEqual(f, ["ORDER_MISMATCH"])
        self.assertEqual(v.scoreboard_flags([1], [1], [1])[0], [])

    def test_termination(self):
        self.assertEqual(v.termination_flags(3, False, False), ["EARLY_TERMINATION"])
        self.assertEqual(v.termination_flags(0, True, True),
                         ["UNCONDITIONAL_PASS_CANDIDATE"])

    def test_metrics_issue_example(self):
        m = v.coverage_metrics(range(1000), range(500), range(400),
                               range(500, 550))
        self.assertEqual(m["implemented_rate"], 0.5)
        self.assertEqual(m["approved_rate"], 0.4)
        self.assertEqual(m["remaining_count"], 550)
        self.assertEqual(m["denominator"], 1000)

    def test_metrics_union_and_zero(self):
        m = v.coverage_metrics(range(10), range(5), range(4), range(4, 6))
        self.assertEqual(m["remaining"], [6, 7, 8, 9])
        self.assertEqual(m["not_implemented"], [5, 6, 7, 8, 9])
        z = v.coverage_metrics([], [], [], [])
        self.assertIsNone(z["implemented_rate"])
        self.assertIsNone(z["approved_rate"])
        self.assertEqual(
            v.coverage_metrics([1, 2], [1, 99], [], [])["implemented_rate"], 0.5)

    def test_role_applicability_and_gaps(self):
        kinds = {"o1": "handshake", "o2": "coverage_only", "o3": "temporal"}
        impls = [v.make_impl("d", ["o1"], "DRIVER", "r"),
                 v.make_impl("c", ["o2"], "COVERAGE", "r")]
        mx = v.obligation_role_matrix(kinds, impls)
        self.assertEqual(mx["o2"]["DRIVER"], "N/A")
        self.assertEqual(mx["o1"]["DRIVER"], "PRESENT")
        self.assertEqual(mx["o1"]["MONITOR"], "MISSING")
        g = v.search_gaps(kinds, impls, {"o1", "o2"})
        self.assertEqual(g, {"o1": "GAP", "o2": "COMPLETE", "o3": "UNSEARCHED"})

    def test_ai_send_default_denied(self):
        self.assertFalse(v.ai_send_allowed(False, True, True))
        self.assertFalse(v.ai_send_allowed(True, False, True))
        self.assertTrue(v.ai_send_allowed(True, True, True))

    def test_cas_idempotency_draft(self):
        s = v.ReviewStore()
        s.open("o", "r1")
        r = s.save("o", 0, "k1", {"linked": "YES"})
        self.assertTrue(r["ok"])
        self.assertEqual(s.save("o", 0, "k1", {"linked": "YES"}), r)
        self.assertEqual(s.reviews["o"].version, 1)
        c = s.save("o", 0, "k2", {"stimulus": "YES"})
        self.assertEqual(c["error"], "VERSION_CONFLICT")
        self.assertEqual(s.reviews["o"].draft, {"stimulus": "YES"})
        with self.assertRaises(ValueError):
            s.save("o", 1, "k3", {"nope": "YES"})

    def test_linked_not_match_not_pass(self):
        s = v.ReviewStore()
        s.open("o", "r1")
        s.save("o", 0, "k", {"linked": "YES"})
        with self.assertRaises(ValueError):
            s.approve("o")
        self.assertEqual(s.reviews["o"].axes["result"], "NONE")

    def test_old_approval_not_inherited(self):
        s = v.ReviewStore()
        s.open("o", "r1")
        s.save("o", 0, "k", {"linked": "YES", "semantic_match": "YES",
                             "config_resolved": "YES", "executed": "YES",
                             "result": "YES"})
        s.approve("o")
        with self.assertRaises(ValueError):
            s.save("o", 2, "bypass", {"approved": "YES"})
        s.save("o", 2, "edit", {"semantic_match": "NO"})
        self.assertEqual(s.reviews["o"].axes["approved"], "NONE")
        self.assertEqual(s.on_revision_change("o", "r2"), "STALE")
        a = s.reviews["o"].axes
        self.assertEqual((a["approved"], a["result"], a["executed"]),
                         ("NONE", "NONE", "NONE"))
        self.assertEqual(s.on_revision_change("o", "r2"), "CURRENT")

    def test_patch_is_draft_only(self):
        s = v.ReviewStore()
        s.open("o", "r1")
        s.propose_patch("o", "-a\n+b")
        self.assertEqual(s.adopt_patch("o")["status"], "ADOPTED_DRAFT")
        self.assertEqual(s.committed_sources, [])
        s.cancel_patch("o")
        self.assertIsNone(s.reviews["o"].patch)
        with self.assertRaises(ValueError):
            s.adopt_patch("o")


if __name__ == "__main__":
    unittest.main()
