"""Acceptance tests for docs/89 (IR-D01..D08, SYS-89-01..04).

Expected values are written from docs/89 §8.3-8.6 and tests/contracts/analysis-engine-cases.json,
not copied from implementation output. Each acceptance item has a positive case and a fault case
that the check must reject. The API names used below (semiconductor_ir.*) are a proposal and need contract review.
"""
from pathlib import Path
import importlib
import json
import re
import sys
import threading
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import elaboration
from source_index import open_source


def ir():
    try:
        return importlib.import_module("semiconductor_ir")
    except ImportError:
        raise AssertionError("semiconductor_ir is not implemented (docs/89 IR layer, #213-#216/#233)")


def elaborate(text, top="top"):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "rtl").mkdir()
        (root / "rtl/x.sv").write_text(text, encoding="utf-8")
        records = {"ART-X": dict(kind="Artifact", path="rtl/x.sv", profiles=["default"])}
        profile = dict(orderedSources=["rtl/x.sv"], includeDirs=[], topModules=[top], defines={}, parameterOverrides={})
        model = SimpleNamespace(root=root, profile="default", records=records, profiles={"default": profile},
                                sources={"ART-X": open_source(root / "rtl/x.sv")})
        return elaboration.compile_profile(elaboration.payload(model))


TWO_WIDTHS = "module leaf #(parameter W=1)(input [W-1:0] a); endmodule\n" \
             "module top; wire [7:0] x; wire [15:0] y; leaf #(.W(8)) u8(.a(x)); leaf #(.W(16)) u16(.a(y)); endmodule\n"
COLLAPSED = TWO_WIDTHS.replace(".W(16)", ".W(8)").replace("wire [15:0] y", "wire [7:0] y")
BLACKBOX = TWO_WIDTHS.replace("leaf #(.W(16)) u16(.a(y)); endmodule",
                              "leaf #(.W(16)) u16(.a(y)); missing ub(.a(x)); endmodule")


PARTIAL = "module leaf #(parameter W=1)(input [W-1:0] a); endmodule\n" \
          "module top; wire [15:0] y; leaf #(.W(8)) u8(.a(y[7:0])); leaf #(.W(16)) u16(.a(y)); endmodule\n"
PARTIAL_BLACKBOX = PARTIAL.replace("u16(.a(y)); endmodule", "u16(.a(y)); missing ub(.a(y[7:0])); endmodule")
PARTIAL_COLLAPSED = PARTIAL.replace(".W(16)", ".W(8)")
PARTIAL_SLICE_LOST = PARTIAL.replace("y[7:0]", "y")
BLACKBOX_RESOLVED = "module missing(input [7:0] a); endmodule\n" + PARTIAL_BLACKBOX


def port_width(item):
    msb, lsb = re.search(r"\[(\d+):(\d+)\]", item["ports"][0]["type"]).groups()
    return abs(int(msb) - int(lsb)) + 1


def leaf_widths(result):
    return {r["path"]: port_width(r) for r in result["items"] if r["module"] == "leaf"}


def sys_89_01_failures(result, blackbox_type):
    fails, widths = [], leaf_widths(result)
    if len(widths) != 2:
        fails.append("instance count")
    if sorted(widths.values()) != [8, 16]:
        fails.append("instance widths")
    if widths.get("top.u16", 0) <= 8:
        fails.append("partial slice")
    if blackbox_type.get("widthState") != "unknown" or blackbox_type.get("width") is not None:
        fails.append("blackbox")
    return fails


def distinction_failures(result):
    fails = []
    leaves = {r["path"]: r for r in result["items"] if r["module"] == "leaf"}
    if len(leaves) != 2:
        fails.append("instance count")
    widths = {p: port_width(r) for p, r in leaves.items() if r["ports"]}
    if sorted(widths.values()) != [8, 16]:
        fails.append("instance widths")
    u8 = (leaves.get("top.u8", {}).get("connections") or [{}])[0]
    if u8.get("formKind") != "select" or u8.get("actualWidth") != 8:
        fails.append("partial slice")
    return fails


def blackbox_failures(result):
    unresolved = [(u["kind"], u["name"]) for u in result.get("unresolved") or []]
    if result["status"] != "error" or unresolved != [("module", "missing")]:
        return ["blackbox"]
    if any(r["module"] == "missing" for r in result["items"]):
        return ["blackbox"]
    return []


def snapshot_nodes(width):
    origin = dict(adapter="test", version="1", inputDigest="a" * 64, sourceSpans=[], generatedReason="fixture")
    base = dict(snapshotId="S1", profileId="P1", layer="syntax", quality="complete", origin=origin)
    msb = width - 1
    return [
        dict(base, id="U-leaf", kind="DesignUnit", name="leaf", unitKind="module",
             declarationRefs=[], parameterRefs=[], portRefs=["P-a"]),
        dict(base, id="P-a", kind="Port", ownerRef="U-leaf", name="a", direction="input", typeRef="T-a", domainRefs=[]),
        dict(base, id="T-a", kind="Type", typeKind="Bits", widthState="known", width=str(width),
             signedness="unsigned", logicStates="2-state", dimensions=dict(packed=[dict(left=msb, right=0)], unpacked=[]),
             unit=None, domain=None),
    ]


class SemiconductorIrAcceptance(unittest.TestCase):
    def test_contract_case_for_shared_definition_is_the_expected_oracle(self):
        cases = json.loads((ROOT / "tests/contracts/analysis-engine-cases.json").read_text(encoding="utf8"))
        case = next(c for c in cases["elaboration"] if c["id"] == "ELAB-D01")
        self.assertEqual(case["expected"], {"definitionCount": 1, "instanceCount": 2})

    def test_IR_D01_shared_definition_instances_keep_distinct_widths(self):
        result = elaborate(TWO_WIDTHS)
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        leaves = {r["path"]: r for r in result["items"] if r["module"] == "leaf"}
        self.assertEqual(sorted(leaves), ["top.u16", "top.u8"])
        self.assertEqual({k: v["parameters"]["W"] for k, v in leaves.items()}, {"top.u8": "8", "top.u16": "16"})
        self.assertNotEqual(leaves["top.u8"]["parameters"], leaves["top.u16"]["parameters"])
        self.assertEqual(len({r["module"] for r in leaves.values()}), 1)

    def test_IR_D02_index_conversion_between_descending_and_ascending_ranges(self):
        m = ir()
        self.assertEqual([m.lsb_offset(7, 0, i) for i in (0, 3, 7)], [0, 3, 7])
        self.assertEqual([m.lsb_offset(0, 7, i) for i in (0, 3, 7)], [7, 4, 0])
        self.assertEqual(m.declared_index(0, 7, 7), 0)
        with self.assertRaises(ValueError):
            m.lsb_offset(7, 0, 8)

    def test_IR_D03_concat_slice_and_sign_extension(self):
        m = ir()
        self.assertEqual(m.sign_extend(0b1000, 4, 8), 0b11111000)
        self.assertEqual(m.sign_extend(0b0111, 4, 8), 0b00000111)
        self.assertEqual(m.concat([("a", 3), ("b", 5)])["width"], 8)
        self.assertEqual(m.slice_bits(width=8, msb=5, lsb=2), dict(lsbOffset=2, length=4))
        with self.assertRaises(ValueError):
            m.sign_extend(0b1000, 8, 4)
        with self.assertRaises(ValueError):
            m.slice_bits(width=8, msb=9, lsb=2)

    def test_IR_D04_dynamic_index_depends_conservatively_on_whole_range(self):
        m = ir()
        dep = m.select_dependency(width=8, index="i")
        self.assertEqual((dep["certainty"], dep["lsbOffset"], dep["length"]), ("conservative", 0, 8))
        const = m.select_dependency(width=8, index=3)
        self.assertEqual((const["lsbOffset"], const["length"]), (3, 1))
        self.assertNotEqual(const["certainty"], "conservative")

    def test_IR_D05_parent_cycle_rejected_signal_cycle_kept(self):
        m = ir()
        with self.assertRaises(ValueError):
            m.check_hierarchy({"a": "b", "b": "a"})
        self.assertIsNone(m.check_hierarchy({"a": None, "b": "a"}))
        sccs = m.signal_sccs([("x", "y"), ("y", "x"), ("y", "z")])
        self.assertIn({"x", "y"}, [set(s) for s in sccs])

    def test_IR_D06_unresolved_blackbox_width_is_unknown_not_zero(self):
        result = elaborate("module top; wire w; missing u(.a(w)); endmodule\n")
        self.assertEqual(result["status"], "error")  # no invented blackbox ports (ELAB-D07)
        self.assertEqual([u["kind"] for u in result["unresolved"]], ["module"])
        t = ir().unresolved_type("missing", "a")
        self.assertIsNone(t["width"])
        self.assertEqual(t["widthState"], "unknown")
        self.assertTrue(t["reason"])

    def test_IR_D07_generated_node_without_span_is_explicit(self):
        m = ir()
        node = m.make_node(kind="Assignment", sourceSpans=[], reason="generate-expansion")
        self.assertEqual(node["origin"]["sourceSpans"], [])
        self.assertTrue(node["origin"]["generatedReason"])
        with self.assertRaises(ValueError):
            m.make_node(kind="Assignment", sourceSpans=[], reason=None)

    def test_IR_D08_incremental_result_equals_full_reanalysis(self):
        m = ir()
        before = dict(files={"a.sv": "module a; endmodule", "b.sv": "module b; endmodule"})
        after = dict(files={"a.sv": "module a; wire x; endmodule", "b.sv": "module b; endmodule"})
        self.assertEqual(m.analyze_incremental(m.analyze(before), after), m.analyze(after))
        stale = m.analyze_incremental(m.analyze(before), after, force_wrong=True)
        self.assertNotEqual(stale, m.analyze(after))

    def test_SYS_89_01_instances_slices_and_blackbox_are_distinguished(self):
        result = elaborate(TWO_WIDTHS)
        self.assertEqual(len([r for r in result["items"] if r["module"] == "leaf"]), 2)
        m = ir()
        self.assertEqual(m.slice_bits(width=16, msb=7, lsb=0), dict(lsbOffset=0, length=8))
        self.assertEqual(m.unresolved_type("missing", "a")["widthState"], "unknown")

    def test_SYS_89_02_mixed_snapshot_or_profile_is_rejected(self):
        m = ir()
        a = m.make_node(kind="Signal", snapshotId="S1", profileId="P1", sourceSpans=[], reason="t")
        b = m.make_node(kind="Signal", snapshotId="S2", profileId="P1", sourceSpans=[], reason="t")
        c = m.make_node(kind="Signal", snapshotId="S1", profileId="P2", sourceSpans=[], reason="t")
        with self.assertRaises(ValueError):
            m.link([a, b])
        with self.assertRaises(ValueError):
            m.link([a, c])
        self.assertTrue(m.link([a, a]))

    def test_SYS_89_03_failure_is_explicit_and_canonical_data_is_protected(self):
        m = ir()
        with TemporaryDirectory() as tmp:
            canon = Path(tmp) / "canon.json"
            canon.write_text('{"v":1}', encoding="utf8")
            result = m.publish_snapshot(canon, {"v": 2}, fail=True)
            self.assertIn(result["status"], {"failed", "cancelled", "unsupported"})
            self.assertEqual(canon.read_text(encoding="utf8"), '{"v":1}')

    def test_hierarchy_self_parent_and_publish_success(self):
        m = ir()
        with self.assertRaises(ValueError):
            m.check_hierarchy({"a": "a"})
        self.assertEqual(m.signal_sccs([("x", "x")]), [["x"]])
        with TemporaryDirectory() as tmp:
            canon = Path(tmp) / "canon.json"
            self.assertEqual(m.publish_snapshot(canon, {"v": 2})["status"], "published")
            self.assertEqual(json.loads(canon.read_text(encoding="utf8")), {"v": 2})
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["canon.json"])

    def test_IR_D01_fault_collapsed_widths_are_detected(self):
        same = TWO_WIDTHS.replace(".W(16)", ".W(8)").replace("wire [15:0] y", "wire [7:0] y")
        result = elaborate(same)
        leaves = {r["path"]: r for r in result["items"] if r["module"] == "leaf"}
        self.assertEqual(sorted(leaves), ["top.u16", "top.u8"])
        self.assertEqual(leaves["top.u8"]["parameters"], leaves["top.u16"]["parameters"])

    def test_SYS_89_04_unexecuted_run_is_not_a_pass(self):
        m = ir()
        self.assertNotEqual(m.record_run(oracle="analysis-engine-cases.json", executed=False)["verdict"], "pass")
        self.assertNotEqual(m.record_run(oracle="o", executed=True)["verdict"], "pass")
        self.assertNotEqual(m.record_run(oracle=None, executed=True, command="c", result="r")["verdict"], "pass")
        rec = m.record_run(oracle="analysis-engine-cases.json", executed=True, command="python x", result="ok")
        self.assertEqual(rec["verdict"], "pass")
        self.assertTrue(rec["command"] and rec["oracle"])
        self.assertEqual(m.record_run("oracle", True, "test", "failed")["verdict"], "fail")
        self.assertEqual(m.record_run("oracle", True, "test", "some output")["verdict"], "incomplete")
        self.assertEqual(m.record_run("oracle", True, "test", dict(status="pass", exitCode=1))["verdict"], "fail")

    def test_IR_D01_each_instance_keeps_its_declared_width(self):
        self.assertEqual(leaf_widths(elaborate(TWO_WIDTHS)), {"top.u8": 8, "top.u16": 16})

    def test_IR_D01_collapsed_widths_fail_the_declared_check(self):
        self.assertNotEqual(leaf_widths(elaborate(COLLAPSED)), {"top.u8": 8, "top.u16": 16})

    def test_IR_D04_out_of_range_constant_index_is_rejected(self):
        with self.assertRaises(ValueError):
            ir().select_dependency(width=8, index=8)

    def test_IR_D05_acyclic_signals_have_no_scc(self):
        self.assertEqual(ir().signal_sccs([("x", "y"), ("y", "z")]), [])

    def test_IR_D07_span_backed_node_is_not_marked_generated(self):
        node = ir().make_node(kind="Assignment", sourceSpans=[dict(artifactId="a", start=0, end=3)])
        self.assertEqual(len(node["origin"]["sourceSpans"]), 1)
        self.assertNotIn("generatedReason", node["origin"])

    def test_IR_D08_update_snapshot_equals_full_build(self):
        m = ir()
        old = m.build_snapshot(snapshot_nodes(8), "S1", "P1")
        full = m.build_snapshot(snapshot_nodes(16), "S1", "P1")
        self.assertEqual(full["quarantined"], {})
        new = m.update_snapshot(old, upsert=[snapshot_nodes(16)[2]])
        self.assertEqual(new.digest, full.digest)
        self.assertNotEqual(old.digest, full.digest)

    def test_SYS_89_01_four_distinctions_on_one_fixture(self):
        self.assertEqual(sys_89_01_failures(elaborate(TWO_WIDTHS), ir().unresolved_type("missing", "a")), [])
        blackbox = elaborate(BLACKBOX)
        self.assertEqual(blackbox["status"], "error")
        self.assertEqual([(u["kind"], u["name"]) for u in blackbox["unresolved"]], [("module", "missing")])
        self.assertEqual(ir().slice_bits(width=16, msb=7, lsb=0)["length"], 8)

    def test_SYS_89_01_collapsed_or_zero_width_is_reported(self):
        fails = sys_89_01_failures(elaborate(COLLAPSED), dict(width=0, widthState="known"))
        self.assertEqual(fails, ["instance widths", "partial slice", "blackbox"])

    def test_SYS_89_01_partial_slice_and_widths_pass_on_product_result(self):
        self.assertEqual(distinction_failures(elaborate(PARTIAL)), [])

    def test_SYS_89_01_unresolved_blackbox_is_reported_on_product_result(self):
        self.assertEqual(blackbox_failures(elaborate(PARTIAL_BLACKBOX)), [])

    def test_SYS_89_01_lost_width_or_slice_or_blackbox_is_detected(self):
        self.assertIn("instance widths", distinction_failures(elaborate(PARTIAL_COLLAPSED)))
        self.assertIn("partial slice", distinction_failures(elaborate(PARTIAL_SLICE_LOST)))
        self.assertEqual(blackbox_failures(elaborate(BLACKBOX_RESOLVED)), ["blackbox"])

    def test_SYS_89_03_cancelled_publication_keeps_canonical(self):
        m = ir()
        cancel = threading.Event()
        cancel.set()
        with TemporaryDirectory() as tmp:
            canon = Path(tmp) / "canon.json"
            canon.write_text('{"v":1}', encoding="utf8")
            self.assertEqual(m.publish_snapshot(canon, {"v": 2}, cancel_event=cancel)["status"], "cancelled")
            self.assertEqual(canon.read_text(encoding="utf8"), '{"v":1}')
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["canon.json"])
            self.assertEqual(m.publish_snapshot(canon, {"v": 2}, cancel_event=threading.Event())["status"], "published")

    def test_SYS_89_03_unsupported_data_keeps_canonical(self):
        m = ir()
        with TemporaryDirectory() as tmp:
            canon = Path(tmp) / "canon.json"
            canon.write_text('{"v":1}', encoding="utf8")
            self.assertEqual(m.publish_snapshot(canon, {"v": object()})["status"], "unsupported")
            self.assertEqual(canon.read_text(encoding="utf8"), '{"v":1}')
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["canon.json"])

    def test_SYS_89_04_run_record_is_persisted_and_read_back(self):
        m = ir()
        rec = m.record_run(oracle="analysis-engine-cases.json", executed=True, command="python -m unittest x", result="ok")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.json"
            self.assertEqual(m.save_run(rec, path)["status"], "published")
            back = m.load_run(path)
        self.assertEqual(back, rec)
        self.assertEqual(back["verdict"], "pass")
        self.assertTrue(back["oracle"] and back["command"] and back["result"])

    def test_SYS_89_04_missing_oracle_or_unexecuted_run_is_not_read_back_as_pass(self):
        m = ir()
        records = [m.record_run(oracle=None, executed=True, command="c", result="ok"),
                   m.record_run(oracle="o", executed=False),
                   m.record_run(oracle="o", executed=True, result="ok")]
        with TemporaryDirectory() as tmp:
            for i, rec in enumerate(records):
                path = Path(tmp) / ("run%d.json" % i)
                m.save_run(rec, path)
                self.assertNotEqual(m.load_run(path)["verdict"], "pass")


if __name__ == "__main__":
    unittest.main()
