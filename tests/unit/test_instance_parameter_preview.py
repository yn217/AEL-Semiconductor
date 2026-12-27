from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
import elaboration
from sael.core.instance_parameter_preview import preview_instances


SV = """module leaf #(parameter W=4) (input logic [W-1:0] a); endmodule
module top;
  leaf #(.W(8)) u();
  if (0) begin : off
    leaf absent();
  end
endmodule
"""


class InstanceParameterPreviewTest(unittest.TestCase):
    def test_real_frontend_width_and_override(self):
        data = dict(sources=[dict(id="A", path="t.sv", text=SV)], includes=[], tops=["top"],
                    defines={}, parameters={}, includeDirs=[], hasIncludes=False, includeEdges={})
        result = dict(elaboration.compile_profile(data), snapshotId="S1", profileId="P1")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        projected = preview_instances(result, snapshot_id="S1", profile_id="P1", top="top")
        leaf = next(i for i in projected["instances"] if i["displayPath"] == "top.u")
        self.assertEqual(leaf["ports"][0]["width"], {"resolved": 8, "expression": "logic [W-1:0]"})
        binding = leaf["parameters"][0]
        self.assertEqual((binding["source"], binding["value"]), ("instance_override", "8"))
        self.assertTrue(leaf["definitionId"])
        self.assertNotEqual(leaf["instanceId"], leaf["definitionId"])
        self.assertFalse(any("absent" in i["displayPath"] for i in projected["instances"]))
        self.assertTrue(projected["unselected"])

    def test_missing_width_and_wrong_scope_do_not_become_resolved(self):
        result = dict(status="elaborated", snapshotId="S1", profileId="P1", items=[
            dict(pathSegments=[dict(kind="instance", name="top")], definitionRef="A#top",
                 active=True, parameterBindings=[], ports=[
                     dict(name="a", width=dict(resolved=8, expression=None))])])
        projected = preview_instances(result, snapshot_id="S1", profile_id="P1")
        self.assertEqual(projected["instances"][0]["ports"][0]["width"],
                         dict(resolved=None, expression=None))
        self.assertEqual(result["items"][0]["ports"][0]["width"]["resolved"], 8)
        for snapshot, profile in (("S2", "P1"), ("S1", "P2")):
            stale = preview_instances(result, snapshot_id=snapshot, profile_id=profile)
            self.assertEqual((stale["status"], stale["instances"]), ("stale", []))


if __name__ == "__main__":
    unittest.main()
