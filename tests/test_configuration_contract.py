"""docs/44 9.4: profile difference of parameters, widths, instances, obligations and evidence (CFG-D01/D02/D04, 44-AT-03/05)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import configuration_contract as cc
import elaboration

SOURCE = """module ptr #(parameter int DEPTH = 4) (input logic clk, output logic [(DEPTH>1?$clog2(DEPTH):1)-1:0] wp);
  assign wp = '0;
endmodule
module top #(parameter int DEPTH = 4) (input logic clk);
  logic [(DEPTH>1?$clog2(DEPTH):1)-1:0] w;
  ptr #(.DEPTH(DEPTH)) u (.clk(clk), .wp(w));
  if (DEPTH > 2) begin : big
    logic extra;
  end
endmodule
"""


def elaborate(depth):
    data = dict(sources=[dict(id="A", path="rtl/top.sv", text=SOURCE)], includes=[], tops=["top"], defines={},
                parameters={"DEPTH": depth}, includeDirs=[])
    return elaboration.compile_profile(data)


def side(profile, depth, obligations=(), runs=(), elab="run"):
    return dict(snapshotId="s" + profile, profileId=profile, profile=dict(parameterOverrides={"DEPTH": depth}),
                elaboration=elaborate(depth) if elab == "run" else elab, obligations=list(obligations), runs=list(runs))


def ob(oid, profile, applicability="applicable"):
    return dict(id=oid, profileId=profile, applicability=applicability)


class ConfigurationContract(unittest.TestCase):
    def test_port_width(self):
        self.assertEqual(cc.port_width("logic"), 1)
        self.assertEqual(cc.port_width("logic[1:0]"), 2)
        self.assertEqual(cc.port_width("logic[3:0][7:0]"), 32)
        self.assertIsNone(cc.port_width("my_pkg::t"))
        self.assertIsNone(cc.port_width(None))

    def test_depth_1_to_3_changes_parameter_and_pointer_width(self):
        result = cc.diff(side("p1", 1), side("p3", 3))
        self.assertEqual(result["status"], "compared")
        changed = {(r["path"], r["name"]): r for r in result["parameters"]}
        self.assertEqual((changed[("top", "DEPTH")]["base"], changed[("top", "DEPTH")]["target"]), ("1", "3"))
        self.assertEqual(changed[("top", "DEPTH")]["baseOrigin"], "override")
        self.assertEqual(changed[("top.u", "DEPTH")]["baseOrigin"], "unknown")
        wp = next(w for w in result["widths"] if w["path"] == "top.u" and w["port"] == "wp")
        self.assertEqual((wp["baseWidth"], wp["targetWidth"]), (1, 2))

    def test_same_profile_has_no_difference(self):
        result = cc.diff(side("a", 3), side("b", 3))
        self.assertEqual((result["parameters"], result["widths"]), ([], []))

    def test_unelaborated_side_is_unknown_not_equal(self):
        for bad in (None, dict(status="error", items=[]), dict(status="limit", items=[], truncated=True)):
            result = cc.diff(side("a", 3), side("b", 3, elab=bad))
            self.assertEqual(result["status"], "unknown")
            self.assertIn("target", result["reason"])

    def test_unparsable_width_is_unknown(self):
        a, b = side("a", 3), side("b", 3)
        b["elaboration"]["items"][0]["ports"][0]["type"] = "pkg::clk_t"
        widths = cc.diff(a, b)["widths"]
        self.assertEqual(widths[0]["change"], "unknown")
        self.assertIsNone(widths[0]["targetWidth"])

    def test_obligation_and_evidence_never_cross_profiles(self):
        runs = [dict(id="R1", profileId="a", freshness="current"), dict(id="R2", profileId="b", freshness="stale")]
        base = side("a", 3, [ob("O1", "a"), ob("O2", "a"), ob("O4", "a")], runs)
        target = side("b", 3, [ob("O1", "b"), ob("O3", "b", "undecided"), ob("O4", "b", "NA")], runs)
        got = {o["id"]: (o["base"], o["target"]) for o in cc.diff(base, target)["obligations"]}
        self.assertEqual(got["O1"], ("runPresent", "notExecuted"))
        self.assertEqual(got["O2"], ("runPresent", "unknown"))
        self.assertEqual(got["O3"], ("unknown", "undecided"))
        self.assertEqual(got["O4"], ("runPresent", "notApplicable"))
        evidence = cc.diff(base, target)["evidence"]
        self.assertEqual([(e["id"], e["counts"]) for e in evidence], [("R2", False)])

    def test_legal_but_unverified_profile_is_not_executed(self):
        target = side("b", 3, [ob("O1", "b")], [])
        self.assertEqual(cc.diff(side("a", 3), target)["obligations"][0]["target"], "notExecuted")

    def test_instances_added_and_unselected(self):
        a, b = side("a", 1), side("b", 3)
        a["elaboration"]["items"].append(dict(path="top.extra", parent="top", module="x", parameters={}, ports=[], portCount=0))
        result = cc.diff(a, b)
        self.assertEqual(result["instances"]["removed"], ["top.extra"])
        self.assertEqual(cc.diff(b, a)["instances"]["added"], ["top.extra"])
        self.assertEqual(cc.diff(b, a)["instances"]["unselected"], ["top.big"])
        self.assertEqual(cc.diff(a, b)["instances"]["unselected"], [])
        c = side("c", 1)
        self.assertEqual([u["path"] for u in c["elaboration"]["unselected"]], ["top.big"])
        self.assertEqual(cc.diff(b, c)["instances"]["unselected"], ["top.big"])

    def test_partial_when_unresolved(self):
        a, b = side("a", 3), side("b", 3)
        b["elaboration"]["unresolved"] = [dict(kind="package", name="p")]
        self.assertTrue(cc.diff(a, b)["partial"])
        self.assertFalse(cc.diff(a, side("c", 3))["partial"])


if __name__ == "__main__":
    unittest.main()
