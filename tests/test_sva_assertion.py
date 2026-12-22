from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sva_adapter as sva
import sva_assertion as timing

SRC = b"""module m(input logic clk, rst, a, b, c);
  a_same: assert property (@(posedge clk) disable iff (rst) a |-> b);
  a_next: assert property (@(posedge clk) a |=> b);
  a_seq: assert property (@(posedge clk) (a ##2 b) |-> c);
  a_seq_next: assume property (@(posedge clk) (a ##1 b) |=> c);
  a_samp: assert property (@(posedge clk) $rose(a) |=> $stable(b));
  a_noclk: assert property (a |-> b);
  a_ovl: assert property (@(posedge clk) a #-# b);
  a_plain: cover property (@(posedge clk) a);
endmodule
bind m chk u_chk(.clk(clk));
"""


def rows():
    return {r["name"] or r["kind"]: r for r in sva.inspect_bytes(SRC)["items"]}


def run(name):
    return timing.interpret(rows()[name])


class SvaTimingTests(unittest.TestCase):
    def test_overlap_vs_nonoverlap(self):
        same, nxt = run("a_same")["relation"], run("a_next")["relation"]
        self.assertEqual((same["consequentEdgeOffset"], same["consequentEdge"]), (0, "same_edge_as_base"))
        self.assertEqual((nxt["consequentEdgeOffset"], nxt["consequentEdge"]), (1, "next_edge_after_base"))
        self.assertEqual(same["antecedentShape"], "single_cycle_syntax")
        self.assertEqual(same["base"], "antecedent_sample_edge")

    def test_sequence_antecedent_uses_end(self):
        for name, offset in (("a_seq", 0), ("a_seq_next", 1)):
            rel = run(name)["relation"]
            self.assertEqual(rel["antecedentShape"], "sequence")
            self.assertEqual(rel["base"], "antecedent_sequence_end")
            self.assertEqual(rel["consequentEdgeOffset"], offset)

    def test_separate_spans(self):
        spans = run("a_same")["spans"]
        for key in ("clocking", "disableIff", "antecedent", "consequent"):
            self.assertIsNotNone(spans[key], key)
        texts = [spans[k]["span"] for k in ("clocking", "disableIff", "antecedent", "consequent")]
        self.assertEqual(len({tuple(s.items()) for s in map(lambda s: s, texts)}), 4)
        samp = run("a_samp")["spans"]["sampledValueFunctions"]
        self.assertEqual([s["text"] for s in samp], ["$rose(a)", "$stable(b)"])

    def test_bind_is_separate(self):
        result = timing.interpret(rows()["bind"])
        self.assertEqual(result["status"], "structural")
        self.assertIsNone(result["relation"])
        self.assertEqual(result["spans"]["bindTarget"]["text"], "m")

    def test_sampling_and_reset_not_conflated(self):
        result = run("a_same")
        self.assertFalse(result["sampling"]["postNbaExpectationCheckedBySameEdgeSample"])
        self.assertFalse(result["disable"]["equivalentToSynchronousReset"])
        self.assertIsNone(run("a_next")["disable"])

    def test_unsupported_is_unknown(self):
        noclk = run("a_noclk")
        self.assertEqual(noclk["status"], "unknown")
        self.assertIsNone(noclk["relation"])
        self.assertEqual(timing.interpret(dict(kind="class", components={}))["status"], "unknown")
        self.assertEqual(timing.interpret(dict(kind="assert", components=dict(
            clock=dict(span={}, text="x"), implication="#-#")))["status"], "unknown")

    def test_no_implication_has_no_relation(self):
        result = run("a_plain")
        self.assertEqual(result["status"], "determined")
        self.assertIsNone(result["relation"])

    def test_truncated_temporal_list_is_unknown(self):
        row = dict(kind="assert", components=dict(
            clock=dict(span={}, text="x"), implication="|->", temporal=[dict(kind="X")] * 16))
        self.assertEqual(timing.interpret(row)["status"], "unknown")

    def test_missing_side_is_unknown(self):
        row = dict(kind="assert", components=dict(clock=dict(span={}, text="x"), implication="|=>"))
        self.assertEqual(timing.interpret(row)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
