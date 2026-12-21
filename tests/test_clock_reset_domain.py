import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import clock_reset_domain as crd


def codes(result):
    return [d["code"] for d in result["diagnostics"]]


class RelationTests(unittest.TestCase):
    def test_same_frequency_is_not_sync(self):
        clocks = [{"clockRef": "A", "frequencyHz": 100, "modes": ["m1"]},
                  {"clockRef": "B", "frequencyHz": 100, "modes": ["m1"]}]
        r = crd.check_domain_relations(clocks, [])[0]
        self.assertEqual(r["relation"], "unknown")
        self.assertIn("same_frequency_not_sync", codes(r))

    def test_declared_async_kept_and_per_mode(self):
        clocks = [{"clockRef": "A", "frequencyHz": 100, "modes": ["m1", "m2"]},
                  {"clockRef": "B", "frequencyHz": 100, "modes": ["m1", "m2"]}]
        rels = [{"a": "A", "b": "B", "relation": "async", "mode": "m1"}]
        res = {r["mode"]: r for r in crd.check_domain_relations(clocks, rels)}
        self.assertEqual(res["m1"]["relation"], "async")
        self.assertEqual(res["m2"]["relation"], "unknown")


class CrossingTests(unittest.TestCase):
    def test_stage_mismatch_and_no_safety_claim(self):
        r = crd.check_synchronizer({"specStages": 3, "rtlStages": 2})
        self.assertEqual(r["structureMatch"], "mismatch")
        self.assertEqual(r["safety"], "not_proven")
        r = crd.check_synchronizer({"specStages": 2, "rtlStages": 2})
        self.assertEqual(r["structureMatch"], "match")
        self.assertEqual(r["safety"], "not_proven")

    def test_stage_unknown(self):
        self.assertEqual(crd.check_synchronizer({"specStages": 2})["structureMatch"], "unknown")

    def test_multibit_independent_vs_coherent(self):
        self.assertEqual(crd.check_coherence({"width": 8, "transferKind": "multibit"})["coherence"],
                         "independent_bits")
        self.assertEqual(crd.check_coherence({"width": 8, "transferKind": "gray"})["coherence"], "coherent")
        self.assertEqual(crd.check_coherence({"width": 1, "transferKind": "level"})["coherence"], "single_bit")
        self.assertEqual(crd.check_coherence({"transferKind": "gray"})["coherence"], "unknown")
        self.assertEqual(crd.check_coherence({"width": 4})["coherence"], "unknown")

    def test_classification(self):
        for k in crd.KINDS:
            self.assertEqual(crd.classify_crossing({"transferKind": k}), k)
        self.assertEqual(crd.classify_crossing({"transferKind": "x"}), "unknown")
        self.assertEqual(crd.classify_crossing({}), "unknown")

    def test_pulse_width(self):
        self.assertEqual(crd.check_pulse({"transferKind": "pulse"})["guarantee"], "unknown")
        self.assertEqual(crd.check_pulse({"transferKind": "pulse", "pulseMinWidth": 2})["guarantee"],
                         "spec_defined")
        self.assertEqual(crd.check_pulse({"transferKind": "level"})["guarantee"], "not_applicable")

    def test_reconvergence(self):
        self.assertEqual(crd.check_reconvergence({})["reconvergence"], "unknown")
        self.assertEqual(crd.check_reconvergence({"reconvergence": True})["reconvergence"], "candidate")
        self.assertEqual(crd.check_reconvergence({"reconvergence": False})["reconvergence"], "none_reported")


class ResetTests(unittest.TestCase):
    def test_stopped_clock_not_inferred(self):
        r = crd.check_reset_deassert({"syncStages": 2, "targetClockRunning": False})
        self.assertEqual(r["completion"], "unknown")
        self.assertIn("target_clock_stopped", codes(r))

    def test_running_clock_edge_dependent(self):
        self.assertEqual(crd.check_reset_deassert({"syncStages": 2, "targetClockRunning": True})["completion"],
                         "after_2_target_edges")

    def test_unknown_state(self):
        self.assertIn("target_clock_state_unknown", codes(crd.check_reset_deassert({"syncStages": 2})))
        self.assertEqual(crd.check_reset_deassert({})["completion"], "unknown")


class GatingTests(unittest.TestCase):
    def test_icg_mux_separate(self):
        res = crd.check_gating([
            {"id": "i", "kind": "icg", "enableSpec": "e"},
            {"id": "m", "kind": "clock_mux", "switchCondition": "s", "glitchFree": True},
            {"id": "x", "kind": "other"}])
        self.assertEqual(res[0]["status"], "unknown")
        self.assertEqual(codes(res[0]), ["testEnableSpec_missing"])
        self.assertEqual(res[1]["status"], "ok")
        self.assertEqual(codes(res[2]), ["kind_unknown"])


class EvidenceTests(unittest.TestCase):
    def test_snapshot_mode_mismatch(self):
        cr = [{"id": "c1", "snapshot": "s1", "mode": "m1"}]
        ev = [{"tool": "cdc", "crossingId": "c1", "snapshot": "s1", "mode": "m1"},
              {"tool": "sta", "crossingId": "c1", "snapshot": "s0", "mode": "m2"},
              {"tool": "rdc", "crossingId": "zz", "snapshot": "s1", "mode": "m1"}]
        res = crd.reconcile_evidence(cr, ev)
        self.assertEqual(res[0]["status"], "usable")
        self.assertEqual(codes(res[1]), ["snapshot_mismatch", "mode_mismatch"])
        self.assertEqual(codes(res[2]), ["crossing_unmatched"])

    def test_analyze_end_to_end(self):
        out = crd.analyze({"crossings": [{"id": "c", "transferKind": "pulse", "width": 1}]})
        self.assertEqual(out["crossings"][0]["pulse"]["guarantee"], "unknown")
        self.assertEqual(out["crossings"][0]["synchronizer"]["safety"], "not_proven")


if __name__ == "__main__":
    unittest.main()
