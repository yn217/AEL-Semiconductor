from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import elaboration
import elaborated_design as ed
from elaborated_design import (classify_driver_load, classify_process, expression_ir,
                               normalize_connections, parse_connection_list)


def compile_text(text, tops=("top",)):
    data = dict(sources=[dict(id="A", path="t.sv", text=text)], includes=[], tops=list(tops),
                defines={}, parameters={}, includeDirs=[], hasIncludes=False)
    return elaboration.compile_profile(data)


class PipelineTests(unittest.TestCase):
    def state(self, result):
        return {r["stage"]: r["state"] for r in ed.stage_report(result)}

    def test_cycles(self):
        self.assertEqual(ed.include_cycles({"a": ["b"], "b": ["a"]}), [["a", "b", "a"]])
        self.assertEqual(ed.include_cycles({"a": ["b"], "b": ["c"]}), [])
        self.assertEqual(ed.include_cycles({"a": ["a"]}), [["a", "a"]])

    def test_clean_run_publishes_and_unsupported_stages_are_not_done(self):
        result = compile_text("module leaf; endmodule\nmodule top; leaf u(); endmodule\n")
        st = self.state(result)
        self.assertEqual((st[1], st[3], st[5], st[9]), ("done",) * 4)
        self.assertEqual((st[2], st[7], st[8]), ("unsupported",) * 3)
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
        self.assertEqual(r['traceCandidates'], dict(status='known', candidates=['T1', 'T2']))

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


if __name__ == '__main__':
    unittest.main()
