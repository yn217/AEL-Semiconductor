"""RTL intent extraction (docs/84 7.2). Run: python tests/test_rtl_intent_extraction.py"""
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import rtl_intent_extraction as rie

FIFO = (ROOT / "examples/sync_fifo/rtl/sync_fifo.sv").read_text(encoding="utf8")

MODULE = """module m #(parameter int DEPTH = 4, parameter int FLAG = 1) (
  input logic clk, input logic rst_n, input logic a, input logic b,
  output logic full, output logic q, output logic err_flag);
  logic r;
  assign full = a && !b;
  always_comb begin
    q = 1'b0;
    if (a) q = b;
  end
  always_ff @(posedge clk) begin
    if (!rst_n) r <= 1'b0;
    else if (a) r <= b;
    else if (b) r <= r;
    else begin $error("x"); end
  end
endmodule
"""


def by(result, **match):
    return [c for c in result["candidates"]
            if all(c.get(k) == v or (k == "write" and v in c["writeRefs"]) for k, v in match.items() if k != "write")
            and ("write" not in match or match["write"] in c["writeRefs"])]


class EvaluatorTest(unittest.TestCase):
    def test_constants_and_unknowns(self):
        self.assertEqual(rie.evaluate("(D > 1) ? 3 : 1", {"D": 8}), 3)
        self.assertEqual(rie.evaluate("$clog2(8)"), 3)
        self.assertIsNone(rie.evaluate("x && 1"))
        self.assertIsNone(rie.evaluate("{a, b} == 2'b10", {"a": 1, "b": 0}))
        self.assertIsNone(rie.evaluate("1 / 0"))

    def test_boolean_equivalence_is_proof_only(self):
        self.assertTrue(rie.boolean_equivalent("!(a && b)", "!a || !b"))
        self.assertFalse(rie.boolean_equivalent("full", "!full"))
        self.assertIsNone(rie.boolean_equivalent("a + b", "b + a"))


@unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
class ExtractionTest(unittest.TestCase):
    def test_nba_and_comb_are_separated(self):
        result = rie.extract(MODULE)
        self.assertEqual(result["parseLevel"], "L1")
        kinds = {c["writeRefs"][0]: c["timing"] for c in result["candidates"] if c["writeRefs"]}
        self.assertEqual(kinds["r"]["kind"], "sequential")
        self.assertEqual(kinds["r"]["assignment"], "nba")
        self.assertEqual(kinds["r"]["visibility"], "next_clock_edge_for_nba")
        self.assertEqual(kinds["q"]["kind"], "combinational")
        self.assertEqual(kinds["q"]["visibility"], "same_evaluation")
        target = result["targets"][0]
        self.assertTrue(target["sequential"] and target["combinational"])
        self.assertFalse(set(target["sequential"]) & set(target["combinational"]))

    def test_roles_reset_hold_output_effect(self):
        result = rie.extract(MODULE)
        roles = {(c["writeRefs"] or c["effectRefs"])[0] + ":" + c["role"] for c in result["candidates"]}
        self.assertIn("full:output", roles)
        self.assertIn("r:reset", roles)
        self.assertIn("r:hold", roles)
        self.assertIn("r:state_update", roles)
        self.assertIn("$error:error_branch", roles)

    def test_guard_priority_and_spans_are_kept(self):
        result = rie.extract(MODULE)
        hold = [c for c in result["candidates"] if c["role"] == "hold"][0]
        entries = hold["guardRefs"]
        self.assertEqual([e["origin"] for e in entries],
                         ["preceding_condition_negated", "preceding_condition_negated", "else_if"])
        self.assertEqual([e["polarity"] for e in entries], ["false", "false", "true"])
        self.assertEqual([e["order"] for e in entries], [0, 1, 2])
        self.assertTrue(all(e["span"]["startLine"] > 0 for e in entries))
        self.assertEqual(hold["composedGuard"]["priorityBasis"], "source_order")
        self.assertEqual(hold["composedGuard"]["evaluation"], "unknown")
        self.assertIn("guard_unevaluable", hold["limitations"])

    def test_no_intent_assertion_and_no_requirement_binding(self):
        for c in rie.extract(MODULE)["candidates"]:
            self.assertEqual(c["origin"], "rtl_observation")
            self.assertEqual(c["matchedRequirementRefs"], [])
            self.assertIn("dynamic propagation and protocol intent not asserted", c["limitations"])

    def test_parameter_dependence_and_evaluation(self):
        text = """module p #(parameter int N = 4)(input logic clk, output logic y, input logic a);
          always_comb begin if (N > 2) y = a; else y = 1'b0; end endmodule"""
        base = rie.extract(text)
        first, second = base["candidates"]
        self.assertEqual(first["composedGuard"]["evaluation"], "true")
        self.assertEqual(second["composedGuard"]["evaluation"], "false")
        self.assertIn("parameter_dependent", first["tags"])
        self.assertEqual(first["parameterRefs"], ["N"])
        other = rie.extract(text, parameters={"N": 1})
        self.assertEqual(other["candidates"][0]["composedGuard"]["evaluation"], "false")

    def test_fifo_fixture_extracts_without_inventing_unknown_guards(self):
        result = rie.extract(FIFO)
        self.assertEqual(result["parseLevel"], "L1")
        occupancy = by(result, write="occupancy")
        self.assertEqual(len(occupancy), 4)
        case_entries = [e for c in occupancy for e in c["guardRefs"] if e["origin"].startswith("case")]
        self.assertTrue(case_entries)
        self.assertTrue(all(c["composedGuard"]["evaluation"] in ("unknown", "true", "false") for c in occupancy))
        self.assertIn("hold", {c["role"] for c in occupancy})
        default = [c for c in occupancy if c["role"] == "hold"][0]
        self.assertEqual(default["guardRefs"][-1]["origin"], "case_default")
        self.assertEqual(len(default["guardRefs"]), 5)
        self.assertEqual(result["targets"][0]["coveredScope"]["parameters"]["PTR_W"], 3)

    def test_error_branch_name_is_only_a_candidate(self):
        c = by(rie.extract(MODULE), write="full")[0]
        self.assertNotIn("error_branch_candidate", c["tags"])

    def test_blackbox_instance_and_generate_not_complete(self):
        text = """module t(input logic clk, input logic a, output logic y);
          sub u0 (.a(a), .y(y));
          generate if (1) begin : g assign y = a; end endgenerate
        endmodule"""
        result = rie.extract(text)
        target = result["targets"][0]
        self.assertFalse(target["complete"])
        self.assertFalse(result["complete"])
        self.assertEqual(target["coveredScope"]["instances"][0]["module"], "sub")
        self.assertFalse(target["coveredScope"]["instances"][0]["extracted"])
        self.assertIn("unexpanded_generate", target["limitations"])
        self.assertEqual(result["candidates"], [])

    def test_bad_input_reports_diagnostics(self):
        for text in ("module m(; endmodule", "`include \"x.svh\"\nmodule m; endmodule", "nothing here"):
            result = rie.extract(text)
            self.assertEqual(result["candidates"], [])
            self.assertTrue(result["diagnostics"], text)
            self.assertFalse(result["complete"])
        self.assertTrue(rie.extract(MODULE, module="missing")["diagnostics"])

    def test_reverse_lookup_between_source_and_condition(self):
        result = rie.extract(MODULE)
        spans = rie.spans_for_condition(result, "!rst_n")
        self.assertTrue(spans)
        offset = spans[0]["span"]["startByte"] + 1
        hits = rie.candidates_at(result, offset)
        self.assertTrue(any(h["guardId"] == spans[0]["guardId"] for h in hits))
        self.assertEqual(rie.candidates_at(result, 10**6), [])

    def test_wide_and_narrow_instances_stay_parameter_distinct(self):
        text = """module w #(parameter int W = 8)(input logic clk, input logic [W-1:0] d, output logic [W-1:0] q);
          always_ff @(posedge clk) if (W > 4) q <= d; endmodule"""
        wide = rie.extract(text, parameters={"W": 8})["candidates"][0]
        narrow = rie.extract(text, parameters={"W": 2})["candidates"][0]
        self.assertEqual(wide["composedGuard"]["evaluation"], "true")
        self.assertEqual(narrow["composedGuard"]["evaluation"], "false")


@unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
class SpecComparisonTest(unittest.TestCase):
    SRC = """module c(input logic clk, input logic full, input logic wr, output logic acc);
      logic r;
      assign acc = wr && !full;
      always_ff @(posedge clk) if (wr && !full) r <= 1'b1;
    endmodule"""

    def expectation(self, **kw):
        base = dict(id="REQ-1", approved=True, evidenceRef="spec#1", signal="acc", guard=None, value="wr && !full")
        base.update(kw)
        return base

    def run_compare(self, expectations, **kw):
        result = rie.extract(self.SRC)
        return result, rie.compare_with_spec(result, expectations, **kw)

    def row(self, compared, result, signal):
        cid = [c["id"] for c in result["candidates"] if signal in c["writeRefs"]][0]
        return [r for r in compared["comparisons"] if r["candidateId"] == cid][0]

    def test_equivalent_guard_matches_and_links(self):
        result, compared = self.run_compare([self.expectation(value="!(!wr || full)")])
        self.assertEqual(self.row(compared, result, "acc")["result"], "matches_candidate")
        self.assertEqual(by(result, write="acc")[0]["matchedRequirementRefs"], ["REQ-1"])

    def test_inverted_guard_is_diff_candidate_not_spec_change(self):
        result, compared = self.run_compare([self.expectation(value="wr && full")])
        row = self.row(compared, result, "acc")
        self.assertEqual(row["result"], "diff_candidate")
        self.assertEqual(set(row["classificationCandidates"]),
                         {"spec_gap", "rtl_defect", "interpretation_difference"})
        self.assertIsNone(row["classification"])
        self.assertIsNone(row["specChange"])
        self.assertIn("design_proposal", row["adoption"])

    def test_unapproved_expectation_is_ignored(self):
        for bad in (dict(approved=False), dict(evidenceRef=None), dict(approved="yes")):
            result, compared = self.run_compare([self.expectation(**bad)])
            self.assertEqual(self.row(compared, result, "acc")["result"], "no_spec_found")
            self.assertEqual(compared["ignoredExpectations"][0]["id"], "REQ-1")

    def test_unwritten_expectation_is_not_adopted(self):
        result, compared = self.run_compare([])
        self.assertTrue(all(r["result"] == "no_spec_found" for r in compared["comparisons"]))

    def test_incomplete_search_and_unknown(self):
        result, compared = self.run_compare([], search_complete=False)
        self.assertTrue(all(r["result"] == "incomplete_search" for r in compared["comparisons"]))
        result, compared = self.run_compare([self.expectation(value="wr + full > 1")])
        self.assertEqual(self.row(compared, result, "acc")["result"], "unknown")
        result, compared = self.run_compare([self.expectation(value=None)])
        self.assertEqual(self.row(compared, result, "acc")["result"], "unknown")

    def test_only_documented_results_are_used(self):
        _, compared = self.run_compare([self.expectation()])
        for row in compared["comparisons"]:
            self.assertIn(row["result"], rie.COMPARISON_RESULTS)


if __name__ == "__main__":
    unittest.main()
