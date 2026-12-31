from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import elaboration
import elaborated_design as ed
from elaborated_design import (classify_driver_load, classify_process, expression_ir,
                               normalize_connections, parse_connection_list)


def compile_text(text, tops=("top",)):
    data = dict(sources=[dict(id="A", path="t.sv", text=text)], includes=[], tops=list(tops),
                defines={}, parameters={}, includeDirs=[], hasIncludes=False, includeEdges={})
    return elaboration.compile_profile(data)


class PipelineTests(unittest.TestCase):
    def test_deep_include_chain_and_cycle_do_not_use_python_recursion(self):
        edges = {str(i): [str(i + 1)] for i in range(3000)}
        edges['3000'] = ['2998']
        self.assertEqual(ed.include_cycles(edges), [['2998', '2999', '3000', '2998']])

    def state(self, result):
        return {r["stage"]: r["state"] for r in ed.stage_report(result)}

    def test_cycles(self):
        self.assertEqual(ed.include_cycles({"a": ["b"], "b": ["a"]}), [["a", "b", "a"]])
        self.assertEqual(ed.include_cycles({"a": ["b"], "b": ["c"]}), [])
        self.assertEqual(ed.include_cycles({"a": ["a"]}), [["a", "a"]])

    def test_include_cycle_stops_compilation_before_parser(self):
        data = dict(sources=[], includes=[], tops=[], defines={}, parameters={}, includeDirs=[],
                    includeEdges={"a": ["b"], "b": ["a"]})
        with patch.object(elaboration, "_stage_and_compile") as compile_stage:
            result = elaboration.compile_profile(data)
        compile_stage.assert_not_called()
        self.assertEqual(result["includeCycles"], [["a", "b", "a"]])
        self.assertEqual(result["status"], "error")
        self.assertFalse(ed.publishable(result))

    def test_clean_run_publishes_and_unsupported_stages_are_not_done(self):
        result = compile_text("module leaf; endmodule\nmodule top; leaf u(); endmodule\n")
        st = self.state(result)
        self.assertEqual((st[1], st[3], st[5], st[9]), ("done",) * 4)
        # The frontend reports a complete empty macro-token set for this source.
        self.assertEqual(st[2], "done")
        self.assertEqual((st[7], st[8]), ("partial",) * 2)
        self.assertEqual(st[6], "partial")
        current, outcome = ed.publish(None, result)
        self.assertIs(current, result)
        self.assertTrue(outcome["published"])

    def test_failure_protects_previous_snapshot(self):
        old = compile_text("module top; endmodule\n")
        bad = compile_text("module top; missing u(); endmodule\n")
        current, outcome = ed.publish(old, bad)
        self.assertIs(current, old)
        self.assertFalse(outcome["published"])
        self.assertTrue(outcome["protected"])
        self.assertEqual(self.state(bad)[9], "failed")
        self.assertTrue(any(s["kind"] == "module" for s in outcome["failedScopes"]))

    def test_unresolved_package_is_partial_and_not_published(self):
        partial = compile_text("module top; import nopkg::*; endmodule\n")
        self.assertEqual(partial["status"], "partial", partial.get("diagnostics"))
        self.assertEqual(self.state(partial)[4], "partial")
        current, outcome = ed.publish("old", partial)
        self.assertEqual(current, "old")
        self.assertEqual(outcome["failedScopes"][0]["kind"], "package")

    def test_include_cycle_blocks_publication(self):
        result = dict(status="elaborated", items=[], includeEdges={"a": ["b"], "b": ["a"]})
        self.assertFalse(ed.publishable(result))
        self.assertEqual(self.state(result)[1], "failed")
        self.assertEqual(ed.failed_scopes(result)[0]["kind"], "include_cycle")

    def test_limit_is_partial(self):
        result = dict(status="limit", truncated=True, diagnostics="Hierarchy depth exceeded", items=[])
        self.assertEqual(self.state(result)[5], "partial")
        self.assertFalse(ed.publishable(result))


class IncludeResolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "proj"
        (self.root / "rtl").mkdir(parents=True)
        (self.root / "inc").mkdir()
        (self.root / "rtl/a.sv").write_text("module a; endmodule\n")
        (self.root / "inc/defs.svh").write_text("`define W 8\n")
        (Path(self.tmp.name) / "outside.svh").write_text("`define X 1\n")

    def test_include_resolves_next_to_parent_then_include_dirs(self):
        self.assertEqual(ed.resolve_include(self.root, "rtl", "a.sv"), "rtl/a.sv")
        self.assertEqual(ed.resolve_include(self.root, "rtl", "defs.svh", ["inc"]), "inc/defs.svh")

    def test_include_outside_root_or_missing_is_rejected(self):
        for name in ("../../outside.svh", "../outside.svh", "/etc/passwd", "C:\\x.svh"):
            with self.assertRaises(ValueError):
                ed.resolve_include(self.root, "rtl", name)
        with self.assertRaises(ValueError):
            ed.resolve_include(self.root, "rtl", "defs.svh")
        with self.assertRaises(ValueError):
            ed.resolve_include(self.root, "rtl", "outside.svh", ["../.."])

    def test_filelist_inside_root(self):
        r = ed.resolve_filelist(self.root, "// top\nrtl/a.sv\n\n+incdir+inc\ninc/defs.svh // tail\n")
        self.assertEqual(r["sources"], ["rtl/a.sv", "inc/defs.svh"])
        self.assertEqual(r["unsupported"], [dict(line=4, text="+incdir+inc")])

    def test_filelist_outside_or_missing_is_rejected(self):
        for text in ("../outside.svh\n", "/abs.sv\n", "rtl/none.sv\n"):
            with self.assertRaises(ValueError):
                ed.resolve_filelist(self.root, text)

    def test_include_cycle_from_resolved_files_blocks_publication(self):
        (self.root / "inc/p.svh").write_text('`include "q.svh"\n')
        (self.root / "inc/q.svh").write_text('`include "p.svh"\n')
        p = ed.resolve_include(self.root, "inc", "p.svh")
        q = ed.resolve_include(self.root, "inc", "q.svh")
        edges = {p: [ed.resolve_include(self.root, "inc", "q.svh")], q: [ed.resolve_include(self.root, "inc", "p.svh")]}
        self.assertEqual(ed.include_cycles(edges), [[p, q, p]])
        self.assertFalse(ed.publishable(dict(status="elaborated", items=[], includeEdges=edges)))


class MacroSpanTests(unittest.TestCase):
    TEXT = "`define W 8\nmodule m; wire [`W-1:0] x; // `COMMENT\n wire [`UNDEF:0] y; endmodule\n"

    def test_definition_and_call_spans(self):
        r = ed.macro_spans(self.TEXT)
        d = r["definitions"][0]
        self.assertEqual((d["name"], d["line"], self.TEXT[d["offset"]:d["end"]]), ("W", 1, "W"))
        calls = {c["name"]: c for c in r["calls"]}
        self.assertEqual(set(calls), {"W", "UNDEF"})
        self.assertEqual(self.TEXT[calls["W"]["offset"]:calls["W"]["end"]], "`W")
        self.assertEqual((calls["W"]["line"], calls["W"]["column"]), (2, 17))
        self.assertEqual(calls["W"]["definition"], "defined")
        self.assertEqual(r["expansion"], "not_produced")

    def test_undefined_call_is_unknown_and_undef_is_honoured(self):
        self.assertEqual(ed.macro_spans("`UNDEF\n")["calls"][0]["definition"], "unknown")
        r = ed.macro_spans("`define A 1\n`undef A\n`A\n")
        self.assertEqual(r["calls"][0]["definition"], "unknown")

    def test_strings_comments_and_directives_are_not_calls(self):
        r = ed.macro_spans('// `X\n/* `Y */ string s = "`Z"; `ifdef Q\n`endif\n')
        self.assertEqual(r["calls"], [])

    def test_stage_two_is_partial_only_with_spans(self):
        result = compile_text("module top; endmodule\n")
        self.assertEqual({r["stage"]: r["state"] for r in ed.stage_report(result)}[2], "done")
        bare = {k: v for k, v in result.items() if k != "macroProvenance"}
        self.assertEqual({r["stage"]: r["state"] for r in ed.stage_report(bare)}[2], "unsupported")
        with_spans = ed.attach_macro_spans(bare, [dict(id="A", text=self.TEXT)])
        self.assertEqual({r["stage"]: r["state"] for r in ed.stage_report(with_spans)}[2], "partial")


class DependencyAndUnknownStageTests(unittest.TestCase):
    def state(self, result):
        return {r["stage"]: r["state"] for r in ed.stage_report(result)}

    def test_package_typedef_parameter_dependencies_are_resolved(self):
        result = compile_text("package pk; typedef logic [3:0] t; localparam int N = 4; endpackage\n"
                              "module top #(parameter int W = pk::N); import pk::*; t x; endmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        self.assertEqual(result["items"][0]["parameters"]["W"], "4")
        self.assertEqual(self.state(result)[4], "done")

    def test_unresolved_typedef_use_is_not_resolved(self):
        result = compile_text("module top; nopkg::t x; endmodule\n")
        self.assertNotEqual(result["status"], "elaborated")
        self.assertIn(self.state(result)[4], ("partial", "failed", "unknown"))
        self.assertFalse(ed.publishable(result))

    def test_failed_run_never_reports_later_stages_as_done(self):
        bad = compile_text("module top; missing u(); endmodule\n")
        st = self.state(bad)
        for stage in (6, 7, 8):
            self.assertNotEqual(st[stage], "done")
        self.assertEqual((st[7], st[8]), ("unsupported",) * 2)
        self.assertEqual(st[6], "failed")

    def test_stages_6_to_8_are_never_done_on_a_clean_run(self):
        st = self.state(compile_text("module leaf; endmodule\nmodule top; leaf u(); endmodule\n"))
        self.assertEqual([st[n] for n in (6, 7, 8)], ["partial"] * 3)


class QualityGateTests(unittest.TestCase):
    ITEM = dict(path="top", parent=None, module="top", artifactId="A", line=1)

    def result(self, *items):
        return dict(status="elaborated", items=list(items))

    def test_reresolution_does_not_match_another_definition_by_name(self):
        old = dict(path="old", module="leaf", definitionRef="A#leaf")
        other = dict(path="new", module="leaf", definitionRef="B#leaf")
        row = ed.reresolution_candidates(dict(items=[old]), [other])[0]
        self.assertEqual((row["status"], row["candidates"], row["autoReplaced"]), ("unresolved", [], False))

    def test_structured_parent_disambiguates_equal_display_paths(self):
        a = [dict(kind="instance", name="top.a")]
        b = [dict(kind="instance", name="top"), dict(kind="instance", name="a")]
        first = dict(self.ITEM, path="top.a", pathSegments=a)
        second = dict(self.ITEM, path="top.a", pathSegments=b)
        child = dict(self.ITEM, path="top.a.u", parent="top.a", parentSegments=a,
                     pathSegments=a + [dict(kind="instance", name="u")])
        self.assertEqual(ed.quality_problems(self.result(first, second, child)), [])
        del child["parentSegments"]
        self.assertIn("parent_ambiguous", [p["problem"] for p in ed.quality_problems(self.result(first, second, child))])

    def test_sound_snapshot_passes(self):
        child = dict(self.ITEM, path="top.u", parent="top", line=2)
        self.assertTrue(ed.publishable(self.result(self.ITEM, child)))

    def test_bad_references_and_spans_block_publication(self):
        cases = {"artifact_unresolved": dict(self.ITEM, artifactId=None),
                 "span_missing": dict(self.ITEM, line=0),
                 "parent_unresolved": dict(self.ITEM, path="top.u", parent="gone")}
        for problem, item in cases.items():
            result = self.result(item) if problem != "parent_unresolved" else self.result(self.ITEM, item)
            self.assertFalse(ed.publishable(result), problem)
            self.assertIn(problem, [p["problem"] for p in ed.quality_problems(result)])
            current, outcome = ed.publish("old", result)
            self.assertEqual(current, "old")
            self.assertIn(problem, [s.get("problem") for s in outcome["failedScopes"]])
        dup = self.result(self.ITEM, dict(self.ITEM))
        self.assertIn("path_duplicate", [p["problem"] for p in ed.quality_problems(dup)])


class ProfileAndPublishTests(unittest.TestCase):
    A = dict(tops=["top"], defines={}, parameters={}, includeDirs=[], includes=[],
             sources=[dict(id="A1", path="a.sv", text="module top; endmodule")])

    def test_mixed_profiles_are_rejected_and_same_is_accepted(self):
        other = deepcopy(self.A)
        other["defines"] = {"X": "1"}
        with self.assertRaisesRegex(ValueError, "defines"):
            elaboration.require_same_profile(self.A, other)
        self.assertTrue(elaboration.require_same_profile(self.A, deepcopy(self.A)))

    def test_different_top_or_source_text_is_rejected(self):
        other = deepcopy(self.A)
        other["sources"][0]["text"] = "module top; wire x; endmodule"
        with self.assertRaisesRegex(ValueError, "sources"):
            elaboration.require_same_profile(self.A, other)

    def test_stored_result_is_protected_through_elaboration_publish(self):
        old = compile_text("module top; endmodule\n")
        bad = compile_text("module top; missing u(); endmodule\n")
        current, outcome = elaboration.publish(old, bad)
        self.assertIs(current, old)
        self.assertFalse(outcome["published"])
        good = compile_text("module top; endmodule\n")
        current, outcome = elaboration.publish(old, good)
        self.assertIs(current, good)


class ConnectionExtractionTests(unittest.TestCase):
    def test_width_mismatch_truncation_and_signed_extension(self):
        text = ("module leaf(input [3:0] d, input signed [3:0] s, output [7:0] q); endmodule\n"
                "module top; wire [7:0] a; wire signed [1:0] b; wire [7:0] o; leaf u(a, b, o); endmodule\n")
        rows = {c["port"]: c for c in {r["path"]: r for r in compile_text(text)["items"]}["top.u"]["connections"]}
        self.assertEqual((rows["d"]["conversion"], rows["d"]["widthMismatch"]), ("truncate", True))
        self.assertEqual(rows["s"]["conversion"], "sign_extend")
        self.assertEqual(rows["q"]["conversion"], "none")

    def test_unconnected_omitted_and_wildcard_styles(self):
        text = ("module leaf(input a, input b, output y); endmodule\n"
                "module top; wire a, b, y; leaf w(.*); leaf n(.a(a)); endmodule\n")
        items = {r["path"]: r for r in compile_text(text)["items"]}
        self.assertEqual({c["port"]: c["style"] for c in items["top.w"]["connections"]}["a"], "implicit_all")
        n = {c["port"]: c for c in items["top.n"]["connections"]}
        self.assertEqual((n["b"]["style"], n["b"]["state"]), ("omitted", "unconnected"))

    def test_drivers_are_structural_and_unknown_after_failure(self):
        ok = compile_text("module top; wire w; assign w=1'b0; assign w=1'b1; endmodule\n")
        self.assertEqual([(d["signal"], d["kind"], d["count"], d["overlap"]) for d in ok["drivers"]],
                         [("top.w", "continuous", 2, "unknown")])
        bad = compile_text("module top; missing u(); endmodule\n")
        self.assertNotIn("drivers", bad)
        mixed = compile_text("module top; logic r; assign r=1'b0; always_comb r=1'b1; endmodule\n")
        self.assertEqual(mixed.get("drivers", [{}])[0].get("kind"), "mixed")


def inst(segs, **kw):
    d = {"pathSegments": segs, "definitionRef": "def-a", "active": True}
    d.update(kw)
    return d


I = lambda n: {"kind": "instance", "name": n}


class PathTest(unittest.TestCase):
    def test_segments_validated(self):
        self.assertEqual(ed.path_segment({"kind": "array_index", "name": "g", "index": 2}),
                         {"kind": "array_index", "name": "g", "index": 2})
        for bad in ({"kind": "x", "name": "a"}, {"kind": "instance", "name": ""},
                    {"kind": "array_index", "name": "g"}, {"kind": "instance", "name": "a", "index": "1"}, None):
            self.assertIsNone(ed.path_segment(bad))

    def test_identity_not_display_string(self):
        a = ed.instance_id([{"kind": "instance", "name": "a.b"}])
        b = ed.instance_id([{"kind": "instance", "name": "a"}, {"kind": "instance", "name": "b"}])
        self.assertEqual(ed.display_path([{"kind": "instance", "name": "a.b"}]), "a.b")
        self.assertEqual(ed.display_path([I("a"), I("b")]), "a.b")
        self.assertNotEqual(a, b)

    def test_escaped_identifier_and_same_name_scopes(self):
        r = ed.normalize([
            inst([I("\\bus[0] ")]),
            inst([{"kind": "generate", "name": "g", "index": 0}, I("u")]),
            inst([{"kind": "generate", "name": "g", "index": 1}, I("u")]),
            inst([{"kind": "generate", "name": "h"}, I("u")]),
        ])
        self.assertEqual(len(r["instances"]), 4)
        self.assertEqual(len({i["instanceId"] for i in r["instances"]}), 4)
        self.assertEqual(r["instances"][0]["pathSegments"][0]["name"], "\\bus[0] ")

    def test_duplicate_and_invalid_reported(self):
        r = ed.normalize([inst([I("u")]), inst([I("u")]), inst([]), {"pathSegments": [{"kind": "bad"}]}])
        self.assertEqual(len(r["instances"]), 1)
        self.assertEqual({d["code"] for d in r["diagnostics"]},
                         {"instance-id-duplicate", "path-segments-missing", "path-segment-invalid"})

    def test_definition_is_separate_id(self):
        r = ed.normalize([inst([I("u")], definitionRef="def-x"), inst([I("v")], definitionRef=None)])
        self.assertEqual(r["instances"][0]["definitionId"], "def-x")
        self.assertNotEqual(r["instances"][0]["definitionId"], r["instances"][0]["instanceId"])
        self.assertIsNone(r["instances"][1]["definitionId"])
        self.assertIn("definition-unresolved", [d["code"] for d in r["diagnostics"]])


class GenerateTest(unittest.TestCase):
    def test_inactive_branch_excluded(self):
        r = ed.normalize([inst([I("a")]), inst([I("b")], active=False), inst([I("c")], active=None)])
        self.assertEqual([i["displayPath"] for i in r["instances"]], ["a"])
        self.assertEqual([i["displayPath"] for i in r["inactive"]], ["b", "c"])
        self.assertEqual(r["inactive"][1]["activeState"], "unknown")
        self.assertIn("active-unknown", [d["code"] for d in r["diagnostics"]])


def pb(**kw):
    d = {"parameterRef": "p:WIDTH", "source": "instance_override", "value": 16, "typeRef": "int",
         "expressionSpan": {"file": "t.sv", "start": 1, "end": 3}, "resolution": "resolved"}
    d.update(kw)
    return d


class ParameterTest(unittest.TestCase):
    def test_two_widths_same_module(self):
        r = ed.normalize([inst([I("u8")], parameters=[pb(value=8, source="default")]),
                          inst([I("u16")], parameters=[pb()], width={"resolved": 16, "expression": "WIDTH"})])
        self.assertEqual(r["instances"][0]["parameters"][0]["value"], 8)
        self.assertEqual(r["instances"][1]["parameters"][0]["value"], 16)
        self.assertEqual(r["instances"][1]["width"], {"resolved": 16, "expression": "WIDTH"})
        self.assertEqual(r["instances"][0]["definitionId"], r["instances"][1]["definitionId"])
        self.assertEqual(r["diagnostics"], [])

    def test_unknown_not_guessed(self):
        b, d = ed.parameter_binding(pb(resolution="unresolved"))
        self.assertNotIn("value", b)
        self.assertIsNone(d)
        b, d = ed.parameter_binding(pb(resolution="bogus"))
        self.assertEqual(b["resolution"], "unknown")
        self.assertNotIn("value", b)
        self.assertIsNotNone(d)

    def test_unknown_source_never_resolved(self):
        b, d = ed.parameter_binding(pb(source="magic"))
        self.assertIsNone(b["source"])
        self.assertEqual(b["resolution"], "unknown")
        self.assertNotIn("value", b)

    def test_resolved_without_value(self):
        raw = pb()
        del raw["value"]
        b, d = ed.parameter_binding(raw)
        self.assertEqual(b["resolution"], "unknown")
        self.assertNotIn("value", b)

    def test_zero_value_kept(self):
        b, _ = ed.parameter_binding(pb(value=0))
        self.assertEqual(b["value"], 0)

    def test_conflicting_sources_not_ranked(self):
        r = ed.normalize([inst([I("u")], parameters=[pb(source="default", value=8), pb(value=16)])])
        p = r["instances"][0]["parameters"][0]
        self.assertEqual(p["resolution"], "unknown")
        self.assertNotIn("value", p)
        self.assertEqual(len(p["candidates"]), 2)
        self.assertIn("parameter-binding-conflict", [d["code"] for d in r["diagnostics"]])

    def test_missing_ref_and_width(self):
        b, d = ed.parameter_binding({"source": "default"})
        self.assertIsNone(b)
        r = ed.normalize([inst([I("u")], width={"expression": "W"})])
        self.assertIsNone(r["instances"][0]["width"]["resolved"])
        self.assertEqual(r["instances"][0]["width"]["expression"], "W")
        self.assertIn("width-unresolved", [d["code"] for d in r["diagnostics"]])

    def test_top_changes_identity(self):
        s = [I("u")]
        self.assertNotEqual(ed.instance_id(s, "top_a"), ed.instance_id(s, "top_b"))


PORTS = [{"name": "a", "direction": "input"}, {"name": "b", "direction": "output"},
         {"name": "c", "direction": "inout"}, {"name": "r", "direction": "ref"},
         {"name": "i", "direction": "interface"}]


def states(result):
    return {c["port"]: (c["state"], c["reason"]) for c in result["connections"]}


class ConnectionTest(unittest.TestCase):
    def test_named_positional_unconnected(self):
        text = ".a(x), .b(), .c(y)"
        raw = parse_connection_list(text)
        self.assertEqual([r["mode"] for r in raw], ["named"] * 3)
        self.assertEqual(text[raw[0]["expressionSpan"]["start"]:raw[0]["expressionSpan"]["end"]], "x")
        r = normalize_connections(raw, PORTS)
        self.assertEqual(r["connectionStyle"], "named")
        s = states(r)
        self.assertEqual(s["a"][0], "connected")
        self.assertEqual(s["b"], ("unconnected", "empty_connection"))
        self.assertEqual(s["r"], ("unconnected", "omitted"))
        pos = normalize_connections(parse_connection_list("x, , z"), PORTS)
        self.assertEqual(pos["connectionStyle"], "positional")
        self.assertEqual(states(pos)["b"][0], "unconnected")
        self.assertEqual(states(pos)["c"][0], "connected")

    def test_unresolved_is_separate(self):
        r = normalize_connections(parse_connection_list(".zz(x), .a(y), .a(z)"), PORTS)
        s = [(c["port"], c["state"], c["reason"]) for c in r["connections"]]
        self.assertIn(("zz", "unresolved", "no_such_port"), s)
        self.assertIn(("a", "unresolved", "duplicate_port"), s)
        black = normalize_connections(parse_connection_list(".p(x), .q()"), None)
        self.assertTrue(all(c["state"] == "unresolved" and c["portKind"] is None for c in black["connections"]))
        self.assertEqual(len(black["connections"]), 2)
        extra = normalize_connections(parse_connection_list("1,2,3,4,5,6"), PORTS)
        self.assertEqual(extra["diagnostics"][0]["code"], "too_many_positional")
        self.assertEqual(extra["connections"][-1]["reason"], "no_such_port")

    def test_implicit(self):
        raw = parse_connection_list(".a, .*")
        self.assertEqual({r["mode"] for r in raw}, {"implicit_name", "implicit_all"})
        r = normalize_connections(raw, PORTS, scope_signals={"a", "b"})
        self.assertEqual(r["connectionStyle"], "mixed")
        s = states(r)
        self.assertEqual(s["a"], ("connected", None))
        self.assertEqual(s["b"], ("connected", None))
        self.assertEqual(s["c"], ("unconnected", "no_matching_signal"))
        self.assertEqual(states(normalize_connections(parse_connection_list(".a"), PORTS))["a"],
                         ("unresolved", "scope_unknown"))
        self.assertEqual(states(normalize_connections(parse_connection_list(".a"), PORTS, set()))["a"],
                         ("unresolved", "signal_not_found"))

    def test_special_port_kinds(self):
        r = normalize_connections(parse_connection_list(".c(x), .r(y), .i(z)"), PORTS)
        s = states(r)
        self.assertEqual(s["c"], ("connected", "bidirectional"))
        self.assertEqual(s["r"], ("unsupported", "ref_port"))
        self.assertEqual(s["i"], ("connected", "interface_port"))
        kinds = {c["port"]: c["portKind"] for c in r["connections"]}
        self.assertEqual(kinds["c"], "inout")
        self.assertEqual(kinds["r"], "unsupported")
        self.assertEqual(kinds["i"], "interface")

    def test_malformed(self):
        r = normalize_connections(parse_connection_list(".a((x)"), PORTS)
        self.assertEqual(r["connections"], [])
        self.assertEqual(r["diagnostics"][0]["code"], "unsupported_connection_list")
        self.assertEqual(parse_connection_list("  "), [])


class ExpressionTest(unittest.TestCase):
    W = {"a": 4, "b": 8}

    def test_forms(self):
        c = expression_ir("{a, b[3:0], 2'b01}", self.W, 16)
        self.assertEqual((c["kind"], c["width"]), ("concat", 10))
        self.assertEqual(c["conversion"]["kind"], "extension")
        self.assertEqual(c["parts"][1]["kind"], "part_select")
        self.assertEqual(expression_ir("b[2]", self.W)["kind"], "bit_select")
        rep = expression_ir("{2{a}}", self.W)
        self.assertEqual((rep["kind"], rep["width"]), ("replicate", 8))
        cast = expression_ir("8'(a)", self.W)
        self.assertEqual((cast["kind"], cast["width"]), ("cast", 8))
        self.assertEqual(expression_ir("b", self.W, 4)["conversion"]["kind"], "truncation")
        self.assertEqual(expression_ir("a", self.W, 4)["conversion"]["kind"], "none")

    def test_unknowns_are_conservative(self):
        self.assertEqual(expression_ir("b[i]", self.W)["reason"], "dynamic_index")
        self.assertEqual(expression_ir("f(a)", self.W)["reason"], "function_call")
        self.assertEqual(expression_ir("$clog2(a)", self.W)["reason"], "function_call")
        self.assertEqual(expression_ir("a + b", self.W)["kind"], "unknown")
        self.assertEqual(expression_ir("", self.W)["kind"], "unknown")
        self.assertEqual(expression_ir("zz", self.W, 8)["conversion"]["kind"], "unknown")
        self.assertNotIn("conversion", expression_ir("f(a)", self.W, 8))


class ProcessTest(unittest.TestCase):
    def proc(self, kind, pid, lhs, rhs):
        return {"id": pid, "kind": kind, "lhs": {"text": lhs, "span": {"start": 0, "end": 1}},
                "rhs": {"text": rhs, "span": {"start": 4, "end": 5}},
                "guard": {"text": "en", "span": {"start": 9, "end": 11}},
                "clock": {"text": "clk", "span": {"start": 20, "end": 23}}, "reset": None}

    def test_kinds_and_spans(self):
        kinds = {k: classify_process(self.proc(k, "p", "q", "d"))["statementKind"]
                 for k in ("continuous", "blocking", "nba")}
        self.assertEqual(len(set(kinds.values())), 3)
        info = classify_process(self.proc("nba", "p", "q", "d"))
        self.assertEqual(set(info["spans"]), {"lhs", "rhs", "guard", "clock"})
        self.assertEqual(info["spans"]["clock"]["start"], 20)
        self.assertEqual(classify_process({"kind": "fork"})["statementKind"], "unknown")

    def test_driver_load_is_structural(self):
        r = classify_driver_load([self.proc("nba", "p1", "q", "d"), self.proc("continuous", "p2", "q", "e"),
                                  self.proc("blocking", "p3", "m[i]", "d")])
        self.assertEqual(r["ordering"], "unspecified")
        self.assertEqual(r["timing"], "not_modeled")
        self.assertEqual(r["propagation"], "structural_only")
        self.assertEqual(r["multipleDrivers"], ["q"])
        self.assertEqual(r["unknownDriverProcesses"], ["p3"])
        self.assertEqual(r["loads"]["d"], ["p1", "p3"])


DATA = dict(tops=['top'], defines={'A': '1'}, parameters={'W': 8}, includeDirs=['inc'],
            sources=[dict(id='F1', path='a.sv', text='module top; endmodule'),
                     dict(id='F2', path='b.sv', text='module leaf; endmodule')],
            includes=[], includeEdges={})
ITEMS = [dict(path='top', parent=None, module='top', artifactId='F1'),
         dict(path='top.u0', parent='top', module='leaf', artifactId='F2'),
         dict(path='top.u1', parent='top', module='leaf', artifactId='F2')]


def stored(data, items=ITEMS):
    return dict(configDigest=elaboration.config_digest(data), configParts=elaboration.config_parts(data),
                fileDigests=elaboration.file_digests(data), includeEdges={}, items=deepcopy(items))


class ChangeImpactTests(unittest.TestCase):
    def test_reordered_defines_invalidate_and_reverse_graph_handles_deep_chains(self):
        a = deepcopy(DATA)
        b = deepcopy(DATA)
        a["defines"] = {"A": "1", "B": "2"}
        b["defines"] = {"B": "2", "A": "1"}
        self.assertNotEqual(elaboration.config_digest(a), elaboration.config_digest(b))
        self.assertNotEqual(elaboration.config_parts(a)["defines"], elaboration.config_parts(b)["defines"])
        edges = {str(i): [str(i + 1)] for i in range(3000)}
        reverse = elaboration.include_reverse(edges)
        self.assertEqual(len(elaboration.include_ancestors(reverse, ["3000"])), 3001)

    def test_unchanged_has_no_impact_and_stage_order_is_fixed(self):
        r = ed.change_impact(stored(DATA), deepcopy(DATA))
        self.assertEqual(r['scope'], 'none')
        self.assertEqual(r['stages'], ed.IMPACT_STAGES)
        self.assertEqual(r['incremental'], 'optional')

    def test_definition_change_reaches_instances_and_trace_candidates(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'module leaf; wire x; endmodule'
        traces = {'top.u0': ['T1'], 'top.u1': ['T2'], 'top': ['T0']}
        r = ed.change_impact(stored(DATA), new, traces=traces)
        self.assertEqual(r['affectedPaths'], ['top.u0', 'top.u1'])
        self.assertEqual(r['traceCandidates'], dict(status='partial', candidates=['T1', 'T2'], unconfirmed=['T0']))

    def test_trace_stage_is_unknown_without_trace_data(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'x'
        self.assertEqual(ed.change_impact(stored(DATA), new)['traceCandidates']['status'], 'unknown')

    def test_define_parameter_and_filelist_order_change_the_profile_digest(self):
        base = elaboration.config_digest(DATA)
        for edit in (lambda d: d['defines'].update(B='1'), lambda d: d['parameters'].update(W=16),
                     lambda d: d['sources'].reverse()):
            new = deepcopy(DATA)
            edit(new)
            self.assertNotEqual(elaboration.config_digest(new), base)
            self.assertEqual(ed.change_impact(stored(DATA), new)['scope'], 'all')

    def test_missing_stored_digest_is_all_not_none(self):
        self.assertEqual(ed.change_impact({}, DATA)['scope'], 'all')


class ReresolutionTests(unittest.TestCase):
    def test_vanished_instance_gets_candidates_and_is_never_auto_replaced(self):
        now = [ITEMS[0], dict(path='top.v0', parent='top', module='leaf', artifactId='F2')]
        rows = ed.reresolution_candidates(stored(DATA), now)
        self.assertEqual([r['oldPath'] for r in rows], ['top.u0', 'top.u1'])
        for r in rows:
            self.assertEqual(r['candidates'], ['top.v0'])
            self.assertEqual(r['status'], 'candidates')
            self.assertFalse(r['autoReplaced'])

    def test_no_same_module_is_unresolved_and_present_instances_are_not_listed(self):
        rows = ed.reresolution_candidates(stored(DATA), [ITEMS[0], ITEMS[1]])
        self.assertEqual([r['oldPath'] for r in rows], ['top.u1'])
        self.assertEqual(rows[0]['candidates'], ['top.u0'])
        gone = ed.reresolution_candidates(stored(DATA), [ITEMS[0]])
        self.assertTrue(all(r['status'] == 'unresolved' for r in gone))

    def test_bad_inputs_do_not_raise(self):
        self.assertEqual(ed.reresolution_candidates(None, None), [])
        self.assertEqual(ed.reresolution_candidates({'items': ['x', {}]}, [5]), [])

    def test_change_impact_carries_reresolution_when_current_items_given(self):
        now = [ITEMS[0], dict(path='top.v0', parent='top', module='leaf', artifactId='F2')]
        r = ed.change_impact(stored(DATA), deepcopy(DATA), current_items=now)
        self.assertEqual([x['oldPath'] for x in r['reresolution']], ['top.u0', 'top.u1'])
        self.assertTrue(all(x['autoReplaced'] is False and x['candidates'] == ['top.v0'] for x in r['reresolution']))

    def test_change_impact_without_current_items_has_no_reresolution(self):
        self.assertEqual(ed.change_impact(stored(DATA), deepcopy(DATA))['reresolution'], [])


class StagedImpactTests(unittest.TestCase):
    def stages(self, result):
        return {r['stage']: r for r in result['stageResults']}

    def test_unchanged_has_every_stage_empty(self):
        r = ed.change_impact(stored(DATA), deepcopy(DATA))
        self.assertEqual([s['stage'] for s in r['stageResults']], ed.IMPACT_STAGES)
        self.assertTrue(all(s['state'] == 'none' and s['items'] == [] for s in r['stageResults']))

    def test_stages_follow_file_include_definition_instance_connection_trace(self):
        data = deepcopy(DATA)
        data['sources'][1]['text'] = 'module leaf; `include "d.svh"\nendmodule'
        data['includes'] = [dict(id='I1', path='d.svh', text='wire x;')]
        data['includeEdges'] = {'F2': ['I1']}
        old = stored(data)
        new = deepcopy(data)
        new['includes'][0]['text'] = 'wire y;'
        r = ed.change_impact(old, new, traces={'top.u0': ['T1'], 'top': ['T0']})
        s = self.stages(r)
        self.assertEqual(r['scope'], 'instances')
        self.assertEqual(s['changed_file']['items'], ['I1'])
        self.assertEqual(s['include_dependency']['items'], ['F2'])
        self.assertEqual(s['definition']['items'], ['leaf'])
        self.assertEqual(s['instance']['items'], ['top.u0', 'top.u1'])
        self.assertEqual(s['connection_type_dependency']['items']['connections'], ['top'])
        self.assertEqual(s['trace_candidate']['items'], ['T1'])
        self.assertEqual([x['stage'] for x in r['stageResults']], ed.IMPACT_STAGES)

    def test_type_and_dependency_changes_are_unknown_not_narrowed(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'module leaf; endmodule // x'
        stage = self.stages(ed.change_impact(stored(DATA), new))['connection_type_dependency']
        self.assertEqual(stage['state'], 'partial')
        self.assertEqual((stage['items']['types'], stage['items']['dependencies']), (['top', 'top.u0', 'top.u1'],) * 2)
        self.assertEqual(stage['items']['conservative'], ['types', 'dependencies'])
        self.assertEqual(self.stages(ed.change_impact(stored(DATA), new))['trace_candidate']['state'], 'unknown')

    def test_all_scope_lists_every_instance_as_connection_and_type_candidate(self):
        new = deepcopy(DATA)
        new['defines']['B'] = '1'
        items = self.stages(ed.change_impact(stored(DATA), new))['connection_type_dependency']['items']
        self.assertEqual(items['connections'], ['top', 'top.u0', 'top.u1'])
        self.assertEqual(items['types'], ['top', 'top.u0', 'top.u1'])

    def test_untraced_instances_make_trace_stage_partial_with_unconfirmed_traces(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'module leaf; wire x; endmodule'
        r = ed.change_impact(stored(DATA), new, traces={'top.u0': ['T1'], 'top': ['T0']})
        self.assertEqual(r['traceCandidates'], dict(status='partial', candidates=['T1'], unconfirmed=['T0']))
        trace = self.stages(r)['trace_candidate']
        self.assertEqual((trace['state'], trace['items'], trace['unconfirmed']), ('partial', ['T1'], ['T0']))

    def test_trace_stage_is_known_only_when_no_instance_is_untraced(self):
        r = ed.change_impact(stored(DATA), dict(deepcopy(DATA), defines={'A': '2'}), traces={'top': ['T0']})
        self.assertEqual(r['traceCandidates'], dict(status='known', candidates=['T0'], unconfirmed=[]))

    def test_profile_change_is_all_and_include_stage_is_unknown(self):
        new = deepcopy(DATA)
        new['defines']['B'] = '1'
        s = self.stages(ed.change_impact(stored(DATA), new))
        self.assertEqual(s['definition']['state'], 'all')
        self.assertEqual(s['include_dependency']['state'], 'unknown')
        self.assertEqual(s['instance']['items'], ['top', 'top.u0', 'top.u1'])

    def test_parser_version_difference_invalidates_everything(self):
        old = stored(DATA)
        old['configDigest'] = 'older-parser-digest'
        r = ed.change_impact(old, deepcopy(DATA))
        self.assertEqual((r['scope'], r['changedParts']), ('all', ['parser']))
        self.assertEqual(r['affectedPaths'], ['top', 'top.u0', 'top.u1'])

    def test_include_change_without_edges_is_all(self):
        data = deepcopy(DATA)
        data['includes'] = [dict(id='I1', path='d.svh', text='a')]
        data.pop('includeEdges')
        old = stored(data)
        new = deepcopy(data)
        new['includes'][0]['text'] = 'b'
        self.assertEqual(ed.change_impact(old, new)['scope'], 'all')

    def test_package_only_file_change_cannot_be_narrowed(self):
        data = deepcopy(DATA)
        data['sources'].append(dict(id='F3', path='p.sv', text='package p; endpackage'))
        old = stored(data)
        new = deepcopy(data)
        new['sources'][2]['text'] = 'package p; localparam A=1; endpackage'
        r = ed.change_impact(old, new)
        self.assertEqual((r['scope'], r['changedFiles']), ('all', ['F3']))


COMPONENT = dict(id='C1', extensions=dict(semiconductor=dict(rtlTopModule='top', rtlInstancePath=['u0'], rtlArtifactId='ART', rtlModule='leaf')))
TRACE = dict(id='T1', kind='Trace', relation='implemented_by', scope=['P'], to=dict(id='ART'))


class FakeModel:
    profile = 'P'

    def __init__(self, traces, components, module='leaf'):
        self.by_kind = {'Trace': traces, 'Component': components}
        self.records = {c['id']: c for c in components}
        self.typed_components = {c['id']: dict(instanceCheck=dict(status='matched', module=module, parameters={}, ports=[]))
                                 for c in components}
        self._rtl_instance_lock = threading.Lock()
        self._rtl_instances = None


class ProductionTraceAndUntracedTests(unittest.TestCase):
    def test_eligible_trace_maps_to_its_path_checked_instance(self):
        import rtl_semantic_store
        with patch('reviews._eligible', return_value=True), patch('model_loader.profiles', return_value=['P']):
            self.assertEqual(rtl_semantic_store.trace_candidates(FakeModel([TRACE], [COMPONENT])), {'top.u0': ['T1']})

    def test_trace_without_path_checked_instance_is_unknown_not_empty(self):
        import rtl_semantic_store
        with patch('reviews._eligible', return_value=True), patch('model_loader.profiles', return_value=['P']):
            self.assertIsNone(rtl_semantic_store.trace_candidates(FakeModel([TRACE], [])))
            self.assertIsNone(rtl_semantic_store.trace_candidates(FakeModel([TRACE], [COMPONENT], module='other')))

    def test_no_eligible_trace_is_known_and_empty(self):
        import rtl_semantic_store
        with patch('reviews._eligible', return_value=True), patch('model_loader.profiles', return_value=['P']):
            self.assertEqual(rtl_semantic_store.trace_candidates(FakeModel([], [COMPONENT])), {})

    def test_run_passes_trace_candidates_to_the_comparison(self):
        changed = deepcopy(DATA)
        changed['sources'][1]['text'] = 'module leaf; wire x; endmodule'
        worker = SimpleNamespace(returncode=0, stdout=json.dumps(dict(status='elaborated', items=deepcopy(ITEMS), diagnostics='')))
        with patch('elaboration.payload', return_value=changed), patch('elaboration.subprocess.run', return_value=worker), \
                patch('reviews._eligible', return_value=True), patch('model_loader.profiles', return_value=['P']):
            result = elaboration.run(FakeModel([TRACE], [COMPONENT]), baseline=stored(DATA))
        self.assertEqual(result['_impact']['affectedPaths'], ['top.u0', 'top.u1'])
        self.assertEqual(result['_impact']['traceCandidates'], dict(status='partial', candidates=['T1'], unconfirmed=[]))

    def test_instances_untraced_for_package_or_macro_dependencies_are_unknown_not_unaffected(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'module leaf; wire x; endmodule'
        r = ed.change_impact(stored(DATA), new)
        self.assertEqual(r['scope'], 'instances')
        self.assertEqual(r['unknownPaths'], ['top'])
        self.assertIn('package', r['unknownReason'])

    def test_profile_wide_change_has_no_unknown_instances(self):
        r = ed.change_impact(stored(DATA), dict(deepcopy(DATA), defines={'A': '2'}))
        self.assertEqual((r['scope'], r['unknownPaths']), ('all', []))


class LineMoveApprovalTests(unittest.TestCase):
    """docs/10 §1/§4: a position-only change keeps approval only for identical content that resolves uniquely."""

    def setUp(self):
        import json, shutil
        import resolver
        from source_index import open_source
        self.resolver, self.open_source = resolver, open_source
        fixture = ROOT / 'examples/sync_fifo'
        self.anchor = json.loads((fixture / '.sael/anchors/ANC-RTL-WR-ACCEPT.json').read_text('utf8'))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'project' / 'rtl/sync_fifo.sv'
        shutil.copytree(fixture, Path(tmp.name) / 'project')
        self.text = self.path.read_bytes().decode('utf8')

    def resolve(self, text):
        self.path.write_bytes(text.encode('utf8'))
        return self.resolver.resolve(self.open_source(self.path), self.anchor)

    def test_pure_line_move_keeps_content_and_resolves_to_shifted_span(self):
        span = self.anchor['snapshot']['span']
        found = self.resolve('// c\n' * 3 + self.text)
        self.assertEqual(found['status'], 'resolved')
        self.assertEqual(found['candidates'][0]['startLine'], span['startLine'] + 3)
        self.assertEqual(found['candidates'][0]['endLine'], span['endLine'] + 3)

    def test_move_with_edited_content_or_duplicate_does_not_resolve_as_unchanged(self):
        line = self.anchor['snapshot']['span']['startLine']
        rows = self.text.split('\n')
        rows[line - 1] = rows[line - 1].replace('wr_en', 'wr_en_x', 1)
        self.assertNotEqual(self.resolve('// c\n' + '\n'.join(rows))['status'], 'resolved')
        rows = self.text.split('\n')
        rows.insert(line, rows[line - 1])
        self.assertEqual(self.resolve('\n'.join(rows))['status'], 'ambiguous')


class IncrementalVersusFullTests(unittest.TestCase):
    """Full re-analysis is the oracle: the narrowed set must cover every instance whose result really changed."""
    LEAF = 'module leaf(input [3:0] a); endmodule\n'
    TOP = 'module top; leaf u0(.a(4\'d0)); leaf u1(.a(4\'d1)); endmodule\n'

    def data(self, leaf, top=None):
        return dict(sources=[dict(id='A', path='leaf.sv', text=leaf), dict(id='B', path='top.sv', text=top or self.TOP)],
                    includes=[], includeEdges={}, tops=['top'], defines={}, parameters={}, includeDirs=[], hasIncludes=False)

    def signature(self, result):
        import json
        return {r['path']: json.dumps([r.get('connections'), r.get('parameterBindings')], sort_keys=True, default=str)
                for r in result['items']}

    def compare(self, leaf_after, top_after=None):
        before, after = self.data(self.LEAF), self.data(leaf_after, top_after)
        r0, r1 = elaboration.compile_profile(before), elaboration.compile_profile(after)
        self.assertEqual((r0['status'], r1['status']), ('elaborated', 'elaborated'), (r0.get('diagnostics'), r1.get('diagnostics')))
        old = dict(stored(before, r0['items']))
        impact = ed.change_impact(old, after)
        s0, s1 = self.signature(r0), self.signature(r1)
        full = {p for p in set(s0) | set(s1) if s0.get(p) != s1.get(p)}
        return impact, full

    def test_interface_change_is_covered_by_the_narrowed_set(self):
        impact, full = self.compare('module leaf(input [7:0] a); endmodule\n')
        self.assertEqual(impact['scope'], 'instances')
        self.assertTrue(full)
        self.assertLessEqual(full, set(impact['affectedPaths']) | set(impact['connectionPaths']))
        for path in impact['unaffectedPaths']:
            self.assertNotIn(path, full - set(impact['connectionPaths']))

    def test_body_only_change_changes_no_result_and_narrowed_set_is_still_a_superset(self):
        impact, full = self.compare('module leaf(input [3:0] a); wire w; endmodule\n')
        self.assertEqual(full, set())
        self.assertEqual(impact['affectedPaths'], ['top.u0', 'top.u1'])

    def test_top_only_change_never_misses_changed_instances(self):
        impact, full = self.compare(self.LEAF, "module top; leaf u0(.a(4'd9)); leaf u1(.a(4'd1)); endmodule\n")
        self.assertIn('top', impact['affectedPaths'])
        self.assertLessEqual(full, set(impact['affectedPaths']))

    def test_incremental_stays_optional(self):
        impact, _ = self.compare('module leaf(input [7:0] a); endmodule\n')
        self.assertEqual(impact['incremental'], 'optional')


FRONTEND_SRC = """module leaf #(parameter W=4, localparam L=W*2)(input [W-1:0] a); endmodule
module top #(parameter N=2); localparam M=1;
leaf #(.W(8)) u0(.a(8'd0));
leaf u1[1:0](.a(4'd0));
for (genvar i=0;i<2;i++) begin : g leaf #(.W(i+1)) v(.a({i+1{1'b0}})); end
if (N==3) begin : no leaf w(.a(4'd0)); end
endmodule
"""


def frontend(parameters=None, text=FRONTEND_SRC):
    data = dict(sources=[dict(id="A", path="t.sv", text=text)], includes=[], tops=["top"],
                defines={}, parameters=parameters or {}, includeDirs=[], hasIncludes=False)
    return elaboration.compile_profile(data)


class FrontendResultTests(unittest.TestCase):
    def test_multidimensional_instance_array_preserves_declared_indices(self):
        result = compile_text("module leaf; endmodule module top; leaf u[1:0][2:1](); endmodule")
        rows = result["items"]
        self.assertEqual([ed.display_path(r["pathSegments"]) for r in rows], [r["path"] for r in rows])
        self.assertEqual({r["path"] for r in rows}, {"top", "top.u[0][1]", "top.u[0][2]",
                                                     "top.u[1][1]", "top.u[1][2]"})
        normalized = ed.from_result(result)
        self.assertEqual(len({r["instanceId"] for r in normalized["instances"]}), 5)

    def setUp(self):
        self.result = frontend()
        self.out = ed.from_result(self.result, top="top")
        self.by_path = {i["displayPath"]: i for i in self.out["instances"]}

    def params(self, path):
        return {p["parameterRef"]: p for p in self.by_path[path]["parameters"]}

    def test_frontend_result_is_elaborated_and_clean(self):
        self.assertEqual(self.result["status"], "elaborated", self.result.get("diagnostics"))
        self.assertEqual(self.out["diagnostics"], [])

    def test_path_segments_cover_instance_array_and_generate(self):
        self.assertEqual(set(self.by_path), {"top", "top.u0", "top.u1[0]", "top.u1[1]",
                                             "top.g[0].v", "top.g[1].v"})
        kinds = [s["kind"] for s in self.by_path["top.g[1].v"]["pathSegments"]]
        self.assertEqual(kinds, ["instance", "generate", "array_index", "instance"])
        self.assertEqual(self.by_path["top.u1[1]"]["pathSegments"][-1], dict(kind="array_index", name="u1", index=1))

    def test_ids_are_distinct_and_definition_is_a_separate_id(self):
        ids = [i["instanceId"] for i in self.out["instances"]]
        self.assertEqual(len(ids), len(set(ids)))
        u0 = self.by_path["top.u0"]
        self.assertNotEqual(u0["instanceId"], u0["definitionId"])
        self.assertEqual(u0["definitionId"], self.by_path["top.u1[0]"]["definitionId"])

    def test_unselected_generate_branch_is_not_active(self):
        self.assertFalse(any("no" in i["displayPath"].split(".") for i in self.out["instances"]))
        self.assertEqual([u["name"] for u in self.out["unselected"]], ["no"])

    def test_sources_come_from_frontend_evidence(self):
        self.assertEqual(self.params("top.u0")["W"]["source"], "instance_override")
        self.assertEqual(self.params("top.u0")["W"]["value"], "8")
        self.assertEqual(self.params("top.u1[0]")["W"]["source"], "default")
        self.assertEqual(self.params("top.g[1].v")["W"]["value"], "2")
        self.assertEqual(self.params("top.g[1].v")["W"]["source"], "instance_override")
        self.assertEqual(self.params("top.u0")["L"]["resolution"], "unknown")
        self.assertNotIn("value", self.params("top.u0")["L"])
        w = self.params("top.u0")["W"]
        self.assertEqual(w["expressionSpan"]["line"], 3)
        self.assertIn("logic", w["typeRef"])

    def test_profile_override_changes_value_and_source_for_top_only(self):
        out = ed.from_result(frontend({"N": "3"}), top="top")
        by = {i["displayPath"]: i for i in out["instances"]}
        n = {p["parameterRef"]: p for p in by["top"]["parameters"]}["N"]
        self.assertEqual((n["source"], n["value"]), ("profile_override", "3"))
        self.assertIn("top.no.w", by)
        self.assertEqual(out["unselected"], [])
        base = {p["parameterRef"]: p for p in self.by_path["top"]["parameters"]}["N"]
        self.assertEqual((base["source"], base["value"]), ("default", "2"))

    def test_profiles_differ_in_digest_and_cannot_be_mixed(self):
        a = dict(tops=["top"], defines={}, parameters={}, includeDirs=[], includes=[],
                 sources=[dict(id="A", path="t.sv", text=FRONTEND_SRC)])
        b = deepcopy(a)
        b["parameters"] = {"N": "3"}
        with self.assertRaisesRegex(ValueError, "parameters"):
            elaboration.require_same_profile(a, b)

    def test_parser_version_change_is_named_in_invalidation(self):
        data = dict(tops=["top"], defines={}, parameters={}, includeDirs=[], includes=[],
                    sources=[dict(id="A", path="t.sv", text=FRONTEND_SRC)])
        stored = dict(configDigest="older-parser-digest", configParts=elaboration.config_parts(data))
        self.assertEqual(elaboration.invalidated_by(stored, data), ["parser"])
        self.assertEqual(elaboration.invalidated_by({}, data), ["unknown"])

    def test_top_changes_identity(self):
        other = ed.from_result(self.result, top="other")
        self.assertNotEqual({i["instanceId"] for i in other["instances"]},
                            {i["instanceId"] for i in self.out["instances"]})

    def test_failed_result_yields_no_instances(self):
        out = ed.from_result(frontend(text="module top; missing u(); endmodule\n"), top="top")
        self.assertEqual((out["instances"], out["status"]), ([], "error"))
        self.assertEqual(ed.from_result(None)["instances"], [])

    def test_boundary_zero_value_and_overridden_top_without_profile_name_is_unknown(self):
        out = ed.from_result(frontend(text="module top #(parameter Z=0); endmodule\n"), top="top")
        z = out["instances"][0]["parameters"][0]
        self.assertEqual((z["parameterRef"], z["value"], z["source"]), ("Z", "0", "default"))
        raw = [dict(pathSegments=[dict(kind="instance", name="top")], active=True,
                    parameters=[dict(parameterRef="Z", source=None, resolution="resolved", value="1")])]
        got = ed.normalize(raw)
        self.assertEqual(got["instances"][0]["parameters"][0]["resolution"], "unknown")
        self.assertNotIn("value", got["instances"][0]["parameters"][0])


class ElaborationSourceTests(unittest.TestCase):
    def elab(self, text, parameters=None):
        data = dict(sources=[dict(id="A", path="t.sv", text=text)], includes=[], tops=["top"],
                    defines={}, parameters=parameters or {}, includeDirs=[], hasIncludes=False, includeEdges={})
        return elaboration.compile_profile(data)

    def bindings(self, result, path):
        return {b["parameterRef"]: b for b in next(r for r in result["items"] if r["path"] == path)["parameterBindings"]}

    def test_multidimensional_array_with_equal_ranges_keeps_every_index(self):
        result = self.elab("module leaf; endmodule\nmodule top; leaf u[1:0][1:0](); endmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        self.assertEqual({r["path"] for r in result["items"]},
                         {"top", "top.u[0][0]", "top.u[0][1]", "top.u[1][0]", "top.u[1][1]"})
        out = ed.from_result(result, top="top")
        self.assertEqual(len({i["instanceId"] for i in out["instances"]}), 5)
        self.assertEqual(out["diagnostics"], [])

    def test_localparam_is_unknown_and_type_parameter_is_bound(self):
        result = self.elab("module leaf #(parameter W=1, parameter type T=logic, localparam L=W*2); endmodule\n"
                           "module top; leaf u(); endmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        b = self.bindings(result, "top.u")
        self.assertEqual((b["L"]["source"], b["L"]["resolution"]), (None, "unknown"))
        self.assertNotIn("value", b["L"])
        self.assertEqual((b["W"]["source"], b["W"]["value"]), ("default", "1"))
        self.assertEqual((b["T"]["source"], b["T"]["resolution"]), ("default", "resolved"))
        self.assertIn("logic", b["T"]["typeRef"])

    def test_defparam_value_is_unknown_not_default(self):
        result = self.elab("module leaf #(parameter W=1, localparam L=W*2); endmodule\n"
                           "module top; leaf u(); defparam u.W = 5; endmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        b = self.bindings(result, "top.u")
        self.assertEqual((b["W"]["source"], b["W"]["resolution"], b["W"]["expressionSpan"]), (None, "unknown", None))
        self.assertNotIn("value", b["W"])
        self.assertEqual((b["L"]["source"], b["L"]["resolution"]), (None, "unknown"))
        self.assertNotIn("value", b["L"])
        out = ed.from_result(result, top="top")
        w = {p["parameterRef"]: p for i in out["instances"] if i["displayPath"] == "top.u" for p in i["parameters"]}["W"]
        self.assertEqual((w["source"], w["resolution"]), (None, "unknown"))
        self.assertNotIn("value", w)

    def test_profile_override_has_no_default_expression_span(self):
        result = self.elab("module top #(parameter N=2); endmodule\n", {"N": "3"})
        n = self.bindings(result, "top")["N"]
        self.assertEqual((n["source"], n["value"], n["expressionSpan"]), ("profile_override", "3", None))

    def test_type_parameter_span_is_the_adopted_type_expression(self):
        text = ("module leaf #(parameter type T=logic[7:0]) (); endmodule\n"
                "module top; leaf u(); leaf #(.T(logic[3:0])) v(); endmodule\n")
        result = self.elab(text)
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        default = self.bindings(result, "top.u")["T"]
        override = self.bindings(result, "top.v")["T"]
        self.assertEqual((default["source"], default["resolution"]), ("default", "resolved"))
        self.assertEqual(text[default["expressionSpan"]["start"]:default["expressionSpan"]["end"]], "logic[7:0]")
        self.assertEqual((override["source"], override["value"]), ("instance_override", "logic[3:0]"))
        self.assertEqual(text[override["expressionSpan"]["start"]:override["expressionSpan"]["end"]], "logic[3:0]")

    def test_unpacked_port_width_is_unknown_and_packed_width_still_resolves(self):
        out = ed.from_result(self.elab("module leaf #(parameter W=2) (input logic [3:0] p, input logic [3:0] b [W]);"
                                       " endmodule\nmodule top; leaf u(); endmodule\n"), top="top")
        u = {i["displayPath"]: i for i in out["instances"]}["top.u"]
        widths = {p["name"]: p["width"]["resolved"] for p in u["ports"]}
        self.assertEqual(widths, {"p": 4, "b": None})

    def test_port_width_keeps_resolved_value_and_declared_expression(self):
        out = ed.from_result(self.elab("module leaf #(parameter W=4) (input logic [W-1:0] a); endmodule\n"
                                       "module top; leaf u(.a()); endmodule\n"), top="top")
        u = {i["displayPath"]: i for i in out["instances"]}["top.u"]
        self.assertEqual(u["ports"][0]["width"], {"resolved": 4, "expression": "logic [W-1:0]"})

    def test_provenance_is_kept_and_absent_result_has_none(self):
        ok = ed.from_result(self.elab("module top; endmodule\n"), top="top")
        self.assertIn("normalizedDigest", ok["provenance"])
        self.assertIn("executionEvidence", ok["provenance"])
        self.assertEqual(ed.from_result(None)["provenance"], {})


def crow(text, **kw):
    row = dict(port="p", direction="ArgumentDirection.In", state="connected", actualText=text,
               actualSpan=dict(start=10, end=10 + len(text or "")), formalWidth=None)
    row.update(kw)
    return row


class ConnectionIRTests(unittest.TestCase):
    W = {"a": 4, "b": 8}
    R = {"b": (7, 0), "a": (3, 0)}

    def test_output_drives_actual_lvalues_and_uses_formal_width(self):
        ir = ed.connection_ir(crow("{a, b[3:0]}", direction="output", formalWidth=6,
                                   actualWidth=8, conversion="zero_extend"), self.R, self.W)
        self.assertEqual(ir["sourceEndpoints"][0]["portOrSignalRef"], "p")
        self.assertEqual({x["portOrSignalRef"] for x in ir["targetEndpoints"]}, {"a", "b"})
        self.assertEqual(sorted((x["sourceLsbOffset"], x["length"]) for x in ir["bitMapping"]),
                         [(0, 4), (4, 2)])
        self.assertEqual(ir["conversion"], [dict(kind="zero_extend", fromWidth=6, toWidth=8)])

    def test_concat_part_select_and_extension_map_to_bit_segments(self):
        ir = ed.connection_ir(crow("{a, b[3:0], 2'b01}", formalWidth=16, conversion="zero_extend"), self.R, self.W)
        self.assertEqual(ir["certainty"], "exact")
        self.assertEqual([(s["targetLsbOffset"], s["length"], s["sourceLsbOffset"]) for s in ir["bitMapping"]],
                         [(2, 4, 0), (6, 4, 0)])
        self.assertEqual({e["selection"] for e in ir["sourceEndpoints"]}, {"whole", "packed_slice"})
        self.assertEqual(ir["conversion"], [dict(kind="zero_extend", fromWidth=10, toWidth=16)])
        self.assertEqual(ir["sourceSpans"]["actual"]["start"], 10)

    def test_cast_truncation_and_unknown_signedness_extension(self):
        ir = ed.connection_ir(crow("8'(a)", formalWidth=8), None, self.W)
        self.assertEqual(ir["conversion"][0]["kind"], "cast")
        self.assertEqual(ed.connection_ir(crow("b", formalWidth=4), None, self.W)["conversion"][0]["kind"], "truncate")
        self.assertEqual(ed.connection_ir(crow("a", formalWidth=8), None, self.W)["conversion"][0]["kind"], "extension")

    def test_missing_declared_range_and_dynamic_index_are_not_guessed(self):
        ir = ed.connection_ir(crow("b[3:0]", formalWidth=4), None, self.W)
        self.assertEqual((ir["bitMapping"], ir["reason"], ir["certainty"]), (None, "declared_range_unknown", "unknown"))
        asc = ed.connection_ir(crow("b[3:0]", formalWidth=4), {"b": (0, 7)}, self.W)
        segment = asc["bitMapping"][0]
        self.assertEqual((segment["sourceLsbOffset"], segment["order"]), (4, "forward"))
        self.assertEqual(segment["sourceDeclaredRange"], {"left": 0, "right": 3})
        dyn = ed.connection_ir(crow("b[i]", formalWidth=1), None, self.W)
        self.assertEqual((dyn["bitMapping"], dyn["certainty"], dyn["reason"]), (None, "conservative", "dynamic_select"))
        self.assertEqual([(e["portOrSignalRef"], e["selection"], e["low"], e["high"]) for e in dyn["sourceEndpoints"]],
                         [("b", "dynamic", 0, 7)])
        unknown_width = ed.connection_ir(crow("b[i]", formalWidth=1), None, {"b": None})
        self.assertEqual((unknown_width["certainty"], unknown_width["sourceEndpoints"][0]["certainty"]),
                         ("unknown", "unknown"))
        self.assertEqual(ed.connection_ir(crow("f(a)"), None, self.W)["certainty"], "unknown")

    def test_special_directions_and_unconnected(self):
        for direction, reason in (("ArgumentDirection.InOut", "bidirectional_not_single_driver"),
                                  ("ArgumentDirection.Ref", "ref_unsupported")):
            ir = ed.connection_ir(crow("x", direction=direction))
            self.assertEqual((ir["bitMapping"], ir["reason"]), (None, reason))
        self.assertEqual(ed.connection_ir(crow("x", formKind="interface"))["reason"], "interface_unsupported")
        self.assertEqual(ed.connection_ir(crow(None, state="unconnected"))["reason"], "not_connected")
        self.assertEqual(ed.connection_ir(crow("x", state="unresolved"))["reason"], "connection_unresolved")

    def test_real_frontend_result_reaches_connection_ir(self):
        text = ("module leaf(input [7:0] d, output [3:0] q, input [15:0] w); endmodule\n"
                "module top; wire [7:0] a; wire [3:0] o; wire [3:0] c; wire [3:0] e;\n"
                "leaf u(.d(a), .q(o), .w({c, e, a})); endmodule\n")
        result = compile_text(text)
        out = ed.from_result(result, top="top")
        ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
        rows = {c["port"]: c for c in out["connectionIR"][ids["top.u"]]}
        item = {r["path"]: r for r in result["items"]}["top.u"]
        raw = {c["port"]: c for c in item["connections"]}
        self.assertEqual(text[raw["d"]["actualSpan"]["start"]:raw["d"]["actualSpan"]["end"]], "a")
        self.assertEqual((rows["d"]["certainty"], rows["d"]["bitMapping"][0]["length"]), ("exact", 8))
        self.assertEqual(rows["q"]["direction"], "output")
        self.assertEqual((rows["w"]["conversion"], rows["w"]["certainty"]), ([], "exact"))
        self.assertEqual(out["connectionIR"][ids["top"]], [])

    def test_real_frontend_part_select_uses_declared_range_of_parent_signal(self):
        text = ("module leaf(input [3:0] d); endmodule\n"
                "module top; wire [7:0] b; wire [0:7] c; leaf u(.d(b[5:2])); leaf v(.d(c[0:3])); endmodule\n")
        out = ed.from_result(compile_text(text), top="top")
        ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
        descending = out["connectionIR"][ids["top.u"]][0]
        ascending = out["connectionIR"][ids["top.v"]][0]
        self.assertEqual((descending["certainty"], descending["bitMapping"][0]["sourceLsbOffset"],
                          descending["bitMapping"][0]["sourceDeclaredRange"]), ("exact", 2, {"left": 5, "right": 2}))
        self.assertEqual((ascending["certainty"], ascending["bitMapping"][0]["sourceLsbOffset"],
                          ascending["bitMapping"][0]["sourceDeclaredRange"]), ("exact", 4, {"left": 0, "right": 3}))

    def test_connection_ir_is_keyed_by_instance_id_not_display_path(self):
        out = ed.from_result(compile_text("module leaf(input a); endmodule\n"
                                          "module top; leaf u[1:0](.a(1'b0)); endmodule\n"), top="top")
        self.assertEqual(set(out["connectionIR"]), {i["instanceId"] for i in out["instances"]})
        self.assertEqual(len(out["connectionIR"]), 3)
        self.assertNotIn("top.u[0]", out["connectionIR"])

    def test_profile_changes_the_converted_connection(self):
        text = ("module leaf #(parameter W=4)(input [W-1:0] d); endmodule\n"
                "module top #(parameter N=4); wire [7:0] a; leaf #(.W(N)) u(.d(a)); endmodule\n")

        def conv(params):
            data = dict(sources=[dict(id="A", path="t.sv", text=text)], includes=[], tops=["top"],
                        defines={}, parameters=params, includeDirs=[], hasIncludes=False)
            out = ed.from_result(elaboration.compile_profile(data), top="top")
            ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
            ir = out["connectionIR"][ids["top.u"]][0]
            return [(c["kind"], c["toWidth"]) for c in ir["conversion"]]
        self.assertEqual(conv({}), [("truncate", 4)])
        self.assertEqual(conv({"N": "8"}), [])
        self.assertEqual(ed.from_result(None)["connectionIR"], {})

    def test_undeclared_type_connection_is_unresolved_not_exact(self):
        out = ed.from_result(compile_text("module leaf(input [3:0] d); endmodule\n"
                                          "module top; missing_t x; leaf u(.d(x)); endmodule\n"), top="top")
        ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
        ir = out["connectionIR"][ids["top.u"]][0]
        self.assertEqual((ir["state"], ir["certainty"], ir["reason"], ir["bitMapping"]),
                         ("unresolved", "unknown", "connection_unresolved", None))

    def test_element_select_of_unpacked_or_multidimensional_signal_is_unknown(self):
        for decl, actual in (("wire [3:0] m [2]", "m[1]"), ("wire [1:0][3:0] p", "p[1]")):
            out = ed.from_result(compile_text("module leaf(input [3:0] d); endmodule\n"
                                              "module top; %s; leaf u(.d(%s)); endmodule\n" % (decl, actual)),
                                 top="top")
            ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
            ir = out["connectionIR"][ids["top.u"]][0]
            self.assertEqual(ir["sourceEndpoints"][0]["selection"], "packed_slice")
            self.assertEqual((ir["certainty"], ir["bitMapping"]), ("unknown", None))

    def test_connection_list_beyond_the_limit_is_reported(self):
        ports = ", ".join("input p%d" % i for i in range(101))
        conns = ", ".join(".p%d(1'b0)" % i for i in range(101))
        out = ed.from_result(compile_text("module leaf(%s); endmodule\nmodule top; leaf u(%s); endmodule\n"
                                          % (ports, conns)), top="top")
        ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
        self.assertEqual(len(out["connectionIR"][ids["top.u"]]), 100)
        self.assertIn("connections-truncated", [d["code"] for d in out["diagnostics"]])


class GuardChainTests(unittest.TestCase):
    TEXT = ("module top(input a, input b, input c, output reg q);\n"
            "always @* if (a) begin if (b) q = 1; else q = 0; end\n"
            "always @* case (c) 1: q = a; default: q = b; endcase\n"
            "endmodule\n")

    def records(self):
        return {r["rhs"]["text"]: r for r in ed.extract_processes(self.TEXT)}

    def test_nested_if_keeps_outer_condition_with_its_span(self):
        guards = classify_process(self.records()["1"])["guards"]
        self.assertEqual([g["text"] for g in guards], ["b", "a"])
        self.assertEqual(self.TEXT[guards[1]["start"]:guards[1]["end"]], "a")
        self.assertNotIn("negated", guards[1])

    def test_else_branch_is_negated_and_keeps_outer_condition(self):
        guards = classify_process(self.records()["0"])["guards"]
        self.assertEqual((guards[0]["text"], guards[0].get("negated")), ("b", True))
        self.assertEqual(guards[1]["text"], "a")

    def test_case_guard_is_unknown_with_selector_span(self):
        info = classify_process(self.records()["a"])
        self.assertEqual(info["certainty"], "unknown")
        selector = info["guards"][0]["selector"]
        self.assertEqual(self.TEXT[selector["start"]:selector["end"]], "c")

    def test_case_selector_and_expression_operands_are_loads(self):
        deps = classify_driver_load(ed.extract_processes(self.TEXT))
        self.assertIn("c", deps["loads"])
        self.assertIn("a", deps["loads"])
        self.assertFalse(deps["loadsComplete"])


class ProcessExtractionTests(unittest.TestCase):
    SRC = ("module top(input clk, input rst_n, input en, input d, output reg q, output w, output reg m);\n"
           "assign w = d;\n"
           "always_ff @(posedge clk or negedge rst_n) if (!rst_n) q <= 1'b0; else if (en) q <= d;\n"
           "always @(posedge clk) m = d;\n"
           "endmodule\n")

    def setUp(self):
        self.records = ed.extract_processes(self.SRC)
        self.by_kind = {}
        for r in self.records:
            self.by_kind.setdefault(r["kind"], []).append(r)

    def text(self, item):
        return self.SRC[item["span"]["start"]:item["span"]["end"]]

    def test_each_role_is_cut_from_the_real_source(self):
        cont = self.by_kind["continuous"][0]
        self.assertEqual((self.text(cont["lhs"]), self.text(cont["rhs"])), ("w", "d"))
        nba = self.by_kind["nba"]
        self.assertEqual(len(nba), 2)
        first, second = nba
        self.assertEqual((self.text(first["clock"]), self.text(first["reset"]), self.text(first["guard"])),
                         ("clk", "rst_n", "!rst_n"))
        self.assertEqual(self.text(second["guard"]), "en")
        self.assertEqual(self.text(second["reset"]), "rst_n")
        blocking = self.by_kind["blocking"][0]
        self.assertEqual(self.text(blocking["clock"]), "clk")
        self.assertIsNone(blocking["reset"])

    def test_reset_span_is_saved_separately_by_classify_process(self):
        info = classify_process(self.by_kind["nba"][0])
        self.assertEqual(set(info["spans"]), {"lhs", "rhs", "guard", "clock", "reset"})
        self.assertEqual(info["spans"]["reset"]["text"], "rst_n")
        self.assertEqual(info["statementKind"], "nonblocking_assign")
        self.assertEqual(classify_process(self.by_kind["continuous"][0])["statementKind"], "continuous_assign")

    def test_ambiguous_sensitivity_leaves_roles_unknown(self):
        src = "module t(input a, input b, input d, output reg q);\nalways @(posedge a or posedge b) q <= d;\nendmodule\n"
        rec = ed.extract_processes(src)[0]
        self.assertEqual((rec["clock"], rec["reset"]), (None, None))
        self.assertEqual(ed.extract_processes("module t; endmodule\n"), [])

    def test_else_branch_guard_is_negated_and_child_instances_are_walked(self):
        src = ("module leaf(input a, output reg y);\nalways @* y = a;\nendmodule\n"
               "module top(input c, input a, output reg q, output w);\n"
               "leaf u(.a(a), .y(w));\n"
               "always_comb if (c) q = a; else q = !a;\n"
               "endmodule\n")
        records = ed.extract_processes(src)
        child = [r for r in records if r["lhs"]["text"] == "y"]
        self.assertEqual(len(child), 1)
        self.assertIsNone(child[0]["guard"])
        true_branch = next(r for r in records if r["rhs"]["text"] == "a" and r["lhs"]["text"] == "q")
        else_branch = next(r for r in records if r["rhs"]["text"] == "!a")
        self.assertEqual((true_branch["guard"]["text"], true_branch["guard"].get("negated")), ("c", None))
        self.assertEqual((else_branch["guard"]["text"], else_branch["guard"].get("negated")), ("c", True))

    def test_case_guard_is_unknown_and_not_treated_as_unconditional(self):
        src = ("module t(input s, input d, output reg q);\n"
               "always_comb case (s) 1'b1: q = d; default: q = 1'b0; endcase\n"
               "endmodule\n")
        records = ed.extract_processes(src)
        self.assertEqual(len(records), 2)
        for rec in records:
            self.assertTrue(rec["guard"]["unknown"])
            self.assertEqual(rec["guard"]["selector"]["text"], "s")
            info = classify_process(rec)
            self.assertEqual(info["certainty"], "unknown")
            self.assertEqual(info["diagnostics"], [{"code": "guard_not_evaluated"}])
        loads = classify_driver_load(records)["loads"]
        self.assertEqual(sorted(loads["s"]), ["p0", "p1"])

    def test_nested_if_keeps_outer_condition_in_guard_chain(self):
        src = ("module t(input c, input a, input b, output reg q);\n"
               "always_comb begin if (c) begin if (a) q = b; end end\n"
               "endmodule\n")
        rec = ed.extract_processes(src)[0]
        self.assertEqual(rec["guard"]["text"], "a")
        self.assertEqual(rec["guard"]["outer"]["text"], "c")
        loads = classify_driver_load([rec])["loads"]
        self.assertEqual(sorted(loads), ["a", "b", "c"])

    def test_driver_load_over_real_records_does_not_order_processes(self):
        r = classify_driver_load(self.records)
        self.assertEqual((r["ordering"], r["timing"]), ("unspecified", "not_modeled"))
        self.assertEqual(r["multipleDrivers"], ["q"])
        self.assertIn("d", r["loads"])


class UnknownReadTests(unittest.TestCase):
    def test_complete_reads_are_reported_complete(self):
        r = classify_driver_load(ed.extract_processes("module t(input a, output w); assign w = a; endmodule\n"))
        self.assertEqual((r["loads"], r["loadsComplete"], r["unknownLoadProcesses"]), ({"a": ["p0"]}, True, []))

    def test_function_and_operator_reads_are_unknown_not_dropped(self):
        src = ("module t(input a, input b, input i, input s, output reg q, output w, output reg r);\n"
               "function automatic logic f(input logic x); return x; endfunction\n"
               "assign w = a & b;\n"
               "always_comb case (s) 1'b1: r = i; default: r = 1'b0; endcase\n"
               "always_comb q = f(b);\n"
               "endmodule\n")
        records = ed.extract_processes(src)
        r = classify_driver_load(records)
        self.assertFalse(r["loadsComplete"])
        self.assertEqual(sorted(r["unknownLoadProcesses"]), sorted(rec["id"] for rec in records))
        self.assertEqual(r["loads"]["s"], ["p1", "p2"])
        self.assertNotIn("a", r["loads"])
        self.assertNotIn("b", r["loads"])

    def test_dynamic_index_keeps_base_signal_as_unknown_load(self):
        r = classify_driver_load(ed.extract_processes(
            "module t(input [3:0] b, input [1:0] i, output reg q);\nalways_comb q = b[i];\nendmodule\n"))
        self.assertEqual(r["loads"]["b"], ["p0"])
        self.assertEqual(r["unknownLoadProcesses"], ["p0"])

    def test_missing_rhs_is_not_complete(self):
        r = classify_driver_load([dict(id="p0", kind="continuous", lhs=dict(text="w", span=dict(start=0, end=1)))])
        self.assertEqual((r["loadsComplete"], r["unknownLoadProcesses"]), (False, ["p0"]))


class ProductionProcessTests(unittest.TestCase):
    TEXT = ("module leaf(input clk, input a, output reg y);\n"
            "always @(posedge clk) y <= a;\nendmodule\n"
            "module top(input clk, input a, output w);\n"
            "leaf u(.clk(clk), .a(a), .y(w));\nassign w = a;\nendmodule\n")

    def setUp(self):
        self.result = compile_text(self.TEXT)
        self.out = ed.from_result(self.result, top="top")
        self.ids = {i["displayPath"]: i["instanceId"] for i in self.out["instances"]}

    def test_child_instance_keeps_its_own_processes_with_spans(self):
        self.assertEqual(self.result["status"], "elaborated", self.result.get("diagnostics"))
        child = self.out["processes"][self.ids["top.u"]]
        self.assertEqual([p["statementKind"] for p in child], ["nonblocking_assign"])
        lhs = child[0]["spans"]["lhs"]
        self.assertEqual((lhs["text"], self.TEXT[lhs["start"]:lhs["end"]], lhs["line"]), ("y", "y", 2))
        self.assertIn("artifactId", lhs)
        self.assertEqual(self.out["dependencies"][self.ids["top.u"]]["loads"], {"a": [child[0]["id"]]})

    def test_parent_instance_gets_only_its_own_continuous_assign(self):
        parent = self.out["processes"][self.ids["top"]]
        self.assertEqual([p["statementKind"] for p in parent], ["continuous_assign"])
        self.assertEqual(self.out["dependencies"][self.ids["top"]]["loadsComplete"], True)

    def test_blocking_and_nonblocking_drivers_are_distinguished(self):
        result = compile_text("module top(input clk, input a); logic r;\n"
                              "always @(posedge clk) r <= a;\nalways @(posedge clk) r = ~a;\nendmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        driver = {d["signal"]: d for d in result["drivers"]}["top.r"]
        self.assertEqual((driver["kind"], driver["assignments"]), ("procedural", ["blocking", "nonblocking"]))


class AliasTests(unittest.TestCase):
    def proc(self, kind, pid, lhs, rhs):
        return {"id": pid, "kind": kind, "lhs": {"text": lhs, "span": {"start": 0, "end": 1}},
                "rhs": {"text": rhs, "span": {"start": 4, "end": 5}}}

    def test_alias_is_unknown_and_not_a_driver(self):
        info = classify_process(self.proc("alias", "a", "x", "y"))
        self.assertEqual((info["statementKind"], info["certainty"]), ("alias", "unknown"))
        self.assertIn("alias_not_resolved", [d["code"] for d in info["diagnostics"]])
        r = classify_driver_load([self.proc("alias", "a", "x", "y"), self.proc("continuous", "p1", "x", "d"),
                                  self.proc("nba", "p2", "x", "e")])
        self.assertEqual(r["aliasedSignals"], ["x", "y"])
        self.assertEqual(r["multipleDrivers"], [])
        self.assertIn("a", r["unknownDriverProcesses"])
        self.assertNotIn("y", r["drivers"])

    def test_real_alias_record_if_frontend_reports_it(self):
        records = ed.extract_processes("module t(wire x, wire y); alias x = y; endmodule\n")
        for rec in records:
            if rec["kind"] == "alias":
                self.assertEqual(classify_process(rec)["certainty"], "unknown")


class StructuredIdentityTests(unittest.TestCase):
    def row(self, segments, artifact, module='leaf'):
        return dict(path='top.a.b', module=module, artifactId=artifact, line=1, pathSegments=segments)

    def test_vanished_instance_is_not_hidden_by_a_different_instance_with_the_same_path(self):
        top = dict(kind='instance', name='top')
        escaped = self.row([top, dict(kind='instance', name='a.b')], 'F2')
        nested = self.row([top, dict(kind='instance', name='a'), dict(kind='instance', name='b')], 'F3')
        rows = ed.reresolution_candidates(dict(items=[escaped, nested]), [nested])
        self.assertEqual([(r['oldArtifactId'], r['status']) for r in rows], [('F2', 'candidates')])

    def test_same_instance_id_with_changed_definition_is_present_not_a_candidate(self):
        top = dict(kind='instance', name='top')
        before = self.row([top, dict(kind='instance', name='u0')], 'F2', module='leaf')
        after = self.row([top, dict(kind='instance', name='u0')], 'F3', module='other')
        self.assertEqual(ed.reresolution_candidates(dict(items=[before]), [after]), [])

    def test_quality_gate_flags_only_repeated_identities(self):
        top = dict(kind='instance', name='top')
        escaped = self.row([top, dict(kind='instance', name='a.b')], 'F2')
        nested = self.row([top, dict(kind='instance', name='a'), dict(kind='instance', name='b')], 'F3')
        self.assertNotIn('path_duplicate', [p['problem'] for p in ed.quality_problems(dict(items=[escaped, nested]))])
        repeated = self.row([top, dict(kind='instance', name='a.b')], 'F2')
        self.assertIn('path_duplicate', [p['problem'] for p in ed.quality_problems(dict(items=[escaped, repeated]))])

    def test_legacy_rows_without_segments_keep_path_identity(self):
        legacy = [dict(path='top.a.b', module='leaf', artifactId='F2', line=1),
                  dict(path='top.a.b', module='leaf', artifactId='F3', line=1)]
        self.assertIn('path_duplicate', [p['problem'] for p in ed.quality_problems(dict(items=legacy))])


class ParameterValueLimitTests(unittest.TestCase):
    def test_value_limit_keeps_exactly_256_and_refuses_longer_text(self):
        self.assertEqual(elaboration._bounded('x' * 256), 'x' * 256)
        self.assertIsNone(elaboration._bounded('x' * 257))


class FrontendAuditTests(unittest.TestCase):
    LEAF = "module leaf(input [7:0] d, input [3:0] e, output [3:0] q); endmodule\n"

    def test_signed_implicit_conversion_keeps_source_and_sign_extends(self):
        text = ("module leaf(input [7:0] d); endmodule\n"
                "module top; logic signed [3:0] s; leaf u(.d(s)); endmodule\n")
        out = ed.from_result(compile_text(text), top="top")
        ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
        ir = out["connectionIR"][ids["top.u"]][0]
        self.assertEqual([e["portOrSignalRef"] for e in ir["sourceEndpoints"]], ["s"])
        self.assertEqual(ir["conversion"], [dict(kind="sign_extend", fromWidth=4, toWidth=8)])
        self.assertEqual(ir["certainty"], "exact")

    def test_output_port_drives_the_actual_with_truncation(self):
        text = ("module leaf(output [7:0] q); endmodule\n"
                "module top; wire [3:0] o; leaf u(.q(o)); endmodule\n")
        out = ed.from_result(compile_text(text), top="top")
        ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
        ir = out["connectionIR"][ids["top.u"]][0]
        self.assertEqual(ir["direction"], "output")
        self.assertEqual([(e["portOrSignalRef"], e["selection"]) for e in ir["sourceEndpoints"]], [("q", "whole")])
        self.assertEqual([e["portOrSignalRef"] for e in ir["targetEndpoints"]], ["o"])
        self.assertEqual(ir["conversion"], [dict(kind="truncate", fromWidth=8, toWidth=4)])
        self.assertEqual([(s["sourceLsbOffset"], s["targetLsbOffset"], s["length"]) for s in ir["bitMapping"]],
                         [(0, 0, 4)])

    def test_connection_style_is_kept_in_the_production_ir(self):
        text = self.LEAF + "module top; wire [7:0] d; wire [3:0] e; wire [3:0] q; leaf u(.d, .e(e), .q(q)); endmodule\n"
        out = ed.from_result(compile_text(text), top="top")
        ids = {i["displayPath"]: i["instanceId"] for i in out["instances"]}
        styles = {c["port"]: c["connectionStyle"] for c in out["connectionIR"][ids["top.u"]]}
        self.assertEqual(styles, {"d": "implicit_name", "e": "named", "q": "named"})
        wild = ed.from_result(compile_text(self.LEAF + "module top; wire [7:0] d; wire [3:0] e; wire [3:0] q; "
                                           "leaf u(.*); endmodule\n"), top="top")
        wild_ids = {i["displayPath"]: i["instanceId"] for i in wild["instances"]}
        self.assertEqual({c["connectionStyle"] for c in wild["connectionIR"][wild_ids["top.u"]]}, {"implicit_all"})

    def test_compound_assignment_rhs_is_the_operand_and_the_target_is_also_read(self):
        records = ed.extract_processes("module t(input a, output reg y);\nalways_comb y += a;\nendmodule\n")
        self.assertEqual(records[0]["rhs"]["text"], "a")
        r = classify_driver_load(records)
        self.assertEqual((sorted(r["loads"]), r["loadsComplete"]), (["a", "y"], True))

    def test_level_sensitive_event_is_not_a_clock_or_reset(self):
        rec = ed.extract_processes("module t(input a, output reg y);\nalways @(a) y = a;\nendmodule\n")[0]
        self.assertEqual((rec["clock"], rec["reset"]), (None, None))

    def test_task_call_is_an_unknown_statement_not_a_fake_assignment(self):
        src = ("module t(input a, output reg y); task automatic f(input x, output z); z = x; endtask\n"
               "always_comb begin f(a, y); end\nendmodule\n")
        records = ed.extract_processes(src)
        self.assertEqual([r["kind"] for r in records], ["unknown_statement"])
        r = classify_driver_load(records)
        self.assertEqual((r["loadsComplete"], r["unknownLoadProcesses"], r["drivers"]), (False, ["p0"], {}))

    def test_gate_primitive_and_alias_make_the_load_set_incomplete(self):
        gate = classify_driver_load(ed.extract_processes(
            "module t(input a, input b, output y); and g(y, a, b); endmodule\n"))
        self.assertEqual((gate["loadsComplete"], gate["unknownDriverProcesses"]), (False, ["p0"]))
        alias = classify_driver_load(ed.extract_processes("module t(input y, output x); alias x = y; endmodule\n"))
        self.assertFalse(alias["loadsComplete"])

    def test_dynamic_left_index_reads_are_not_reported_complete(self):
        records = ed.extract_processes("module t(input [1:0] i, input y, output reg [3:0] a);\n"
                                       "always_comb a[i] = y;\nendmodule\n")
        r = classify_driver_load(records)
        self.assertEqual((r["drivers"], r["loadsComplete"], r["unknownLoadProcesses"]), ({"a": ["p0"]}, False, ["p0"]))


if __name__ == '__main__':
    unittest.main()
