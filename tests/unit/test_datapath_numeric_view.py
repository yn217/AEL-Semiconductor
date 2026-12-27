import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import datapath_numeric as dn

S, P = "a" * 64, "rtl"


def fmt(i, width, profile=P):
    return dict(id=i, snapshotId=S, profileId=profile, width=width)


class NumericViewTests(unittest.TestCase):
    def test_widths_expression_and_reference_model(self):
        v = dn.numeric_view(
            S, P, [fmt("FA", 8), fmt("FY", 18)],
            [dict(id="OP1", snapshotId=S, profileId=P, operandRefs=["FA"], resultRef="FY",
                  mathDefinition="sum(a*b)", referenceModelRef="unknown", anchor=dict(id="AN1"))],
            [dict(id="ST1", snapshotId=S, profileId=P, operation="MAC", inputRefs=["FA"], outputRefs=["FY"])])
        self.assertEqual(v["status"], "ok")
        self.assertEqual(v["stages"][0]["widths"], {"FA": 8, "FY": 18})
        op = v["operations"][0]
        self.assertEqual((op["operandWidths"], op["resultWidth"], op["expression"]), ({"FA": 8}, 18, "sum(a*b)"))
        self.assertEqual(op["referenceModelRef"], "unknown")
        self.assertEqual(op["unresolved"], ["intermediateFormats", "rounding", "overflowPolicy", "exceptionPolicy",
                                            "referenceModelRef"])
        self.assertEqual((op["rounding"], op["overflowPolicy"]), ("unknown", "unknown"))

    def test_unresolved_ref_and_unknown_width_stay_unknown(self):
        v = dn.numeric_view(S, P, [dict(id="FA", snapshotId=S, profileId=P, width="unknown")],
                            [dict(id="OP1", snapshotId=S, profileId=P, operandRefs=["FA", "NOPE"], resultRef="NOPE")],
                            [dict(id="ST1", snapshotId=S, profileId=P, inputRefs=["FA"], outputRefs=[])])
        self.assertEqual(v["operations"][0]["operandWidths"], {"FA": "unknown", "NOPE": "unknown"})
        self.assertEqual(v["operations"][0]["resultWidth"], "unknown")
        self.assertEqual(v["operations"][0]["expression"], "unknown")
        self.assertEqual(v["stages"][0]["status"], "unknown")

    def test_other_profile_or_snapshot_is_excluded_not_merged(self):
        v = dn.numeric_view(S, P, [fmt("FA", 8), fmt("FB", 4, profile="gate"),
                                   dict(id="FC", snapshotId="b" * 64, profileId=P, width=2)], [], [])
        self.assertEqual(v["excluded"], 2)
        self.assertEqual(v["status"], "ok")

    def test_record_without_snapshot_is_excluded_not_treated_as_current(self):
        v = dn.numeric_view(S, P, [dict(id="FA", profileId=P, width=8)],
                            [dict(id="OP1", profileId=P, operandRefs=["FA"], resultRef="FA")], [])
        self.assertEqual(v["excluded"], 2)
        self.assertEqual(v["status"], "unknown")

    def test_specified_rounding_and_overflow_are_shown(self):
        v = dn.numeric_view(S, P, [fmt("FA", 8)],
                            [dict(id="OP1", snapshotId=S, profileId=P, operandRefs=["FA"], resultRef="FA",
                                  mathDefinition="a", rounding="nearest-even", overflowPolicy="saturate",
                                  exceptionPolicy="none", intermediateFormats=["FA"], referenceModelRef="RM1")], [])
        op = v["operations"][0]
        self.assertEqual((op["rounding"], op["overflowPolicy"]), ("nearest-even", "saturate"))
        self.assertEqual(op["rules"], [{"name": "rounding", "value": "nearest-even"},
                                       {"name": "overflowPolicy", "value": "saturate"}])
        self.assertEqual(op["unresolved"], [])

    def test_unlisted_stage_refs_are_unknown_not_split(self):
        v = dn.numeric_view(S, P, [fmt("FA", 8)], [],
                            [dict(id="ST1", snapshotId=S, profileId=P, inputRefs="FA", outputRefs=["FA"])])
        self.assertEqual(v["stages"][0]["widths"], {"FA": 8})
        self.assertEqual(v["stages"][0]["status"], "unknown")

    def test_only_other_profile_is_unknown(self):
        v = dn.numeric_view(S, P, [fmt("FA", 8, profile="gate")], [], [])
        self.assertEqual(v["status"], "unknown")
        self.assertEqual(v["excluded"], 1)
        self.assertEqual(v["stages"], [])

    def test_empty_is_unknown(self):
        self.assertEqual(dn.numeric_view(S, P, [], [], [])["status"], "unknown")

    def test_malformed_operand_refs_do_not_raise(self):
        v = dn.numeric_view(S, P, [fmt("FA", 8)],
                            [dict(id="OP1", snapshotId=S, profileId=P, operandRefs="unknown", resultRef="unknown")], [])
        self.assertEqual(v["operations"][0]["operandWidths"], {})

    def test_stage_timing_and_operand_data_types_are_listed(self):
        fa = dict(fmt("FA", 8), signed=True, encoding="twos", scale=1)
        v = dn.numeric_view(S, P, [fa], [dict(id="OP1", snapshotId=S, profileId=P, operandRefs=["FA", "NOPE"],
                                                resultRef="FA")],
                            [dict(id="ST1", snapshotId=S, profileId=P, operation="mul", inputRefs=["FA"],
                                  outputRefs=["FA"], latency=3, ii=1, stallRule="hold", acceptEvent="valid")])
        stage = v["stages"][0]
        self.assertEqual((stage["timing"]["latency"], stage["timing"]["ii"], stage["timing"]["stallRule"]),
                         (3, 1, "hold"))
        self.assertEqual(stage["timing"]["flushRule"], "unknown")
        self.assertEqual(set(stage["timing"]), set(dn.TIMING_FIELDS))
        self.assertEqual(stage["dataTypes"]["FA"]["signed"], True)
        self.assertEqual(stage["dataTypes"]["FA"]["laneCount"], "unknown")
        self.assertEqual(set(stage["dataTypes"]["FA"]), set(dn.DATA_TYPE_FIELDS))
        op = v["operations"][0]
        self.assertEqual(op["operandDataTypes"]["FA"]["encoding"], "twos")
        self.assertEqual(op["operandDataTypes"]["NOPE"]["width"], "unknown")
        self.assertEqual(op["resultDataType"]["width"], 8)

    def test_missing_or_non_mapping_format_gives_unknown_data_type(self):
        self.assertEqual(dn.data_type("NOPE", {})["signed"], "unknown")
        self.assertEqual(dn.data_type(None, {})["width"], "unknown")
        self.assertEqual(dn.data_type("FA", {"FA": "bad"})["width"], "unknown")

    def test_review_state_is_shown_and_missing_is_unknown(self):
        v = dn.numeric_view(S, P, [fmt("FA", 8)],
                            [dict(id="OP1", snapshotId=S, profileId=P, operandRefs=["FA"], resultRef="FA",
                                  reviewState="approved"),
                             dict(id="OP2", snapshotId=S, profileId=P, operandRefs=["FA"], resultRef="FA")],
                            [dict(id="ST1", snapshotId=S, profileId=P, inputRefs=["FA"], outputRefs=["FA"],
                                  reviewState="candidate")])
        self.assertEqual(v["stages"][0]["reviewState"], "candidate")
        self.assertEqual(v["operations"][0]["reviewState"], "approved")
        self.assertEqual(v["operations"][1]["reviewState"], "unknown")

    def test_float_scope_is_never_reported_as_ieee(self):
        fa = dict(fmt("FA", 32), floatFormat="binary32", specialValues="ieee", ftz=False)
        v = dn.numeric_view(S, P, [fa, fmt("FB", 8)],
                            [dict(id="OP1", snapshotId=S, profileId=P, operandRefs=["FA"], resultRef="FA"),
                             dict(id="OP2", snapshotId=S, profileId=P, operandRefs=["FB"], resultRef="FB")], [])
        self.assertEqual(v["operations"][0]["floatScope"]["status"], "unknown")
        self.assertEqual(v["operations"][0]["floatScope"]["reason"], "no adopted float scope")
        self.assertEqual(v["operations"][1]["floatScope"], {"status": "unknown", "reason": "float format not stated"})

    def test_timing_reduction_and_rounding_point_are_listed(self):
        v = dn.numeric_view(S, P, [fmt("FA", 8)], [],
                            [dict(id="ST1", snapshotId=S, profileId=P, reductionOrder="tree",
                                  roundingPoint="after-sum")])
        self.assertEqual(v["stages"][0]["timing"]["reductionOrder"], "tree")
        self.assertEqual(v["stages"][0]["timing"]["roundingPoint"], "after-sum")
        self.assertEqual(v["stages"][0]["timing"]["latency"], "unknown")


class ApiAndViewerWiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        self.assertIn("/api/datapath-numeric/{snapshot}", spec["paths"])
        self.assertIn("/api/datapath-numeric/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_imports_viewer_module(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/datapath-numeric.mjs", app)

    def test_node_viewer_test(self):
        r = subprocess.run(["node", str(ROOT / "tests/datapath_numeric.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
