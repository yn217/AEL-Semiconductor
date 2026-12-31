import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pattern_to_sva as conv
import sva_adapter as sva
import sva_assertion as timing

PATTERN = json.loads((ROOT / "examples/sync_fifo/.sael/patterns/VP-FIFO-003-03.json").read_text(encoding="utf8"))
BIND = {"clock": "clk", "resetSignal": "rst_n", "offset": 0, "inputsStable": True,
        "timingBasis": dict(checkpointTiming="sample[n] (each applicable edge)", sourceRef="A-FIFO-003",
                            clockEdge="posedge", resetActive=0, observationPhase="sample", offset=0),
        "preconditionRefs": ["PRE-01"],
        "antecedent": [{"signal": "full", "value": 1}, {"signal": "wr_en", "value": 1},
                       {"signal": "rd_en", "value": 1}],
        "sourceAnchorRefs": ["A-FIFO-003"]}
B1 = dict(BIND, result=[{"signal": "wr_accept", "value": 0}])
B4 = dict(BIND, result=[{"signal": "rd_accept", "value": 1}])


class PatternToSvaTests(unittest.TestCase):
    def test_typed_terms_offsets_and_reference_lists_are_strict(self):
        for binding in (dict(B1, result=[dict(signal="wr_accept", value=1.0)]),
                        dict(B1, offset=0.0), dict(B1, offset=[]),
                        dict(B1, clock="always_ff"),
                        dict(B1, antecedent=[dict(signal="full", value=1), dict(signal="full", value=0)]),
                        dict(B1, preconditionRefs="PRE-01"), dict(B1, sourceAnchorRefs="A-FIFO-003"),
                        "invalid binding"):
            with self.subTest(binding=binding):
                result = conv.convert(PATTERN, {"CP-01": binding})
                self.assertEqual(result["artifacts"], [])
                self.assertIn("CP-01", result["unmappedCheckpointRefs"])

    def test_missing_precondition_binding_is_not_a_draft(self):
        r = conv.convert(PATTERN, {"CP-01": dict(B1, preconditionRefs=[])})
        self.assertEqual(r['artifacts'], [])
        self.assertIn('precondition', r['needsInput'][0]['reason'])

    def test_normal_conversion_keeps_ids_and_marks_gaps(self):
        r = conv.convert(PATTERN, {"CP-01": B1, "CP-04": B4})
        self.assertEqual(r["status"], "partial")
        self.assertEqual([a["sourceMap"]["checkpointRef"] for a in r["artifacts"]], ["CP-01", "CP-04"])
        sm = r["artifacts"][0]["sourceMap"]
        self.assertEqual((sm["patternRef"], sm["stimulusRef"], sm["preconditionRefs"], sm["obligationRefs"]),
                         ("VP-FIFO-003-03", "ST-01", ["PRE-01"], ["OB-003-03-01"]))
        self.assertEqual(r["unmappedCheckpointRefs"], ["CP-02", "CP-03", "CP-04", "CP-05"])
        self.assertEqual({u["checkpointRef"] for u in r["needsInput"]}, {"CP-02", "CP-03", "CP-05"})
        self.assertFalse(r["autoApproved"] or r["autoExecuted"])
        self.assertEqual(r["compileRefs"], [])
        self.assertEqual(r["artifacts"][0]["status"], "draft")

    def test_output_round_trips_through_existing_sva_extractor(self):
        r = conv.convert(PATTERN, {"CP-01": B1, "CP-04": B4})
        src = ("module m(input logic clk, rst_n, full, wr_en, rd_en, wr_accept, rd_accept);\n"
               + "\n".join(a["text"] for a in r["artifacts"]) + "\nendmodule\n").encode()
        rows = {x["name"]: x for x in sva.inspect_bytes(src)["items"]}
        self.assertEqual(set(rows), {"a_CP_01", "a_CP_04"})
        rel = timing.interpret(rows["a_CP_01"])["relation"]
        self.assertEqual((rel["operator"], rel["consequentEdgeOffset"]), ("|->", 0))
        self.assertIn("!wr_accept", rows["a_CP_01"]["components"]["consequent"]["text"])
        later = copy.deepcopy(PATTERN)
        later["expected"][0]["timing"] = "sample[n+1]"
        basis = dict(B1["timingBasis"], checkpointTiming="sample[n+1]", offset=1)
        nxt = conv.convert(later, {"CP-01": dict(B1, offset=1, timingBasis=basis)})["artifacts"][0]["text"]
        self.assertIn("|=>", nxt)

    def test_reset_polarity_and_clock_edge_are_explicit(self):
        basis = dict(B1["timingBasis"], clockEdge="negedge", resetActive=1)
        text = conv.convert(PATTERN, {"CP-01": dict(B1, timingBasis=basis)})["artifacts"][0]["text"]
        self.assertIn("negedge clk", text)
        self.assertIn("!rst_n &&", text)
        self.assertFalse(conv.convert(PATTERN, {"CP-01": dict(B1, offset=1)})["artifacts"])

    def test_post_timing_is_unsupported_not_converted(self):
        r = conv.convert(PATTERN, {"CP-05": dict(BIND, result=[{"signal": "occupancy", "value": 1}])})
        self.assertEqual(r["artifacts"], [])
        self.assertEqual(r["status"], "unsupported" if not r["needsInput"] else "needs_input")
        self.assertIn("post", r["unsupported"][0]["reason"])

    def test_invalid_inputs_rejected(self):
        bad = [dict(B1, antecedent=[{"signal": "a b; $fatal", "value": 1}]),
               dict(B1, result=[{"signal": "rd_accept", "value": 1}]),
               dict(B1, result=[{"signal": "wr_accept", "value": True}]),
               dict(B1, result=[{"signal": "wr_accept", "value": 2}]),
               dict(B1, resetSignal="assert"),
               dict(B1, offset=2), dict(B1, inputsStable=False), dict(B1, clock="c;x")]
        for b in bad:
            r = conv.convert(PATTERN, {"CP-01": b})
            self.assertEqual(r["artifacts"], [], b)
            self.assertEqual(r["unmappedCheckpointRefs"][0], "CP-01")

    def test_unresolved_stimulus_ref_and_collision(self):
        p = copy.deepcopy(PATTERN)
        p["expected"][0]["stimulusRef"] = "ST-99"
        self.assertEqual(conv.convert(p, {"CP-01": B1})["artifacts"], [])
        p = copy.deepcopy(PATTERN)
        p["expected"][3]["id"] = "CP_01"
        p["expected"][3]["observables"] = ["wr_accept"]
        r = conv.convert(p, {"CP-01": B1, "CP_01": B1})
        self.assertEqual(len(r["artifacts"]), 1)
        self.assertIn("colliding", r["unsupported"][0]["reason"])

    def test_observation_and_per_checkpoint_precondition_refs(self):
        r = conv.convert(PATTERN, {"CP-01": B1, "CP-04": dict(B4, preconditionRefs=["PRE-01"])})
        s1, s4 = (a["sourceMap"] for a in r["artifacts"])
        self.assertEqual(s1["observationRefs"], ["wr_accept"])
        self.assertEqual(s4["observationRefs"], ["wr_accept", "rd_accept"])
        self.assertEqual((s1["checkpointPreconditionRefs"], s1["preconditionsMappedPerCheckpoint"]),
                         (["PRE-01"], True))
        self.assertEqual((s4["checkpointPreconditionRefs"], s4["preconditionsMappedPerCheckpoint"]),
                         (["PRE-01"], True))

    def test_unresolved_precondition_ref_rejected(self):
        for bad in (["PRE-99"], "PRE-01"):
            r = conv.convert(PATTERN, {"CP-01": dict(B1, preconditionRefs=bad)})
            self.assertEqual(r["artifacts"], [])
            self.assertIn("preconditionRefs", r["unsupported"][0]["reason"])

    def test_unconverted_observation_is_explicit_and_not_mapped(self):
        r = conv.convert(PATTERN, {"CP-04": B4})
        self.assertEqual(len(r["artifacts"]), 1)
        self.assertEqual(r["artifacts"][0]["status"], "draft")
        self.assertEqual([u for u in r["unconvertedSyntax"] if u.get("checkpointRef") == "CP-04"
                          and u.get("field") == "observables"],
                         [dict(checkpointRef="CP-04", field="observables", text="wr_accept")])
        self.assertIn("CP-04", r["unmappedCheckpointRefs"])
        self.assertEqual(r["status"], "partial")

    def test_fully_covered_observables_are_mapped(self):
        full = dict(BIND, result=[{"signal": "wr_accept", "value": 0}, {"signal": "rd_accept", "value": 1}])
        r = conv.convert(PATTERN, {"CP-04": full})
        self.assertEqual([u for u in r["unconvertedSyntax"] if u.get("checkpointRef") == "CP-04"
                          and u.get("field") == "observables"], [])
        self.assertNotIn("CP-04", r["unmappedCheckpointRefs"])

    def test_rejected_checkpoint_keeps_stimulus_observation_and_precondition_ids(self):
        r = conv.convert(PATTERN, {"CP-01": dict(B1, preconditionRefs=[])})
        self.assertEqual(r["needsInput"][0]["stimulusRef"], "ST-01")
        self.assertEqual(r["needsInput"][0]["observationRefs"], ["wr_accept"])
        self.assertEqual(r["needsInput"][0]["preconditionRefs"], ["PRE-01"])

    def test_unconverted_items_listed_for_single_binding(self):
        r = conv.convert(PATTERN, {"CP-01": B1})
        self.assertIn(dict(preconditionRef="PRE-01", field="text", text="満杯、reset解除"), r["unconvertedSyntax"])
        self.assertIn(dict(stimulusRef="ST-01", field="action", text="wr_en=1, rd_en=1"), r["unconvertedSyntax"])
        self.assertIn(dict(stimulusRef="ST-01", field="event", text="posedge clk sequence"), r["unconvertedSyntax"])
        self.assertIn(dict(checkpointRef="CP-02", field="expected", text="wr_ptr保持"), r["unconvertedSyntax"])
        self.assertIn(dict(checkpointRef="CP-02", field="observables", text="wr_ptr"), r["unconvertedSyntax"])
        self.assertFalse([u for u in r["unconvertedSyntax"]
                          if u.get("checkpointRef") == "CP-01" and u.get("field") == "expected"])

    def test_stimulus_ledger_lists_referencing_checkpoints(self):
        r = conv.convert(PATTERN, {})
        self.assertEqual(r["stimulusLedger"], [dict(stimulusRef="ST-01", checkpointRefs=["CP-01", "CP-02", "CP-03", "CP-04", "CP-05"])])

    def test_missing_reset_binding_needs_input(self):
        no_key = {k: v for k, v in B1.items() if k != "resetSignal"}
        for b in (no_key, dict(B1, resetSignal=None)):
            r = conv.convert(PATTERN, {"CP-01": b})
            self.assertEqual((r["status"], r["artifacts"]), ("needs_input", []))
            self.assertEqual(r["needsInput"][0]["checkpointRef"], "CP-01")
            self.assertIn("reset", r["needsInput"][0]["reason"])

    def test_bound_reset_is_in_antecedent(self):
        r = conv.convert(PATTERN, {"CP-01": B1})
        self.assertIn("(rst_n && full && wr_en && rd_en)", r["artifacts"][0]["text"])

    def test_no_bindings_needs_input_and_pattern_untouched(self):
        before = json.dumps(PATTERN, sort_keys=True)
        r = conv.convert(PATTERN, {})
        self.assertEqual((r["status"], r["artifacts"]), ("needs_input", []))
        self.assertEqual(json.dumps(PATTERN, sort_keys=True), before)


if __name__ == "__main__":
    unittest.main()
