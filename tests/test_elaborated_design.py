import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from elaborated_design import (classify_driver_load, classify_process, expression_ir,
                               normalize_connections, parse_connection_list)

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


if __name__ == "__main__":
    unittest.main()
