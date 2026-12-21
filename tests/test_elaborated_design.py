import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import elaborated_design as ed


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
