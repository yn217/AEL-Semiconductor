import copy
import unittest

from sael.analysis.rtl_intent_extraction import extract, validate_evidence


class RtlIntentBoundaryPairs(unittest.TestCase):
    def run_source(self, sources, **kw):
        return extract(sources, snapshot_id="S", profile_id="P", **kw)

    def test_AI_84_02_03_cursor_rejects_changed_source_or_profile(self):
        sources = {"a.sv": "module a(input c,input d,output reg q); always_ff @(posedge c) q <= d; endmodule",
                   "b.sv": "module b(input d,output q); assign q = d; endmodule"}
        part = self.run_source(sources, budget=1)
        self.assertEqual(part["status"], "partial")
        self.assertEqual(self.run_source(sources, resume=part["cursor"])["status"], "complete")
        changed = dict(sources, **{"b.sv": sources["b.sv"] + "\n"})
        with self.assertRaises(ValueError):
            self.run_source(changed, resume=part["cursor"])
        with self.assertRaises(ValueError):
            extract(sources, snapshot_id="S", profile_id="Q", resume=part["cursor"])

    def test_RTL_D02_register_and_wire_have_different_timing(self):
        template = "module t(input c,input d,output reg q); %s endmodule"
        seq = self.run_source({"t.sv": template % "always_ff @(posedge c) q <= d;"})
        comb = self.run_source({"t.sv": template % "assign q = d;"})
        self.assertEqual({c["timing"] for c in seq["candidates"]}, {"nba"})
        self.assertEqual({c["timing"] for c in comb["candidates"]}, {"comb"})
        blocking = self.run_source({"t.sv": template % "always @(posedge c) q = d;"})
        self.assertEqual({c["timing"] for c in blocking["candidates"]}, {"unknown"})

    def test_RTL_D04_blackbox_becomes_available_only_with_definition(self):
        top = "module top(input d,output q); leaf u(.d(d),.q(q)); endmodule"
        missing = self.run_source({"top.sv": top})
        present = self.run_source({"top.sv": top,
            "leaf.sv": "module leaf(input d,output q); assign q = d; endmodule"})
        self.assertNotEqual(missing["coverage"], "complete")
        self.assertTrue(any("blackbox" in str(x).lower() for x in missing["limitations"]))
        self.assertTrue(present["candidates"])
        self.assertFalse(any("blackbox" in str(x).lower() for x in present["limitations"]))

    def test_RTL_D06_span_tampering_is_rejected(self):
        sources = {"a.sv": "module a(input d,output q); assign q = d; endmodule"}
        candidate = self.run_source(sources)["candidates"][0]
        self.assertTrue(validate_evidence(candidate, sources, "S")["accepted"])
        changed = copy.deepcopy(candidate)
        changed["sourceSpans"][0]["end"] = -1
        self.assertFalse(validate_evidence(changed, sources, "S")["accepted"])
        changed = copy.deepcopy(candidate)
        changed["sourceSpans"][0]["start"] += 1
        self.assertFalse(validate_evidence(changed, sources, "S")["accepted"])
