from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.core.interface_analysis_preview import preview_interfaces


def fixture():
    scope = dict(baseSnapshotId="S", profileId="P", lifecycle="approved", revision=1,
                 sourceAnchorRefs=["A"])
    records = [
        dict(scope, kind="Endpoint", id="EP", instanceRef="IP1", portRef="OUT", direction="output",
             width=None, slice=None, domainRefs=["CLK"]),
        dict(scope, kind="Endpoint", id="EC", instanceRef="IP2", portRef="IN", direction="input",
             width=None, slice=None, domainRefs=["CLK"]),
        dict(scope, kind="Binding", id="B", producerRef="EP", consumerRef="EC",
             bitMappings=[dict(producerSlice=dict(lsb=0, msb=7), consumerSlice=dict(lsb=0, msb=7))]),
        dict(scope, kind="Clause", id="G", clauseKind="guarantee", predicateRef="GEX", eventRef="EV"),
        dict(scope, kind="Clause", id="A", clauseKind="assumption", predicateRef="AEX", eventRef="EV"),
    ]
    design = dict(snapshotId="S", profileId="P", ports=[
        dict(instanceRef="IP1", portRef="OUT", port=dict(direction="output", width=dict(resolved=8))),
        dict(instanceRef="IP2", portRef="IN", port=dict(direction="input", width=dict(resolved=8)))])
    links = {c: dict(snapshotId="S", profileId="P", endpointRef=e, domainRef="CLK")
             for c, e in (("G", "EP"), ("A", "EC"))}
    context = dict(snapshot="S", profile="P", event="EV", variables={"x": dict(type="Int", min=0, max=7)},
                   expressions={"GEX": "x < 4", "AEX": "x < 6"})
    return records, design, links, context


def run(records, design, links, context):
    return preview_interfaces(records, design, links, snapshot_id="S", profile_id="P", solver_context=context)


def finding(result, check):
    return next(f for f in result["results"][0]["findings"] if f["check"] == check)


class InterfaceAnalysisPreviewTest(unittest.TestCase):
    def test_real_frontend_port_evidence(self):
        import elaboration
        from sael.core.elaborated_design import from_result
        sv = ("module src(output logic [7:0] data); endmodule\n"
              "module dst(input logic [7:0] data); endmodule\n"
              "module top; src p(); dst c(); endmodule\n")
        data = dict(tops=["top"], defines={}, parameters={}, includeDirs=[], includes=[],
                    sources=[dict(id="A", path="a.sv", text=sv)])
        result = elaboration.compile_profile(data)
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        instances = {i["displayPath"]: i for i in from_result(result, top="top")["instances"]}
        records, design, links, ctx = fixture()
        design["ports"] = []
        for row, path in ((records[0], "top.p"), (records[1], "top.c")):
            instance = instances[path]
            row.update(instanceRef=instance["instanceId"], portRef="data")
            design["ports"].append(dict(instanceRef=instance["instanceId"], portRef="data",
                                        port=instance["ports"][0]))
        projected = run(records, design, links, ctx)
        self.assertEqual(finding(projected, "direction")["status"], "ok")
        self.assertEqual(finding(projected, "width")["status"], "ok")

    def test_port_evidence_and_directional_counterexample(self):
        records, design, links, ctx = fixture()
        result = run(records, design, links, ctx)
        self.assertEqual(finding(result, "width")["status"], "ok")
        self.assertEqual(finding(result, "bitMapping")["status"], "ok")
        self.assertEqual(finding(result, "contract")["status"], "ok")
        ctx["expressions"]["GEX"], ctx["expressions"]["AEX"] = "x < 6", "x < 4"
        result = run(records, design, links, ctx)
        self.assertEqual(finding(result, "contract")["status"], "mismatch")
        self.assertEqual(finding(result, "contract")["checks"][0]["solver"]["witness"], {"x": 4})

    def test_missing_or_stale_evidence_is_unknown(self):
        records, design, links, ctx = fixture()
        design["ports"][0]["port"]["width"] = None
        links["G"]["profileId"] = "other"
        result = run(records, design, links, ctx)
        self.assertEqual(finding(result, "width")["status"], "unknown")
        self.assertEqual(finding(result, "contract")["status"], "unknown")
        design["profileId"] = "other"
        self.assertEqual(run(records, design, links, ctx)["status"], "stale")


if __name__ == "__main__":
    unittest.main()
