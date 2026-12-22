from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import elaboration
import elaborated_design as ed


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


if __name__ == "__main__":
    unittest.main()
