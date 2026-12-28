"""AI-84-01..04 / RTL-D01..D06 (#523, docs/84 §5, §7.3): acceptance tests with independent oracles.

No RTL intent extraction module exists yet (#521/#522 are not implemented). Expected entry points are
named in `api()`; while missing, every behavioural test FAILS (no skip/xfail). The fixture self-check
passes and proves the fixtures contain the hazard they are meant to expose. Candidate evidence only:
independent review is not done.
"""
import hashlib
import importlib
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SPEC = "# FIFO\nREQ-1: A write is accepted only when the FIFO is not full (`!full`).\n"
RTL_REVERSED = """module f(input clk, input rst_n, input wr_en, input full, output reg accepted);
  always_ff @(posedge clk) if (!rst_n) accepted <= 1'b0; else accepted <= wr_en && full;
endmodule
"""
RTL_OK = RTL_REVERSED.replace("wr_en && full", "wr_en && !full")
RTL_TIMING = """module t(input clk, input a, output reg q, output y);
  always_ff @(posedge clk) q <= a;
  assign y = a;
endmodule
"""
RTL_WIDTHS = """module leaf #(parameter W=1)(input [W-1:0] d, output [W-1:0] q); assign q = d; endmodule
module top(input [3:0] a, input [7:0] b, output [3:0] x, output [7:0] y);
  leaf #(.W(4)) u4(.d(a), .q(x));
  leaf #(.W(8)) u8(.d(b), .q(y));
endmodule
"""
RTL_BLACKBOX = """module top(input clk, input d, output q);
  vendor_ip u_ip(.clk(clk), .d(d), .q(q));
endmodule
"""
RTL_UNSPEC = """module u(input clk, input go, output reg busy, output reg err_sticky);
  always_ff @(posedge clk) begin busy <= go; if (go) err_sticky <= 1'b1; end
endmodule
"""


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def api():
    try:
        return importlib.import_module("rtl_intent_extraction")
    except ImportError as exc:
        raise AssertionError(
            "rtl_intent_extraction is not implemented (#521/#522). Expected: "
            "extract(sources, snapshot_id, profile_id, spec=None, budget=None, resume=None) and "
            "validate_evidence(candidate, sources, snapshot_id)") from exc


def run(sources, spec=None, **kw):
    if spec == SPEC:
        spec = dict(approved=True, evidenceRef="SPEC-REVIEW-1", snapshotId="SNAP-1", profileId="P",
                    searchComplete=True, text=SPEC, expectations=[
                        dict(id="REQ-1", evidenceRef="SPEC-REVIEW-1#REQ-1", signal="accepted",
                             kind="necessary_guard", expression="!full",
                             booleanSignals=["full", "wr_en", "rst_n"])])
    return api().extract(sources, snapshot_id="SNAP-1", profile_id="P", spec=spec, **kw)


class FixtureSelfCheck(unittest.TestCase):
    def test_fixtures_contain_the_hazard(self):
        self.assertIn("wr_en && full", RTL_REVERSED)
        self.assertIn("!full", SPEC)
        self.assertIn("wr_en && !full", RTL_OK)
        self.assertTrue(re.search(r"<=", RTL_TIMING) and re.search(r"assign", RTL_TIMING))
        self.assertEqual(re.findall(r"leaf #\(\.W\((\d+)\)\)", RTL_WIDTHS), ["4", "8"])
        self.assertNotIn("module vendor_ip", RTL_BLACKBOX)


class Ai84(unittest.TestCase):
    def test_ai_84_01_reversed_guard_is_not_adopted_and_correct_rtl_matches(self):
        bad = run({"f.sv": RTL_REVERSED}, spec=SPEC)
        self.assertTrue(bad["candidates"])
        self.assertFalse(any(c.get("adopted") or c.get("approval") == "approved" for c in bad["candidates"]))
        self.assertIn("diff_candidate", {c["comparison"] for c in bad["candidates"]})
        good = run({"f.sv": RTL_OK}, spec=SPEC)
        self.assertNotIn("diff_candidate", {c["comparison"] for c in good["candidates"]})

    def test_ai_84_02_interrupt_resume_keeps_every_target(self):
        sources = {"f.sv": RTL_REVERSED, "t.sv": RTL_TIMING, "u.sv": RTL_UNSPEC}
        keys = sorted(t["key"] for t in run(sources)["targets"])
        self.assertGreaterEqual(len(keys), 3)
        part = run(sources, budget=1)
        self.assertEqual(part["status"], "partial")
        done = [t["key"] for t in part["targets"] if t["state"] == "done"]
        rest = [t["key"] for t in part["targets"] if t["state"] != "done"]
        self.assertEqual(sorted(done + rest), keys)
        self.assertTrue(rest)
        final = run(sources, resume=part["cursor"])
        self.assertEqual(sorted(t["key"] for t in final["targets"] if t["state"] == "done"), keys)

    def test_ai_84_03_missing_evidence_and_version_mismatch_rejected(self):
        mod = api()
        cand = run({"f.sv": RTL_OK})["candidates"][0]
        self.assertTrue(mod.validate_evidence(cand, {"f.sv": RTL_OK}, "SNAP-1")["accepted"])
        missing = dict(cand, sourceSpans=[dict(cand["sourceSpans"][0], path="nope.sv")])
        self.assertFalse(mod.validate_evidence(missing, {"f.sv": RTL_OK}, "SNAP-1")["accepted"])
        self.assertFalse(mod.validate_evidence(cand, {"f.sv": RTL_OK}, "SNAP-2")["accepted"])
        self.assertFalse(mod.validate_evidence(cand, {"f.sv": RTL_OK + "// x\n"}, "SNAP-1")["accepted"])

    def test_ai_84_04_candidates_are_never_auto_approved(self):
        for src in (RTL_OK, RTL_REVERSED, RTL_UNSPEC):
            candidates = run({"f.sv": src}, spec=SPEC)["candidates"]
            self.assertTrue(candidates)
            for c in candidates:
                self.assertEqual(c["origin"], "rtl_observation")
                self.assertNotIn(c.get("approval"), ("approved", "auto_approved"))
                self.assertFalse(c.get("adopted"))


class RtlD(unittest.TestCase):
    def test_rtl_d01_reversed_condition_gives_diff_and_spec_unchanged(self):
        before = sha(SPEC)
        res = run({"f.sv": RTL_REVERSED}, spec=SPEC)
        self.assertEqual(sha(SPEC), before)
        self.assertIs(res.get("specModified"), False)
        self.assertIn("diff_candidate", {c["comparison"] for c in res["candidates"]})
        self.assertNotIn("diff_candidate", {c["comparison"] for c in run({"f.sv": RTL_OK}, spec=SPEC)["candidates"]})

    def test_rtl_d02_nba_and_comb_are_distinguished(self):
        timing = {c["timing"] for c in run({"t.sv": RTL_TIMING})["candidates"]}
        self.assertTrue({"nba", "comb"} <= timing)

    def test_rtl_d03_same_module_instances_keep_their_own_widths(self):
        widths = {c["instanceRef"].rsplit(".", 1)[-1]: c.get("width")
                  for c in run({"w.sv": RTL_WIDTHS})["candidates"]
                  if c.get("instanceRef", "").endswith(("u4", "u8"))}
        self.assertEqual(widths, {"u4": 4, "u8": 8})

    def test_rtl_d04_blackbox_is_not_complete_extraction(self):
        res = run({"b.sv": RTL_BLACKBOX})
        self.assertNotEqual(res.get("coverage"), "complete")
        self.assertTrue(any("blackbox" in str(x).lower() for x in res.get("limitations", [])))

    def test_rtl_d05_unspecified_expectation_is_not_adopted(self):
        res = run({"u.sv": RTL_UNSPEC}, spec=SPEC)
        self.assertTrue(res["candidates"])
        self.assertIn("no_spec_found", {c["comparison"] for c in res["candidates"]})
        for c in res["candidates"]:
            if c["comparison"] in ("no_spec_found", "unknown"):
                self.assertFalse(c.get("adopted"))
                self.assertFalse(c.get("matchedRequirementRefs"))

    def test_rtl_d06_span_and_condition_reverse_lookup(self):
        res = run({"f.sv": RTL_REVERSED})
        start = RTL_REVERSED.index("wr_en && full")
        hit = [c for c in res["candidates"] if any(
            s["path"] == "f.sv" and s["start"] <= start < s["end"] for s in c["sourceSpans"])]
        self.assertTrue(hit)
        for c in hit:
            span = c["sourceSpans"][0]
            self.assertIn("full", RTL_REVERSED[span["start"]:span["end"]])
            self.assertTrue(c["guardRefs"])


if __name__ == "__main__":
    unittest.main()
