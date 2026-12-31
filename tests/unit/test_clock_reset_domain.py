import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import clock_reset_domain as crd


def codes(result):
    return [d["code"] for d in result["diagnostics"]]


class RelationTests(unittest.TestCase):
    def test_duplicate_clock_does_not_confirm_a_relation(self):
        from sael.core.clock_reset_domain import check_domain_relations
        clocks = [dict(clockRef='a', modeRefs=['run'], frequencyHz=100),
                  dict(clockRef='a', modeRefs=['run'], frequencyHz=200),
                  dict(clockRef='b', modeRefs=['run'], frequencyHz=200)]
        result = check_domain_relations(clocks, [dict(a='a', b='b', mode='run', relation='sync')])[0]
        self.assertEqual(result['relation'], 'unknown')
        self.assertEqual(result['diagnostics'][0]['code'], 'ambiguous_clock')

    def test_conflicting_same_mode_relations_are_unknown(self):
        clocks = [dict(clockRef=x, modes=['func']) for x in ('A', 'B')]
        relations = [dict(a='A', b='B', mode='func', relation='sync'),
                     dict(a='B', b='A', mode='func', relation='async')]
        result = crd.check_domain_relations(clocks, relations)[0]
        self.assertEqual(result['relation'], 'unknown')
        self.assertIn('relation_conflict', codes(result))

    def test_same_frequency_is_not_sync(self):
        clocks = [{"clockRef": "A", "frequencyHz": 100, "modes": ["m1"]},
                  {"clockRef": "B", "frequencyHz": 100, "modes": ["m1"]}]
        r = crd.check_domain_relations(clocks, [])[0]
        self.assertEqual(r["relation"], "unknown")
        self.assertIn("same_frequency_not_sync", codes(r))

    def test_invalid_frequency_cannot_match_a_numeric_frequency(self):
        for invalid in (True, float('inf'), float('nan'), 0):
            clocks = [dict(clockRef='A', frequencyHz=1), dict(clockRef='B', frequencyHz=invalid)]
            self.assertFalse(crd.check_domain_relations(clocks, [])[0]['sameFrequency'])

    def test_declared_async_kept_and_per_mode(self):
        clocks = [{"clockRef": "A", "frequencyHz": 100, "modes": ["m1", "m2"]},
                  {"clockRef": "B", "frequencyHz": 100, "modes": ["m1", "m2"]}]
        rels = [{"a": "A", "b": "B", "relation": "async", "mode": "m1"}]
        res = {r["mode"]: r for r in crd.check_domain_relations(clocks, rels)}
        self.assertEqual(res["m1"]["relation"], "async")
        self.assertEqual(res["m2"]["relation"], "unknown")


class CrossingTests(unittest.TestCase):
    def test_invalid_reset_stages_and_pulse_width_remain_unknown(self):
        for value in ('unknown', 0, True, -1):
            self.assertEqual(crd.check_reset_deassert(dict(syncStages=value, targetClockRunning=True))['completion'], 'unknown')
            self.assertEqual(crd.check_pulse(dict(transferKind='pulse', pulseMinWidth=value))['guarantee'], 'unknown')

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
        self.assertEqual(crd.check_coherence({"width": 8, "transferKind": "gray", "structure": ["gray_encoder"]})["coherence"],
                         "coherent")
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
        self.assertEqual(res[1]["status"], "unknown")
        self.assertEqual(codes(res[1]), ["rtl_not_compared"])
        self.assertEqual(codes(res[2]), ["kind_unknown"])


class EvidenceTests(unittest.TestCase):
    def test_snapshot_mode_mismatch(self):
        cr = [{"id": "c1", "snapshot": "s1", "mode": "m1", "profile": "p1"}]
        ev = [{"tool": "cdc", "crossingId": "c1", "snapshot": "s1", "mode": "m1", "profile": "p1"},
              {"tool": "sta", "crossingId": "c1", "snapshot": "s0", "mode": "m2", "profile": "p1"},
              {"tool": "rdc", "crossingId": "zz", "snapshot": "s1", "mode": "m1"}]
        res = crd.reconcile_evidence(cr, ev)
        self.assertEqual(res[0]["status"], "usable")
        self.assertEqual(codes(res[1]), ["snapshot_mismatch", "mode_mismatch"])
        self.assertEqual(codes(res[2]), ["crossing_unmatched"])

    def test_missing_profile_on_both_sides_is_unknown(self):
        crossing = dict(id="c1", snapshot="s1", mode="m1")
        evidence = dict(crossingId="c1", snapshot="s1", mode="m1")
        result = crd.reconcile_evidence([crossing], [evidence])[0]
        self.assertEqual((result["status"], codes(result)), ("unknown", ["profile_unknown"]))

    def test_analyze_end_to_end(self):
        out = crd.analyze({"crossings": [{"id": "c", "transferKind": "pulse", "width": 1}]})
        self.assertEqual(out["crossings"][0]["pulse"]["guarantee"], "unknown")
        self.assertEqual(out["crossings"][0]["synchronizer"]["safety"], "not_proven")


class StructureClassificationTests(unittest.TestCase):
    def test_each_structure_kind(self):
        for feat, kind in (("dual_clock_fifo", "async_fifo"), ("gray_encoder", "gray"),
                           ("req_ack", "handshake"), ("toggle_sync", "pulse")):
            d = crd.classify_crossing_detail({"structure": [feat]})
            self.assertEqual((d["category"], d["basis"]), (kind, "structure"))

    def test_gray_pointer_inside_fifo_is_fifo(self):
        d = crd.classify_crossing_detail({"structure": ["gray_encoder", "dual_clock_fifo"]})
        self.assertEqual(d["category"], "async_fifo")

    def test_ambiguous_and_conflict_are_unknown(self):
        d = crd.classify_crossing_detail({"structure": ["req_ack", "toggle_sync"]})
        self.assertEqual(d["category"], "unknown")
        self.assertEqual(codes(d), ["structure_ambiguous"])
        d = crd.classify_crossing_detail({"structure": ["req_ack"], "transferKind": "gray"})
        self.assertEqual(d["category"], "unknown")
        self.assertEqual(codes(d), ["kind_conflict"])

    def test_declared_only_is_not_structural(self):
        d = crd.classify_crossing_detail({"transferKind": "gray"})
        self.assertEqual(d["basis"], "declared_only")
        d = crd.classify_crossing_detail({"transferKind": "gray", "structure": ["gray_encoder"]})
        self.assertEqual(d["basis"], "structure_and_declared")
        self.assertEqual(crd.analyze_crossing({"id": "c", "transferKind": "gray"})["categoryBasis"], "declared_only")

    def test_unrecognized_feature_gives_unknown(self):
        self.assertEqual(crd.classify_crossing({"structure": ["mystery"]}), "unknown")


class ReconvergenceDetectionTests(unittest.TestCase):
    def test_shared_sink_detected(self):
        r = crd.check_reconvergence({"synchronizers": [
            {"id": "s1", "sinks": ["u.x", "u.y"]}, {"id": "s2", "sinks": ["u.y"]}]})
        self.assertEqual(r["reconvergence"], "detected")
        self.assertEqual(r["sinks"], {"u.y": ["s1", "s2"]})

    def test_disjoint_sinks_and_empty(self):
        r = crd.check_reconvergence({"synchronizers": [{"id": "a", "sinks": ["x"]}, {"id": "b", "sinks": ["y"]}]})
        self.assertEqual(r["reconvergence"], "none_in_given_structure")
        self.assertEqual(crd.check_reconvergence({"synchronizers": []})["reconvergence"], "none_in_given_structure")

    def test_structure_overrides_flag(self):
        r = crd.check_reconvergence({"reconvergence": False, "synchronizers": [
            {"id": "a", "sinks": ["x"]}, {"id": "b", "sinks": ["x"]}]})
        self.assertEqual(r["reconvergence"], "detected")


class GatingRtlTests(unittest.TestCase):
    def test_icg_enable_and_test_enable_separately(self):
        g = crd.check_gating([{"id": "i", "kind": "icg", "enableSpec": "en", "testEnableSpec": "te",
                               "rtlEnable": "en", "rtlTestEnable": "other"}])[0]
        self.assertEqual(codes(g), ["testEnableSpec_mismatch"])
        self.assertTrue(g["rtlCompared"])
        g = crd.check_gating([{"id": "i", "kind": "icg", "enableSpec": "en", "testEnableSpec": "te",
                               "rtlEnable": "en", "rtlTestEnable": "te"}])[0]
        self.assertEqual(g["status"], "ok")

    def test_icg_without_rtl_is_not_compared(self):
        g = crd.check_gating([{"id": "i", "kind": "icg", "enableSpec": "en", "testEnableSpec": "te"}])[0]
        self.assertFalse(g["rtlCompared"])

    def test_clock_mux_switch(self):
        base = {"id": "m", "kind": "clock_mux", "switchCondition": "sel", "glitchFree": True}
        self.assertEqual(codes(crd.check_gating([dict(base, rtlSelect="sel2")])[0]), ["switch_condition_mismatch"])
        self.assertEqual(codes(crd.check_gating([dict(base, rtlGlitchFreeStructure=False)])[0]),
                         ["glitch_free_not_in_rtl"])
        self.assertEqual(crd.check_gating([dict(base, rtlSelect="sel", rtlGlitchFreeStructure=True)])[0]["status"], "ok")
        self.assertEqual(codes(crd.check_gating([{"kind": "clock_mux"}])[0]),
                         ["switch_condition_missing", "glitch_free_unknown"])


class BoundaryTests(unittest.TestCase):
    def test_three_stage_matches_and_not_safety(self):
        r = crd.check_synchronizer({"specStages": 3, "rtlStages": 3})
        self.assertEqual((r["structureMatch"], r["safety"]), ("match", "not_proven"))

    def test_invalid_stage_counts(self):
        for bad in (0, -1, 2.5, True, "2"):
            r = crd.check_synchronizer({"specStages": 2, "rtlStages": bad})
            self.assertEqual(r["structureMatch"], "unknown")
            self.assertEqual(codes(r), ["stages_invalid"])

    def test_width_zero_and_negative_unknown(self):
        for w in (0, -3, "8", True):
            r = crd.check_coherence({"width": w, "transferKind": "gray"})
            self.assertEqual(r["coherence"], "unknown")
            self.assertEqual(codes(r), ["width_invalid"])

    def test_multiple_modes_each_pair(self):
        clocks = [{"clockRef": c, "frequencyHz": 1, "modes": ["m1", "m2", "m3"]} for c in "ABC"]
        res = crd.check_domain_relations(clocks, [])
        self.assertEqual(len(res), 9)
        self.assertEqual({r["mode"] for r in res}, {"m1", "m2", "m3"})

    def test_invalid_relation_value_is_unknown(self):
        clocks = [{"clockRef": "A", "modes": ["m"]}, {"clockRef": "B", "modes": ["m"]}]
        r = crd.check_domain_relations(clocks, [{"a": "B", "b": "A", "relation": "maybe", "mode": "m"}])[0]
        self.assertEqual(r["relation"], "unknown")
        r = crd.check_domain_relations(clocks, [{"a": "B", "b": "A", "relation": "sync", "mode": "m"}])[0]
        self.assertEqual(r["relation"], "sync")

    def test_declared_coherent_without_structure_is_unknown(self):
        r = crd.check_coherence({"width": 8, "transferKind": "gray"})
        self.assertEqual((r["coherence"], codes(r)), ("unknown", ["coherence_unconfirmed"]))

    def test_clock_mux_with_rtl_confirmed_is_ok(self):
        g = crd.check_gating([{"id": "m", "kind": "clock_mux", "switchCondition": "sel", "glitchFree": True,
                               "rtlSelect": "sel", "rtlGlitchFreeStructure": True}])[0]
        self.assertEqual((g["status"], g["diagnostics"]), ("ok", []))

    def test_reset_stage_counts(self):
        self.assertEqual(crd.check_reset_deassert({"syncStages": 3, "targetClockRunning": True})["completion"],
                         "after_3_target_edges")


class EvidenceReconcileTests(unittest.TestCase):
    CR = [{"id": "c1", "snapshot": "s1", "mode": "m1", "profile": "p1"}]

    def test_missing_snapshot_or_mode_is_unknown_not_usable(self):
        r = crd.reconcile_evidence(self.CR, [{"tool": "cdc", "crossingId": "c1", "mode": "m1", "profile": "p1"}])[0]
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(codes(r), ["snapshot_unknown"])

    def test_missing_profile_is_unknown_when_crossing_has_one(self):
        r = crd.reconcile_evidence(self.CR, [{"crossingId": "c1", "snapshot": "s1", "mode": "m1"}])[0]
        self.assertEqual((r["status"], codes(r)), ("unknown", ["profile_unknown"]))

    def test_profile_mismatch_rejected(self):
        ev = {"tool": "cdc", "crossingId": "c1", "snapshot": "s1", "mode": "m1", "profile": "p2"}
        r = crd.reconcile_evidence(self.CR, [ev])[0]
        self.assertEqual((r["status"], codes(r)), ("rejected", ["profile_mismatch"]))
        r = crd.reconcile_evidence(self.CR, [dict(ev, profile="p1")])[0]
        self.assertEqual(r["status"], "usable")

    def test_usable_is_never_safety(self):
        ev = {"tool": "cdc", "category": "cdc", "crossingId": "c1", "snapshot": "s1", "mode": "m1"}
        self.assertEqual(crd.reconcile_evidence(self.CR, [ev])[0]["safety"], "not_proven")

    def test_unsupported_category_rejected(self):
        ev = {"tool": "x", "category": "lint", "crossingId": "c1", "snapshot": "s1", "mode": "m1", "profile": "p1"}
        self.assertEqual(codes(crd.reconcile_evidence(self.CR, [ev])[0]), ["category_unsupported"])

    def test_reconciliation_with_real_sta_cdc_text_parser(self):
        raw = ("# tool: cdcx\n# version: 1.0\nERROR [CDC-1] unsynchronized path @ rtl/a.sv:10\n"
               "WARNING [CDC-2] reconvergence\nINFO [CDC-3] ok\nnot a result line\n").encode()
        ev, unsupported = crd.evidence_from_report(
            raw, "cdc", {3: {"crossingId": "c1", "snapshot": "s1", "mode": "m1"},
                         4: {"crossingId": "c1", "snapshot": "s0", "mode": "m1"}}, profile="p1")
        self.assertEqual([e["ruleId"] for e in ev], ["CDC-1", "CDC-2", "CDC-3"])
        self.assertEqual(unsupported, [6])
        self.assertEqual(ev[0]["tool"], "cdcx")
        res = crd.reconcile_evidence(self.CR, ev)
        self.assertEqual([r["status"] for r in res], ["usable", "rejected", "rejected"])
        self.assertEqual(codes(res[1]), ["snapshot_mismatch"])
        self.assertEqual(codes(res[2]), ["crossing_unmatched", ])

    def test_empty_report_gives_no_evidence_and_no_safety(self):
        ev, _ = crd.evidence_from_report(b"# tool: cdcx\n# version: 1.0\n", "cdc", {})
        self.assertEqual(ev, [])


class SpecRecordInputTests(unittest.TestCase):
    def test_mode_refs_form_is_read_for_relations(self):
        clocks = [{"clockRef": x, "modeRefs": ["func"]} for x in ("A", "B")]
        rel = [{"a": "A", "b": "B", "mode": "func", "relation": "sync"}]
        self.assertEqual(crd.check_domain_relations(clocks, rel)[0]["relation"], "sync")
        self.assertEqual(crd.check_domain_relations(clocks, [])[0]["relation"], "unknown")

    def test_spec_stages_read_from_crossing_stages_field(self):
        self.assertEqual(crd.check_synchronizer({"stages": 3, "rtlStages": 2})["structureMatch"], "mismatch")
        r = crd.check_synchronizer({"stages": "unknown", "rtlStages": 2})
        self.assertEqual((r["structureMatch"], codes(r)), ("unknown", ["stages_unknown"]))

    def test_reset_target_clock_must_be_determined(self):
        base = {"syncStages": 2, "targetClockRunning": True}
        self.assertEqual(crd.check_reset_deassert(dict(base, targetClockRefs=["clk_a"]))["completion"],
                         "after_2_target_edges")
        for targets in ([], "unknown", ["unknown"]):
            r = crd.check_reset_deassert(dict(base, targetClockRefs=targets))
            self.assertEqual((r["completion"], codes(r)), ("unknown", ["target_clock_unmapped"]))

    def test_icg_without_rtl_or_with_unknown_value_is_unknown(self):
        g = crd.check_gating([{"id": "i", "kind": "icg", "enableSpec": "en", "testEnableSpec": "te"}])[0]
        self.assertEqual(g["status"], "unknown")
        g = crd.check_gating([{"id": "i", "kind": "icg", "enableSpec": "unknown", "testEnableSpec": "te",
                               "rtlEnable": "en", "rtlTestEnable": "te"}])[0]
        self.assertEqual((g["status"], codes(g)), ("unknown", ["enableSpec_missing"]))

    def test_clock_mux_unknown_literals_are_unknown(self):
        g = crd.check_gating([{"id": "m", "kind": "clock_mux", "switchCondition": "unknown",
                               "glitchFree": "unknown"}])[0]
        self.assertEqual(g["status"], "unknown")
        self.assertEqual(codes(g), ["switch_condition_missing", "glitch_free_unknown"])

    def test_profile_on_evidence_only_is_unknown(self):
        cr = [{"id": "c1", "snapshot": "s1", "mode": "m1"}]
        ev = {"tool": "cdc", "crossingId": "c1", "snapshot": "s1", "mode": "m1", "profile": "p2"}
        r = crd.reconcile_evidence(cr, [ev])[0]
        self.assertEqual((r["status"], codes(r)), ("unknown", ["profile_unknown"]))

    def test_profile_on_crossing_only_is_unknown(self):
        cr = [{"id": "c1", "snapshot": "s1", "mode": "m1", "profile": "p1"}]
        ev = {"tool": "cdc", "crossingId": "c1", "snapshot": "s1", "mode": "m1"}
        r = crd.reconcile_evidence(cr, [ev])[0]
        self.assertEqual((r["status"], codes(r)), ("unknown", ["profile_unknown"]))


class CliTests(unittest.TestCase):
    def test_cli_prints_unknown_for_missing_evidence(self):
        import json
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"crossings": [{"id": "c", "width": 8}]}, f)
            launcher = Path(__file__).resolve().parents[2] / "compat" / "python" / "clock_reset_domain.py"
            out = subprocess.run([sys.executable, str(launcher),
                                  path], capture_output=True, text=True, check=True).stdout
        res = json.loads(out)["crossings"][0]
        self.assertEqual(res["category"], "unknown")
        self.assertEqual(res["coherence"]["coherence"], "unknown")


class EvidenceIdentityTests(unittest.TestCase):
    def test_duplicate_crossing_ids_cannot_resolve_evidence(self):
        crossing = dict(id="c1", snapshot="s1", mode="m1", profile="p1")
        evidence = dict(crossingId="c1", snapshot="s1", mode="m1", profile="p1", category="cdc")
        result = crd.reconcile_evidence([crossing, dict(crossing)], [evidence])[0]
        self.assertEqual(result["status"], "rejected")
        self.assertIn("crossing_ambiguous", codes(result))


if __name__ == "__main__":
    unittest.main()
