from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import elaboration
import elaborated_design as ed


def compile_text(text, tops=("top",)):
    data = dict(sources=[dict(id="A", path="t.sv", text=text)], includes=[], tops=list(tops),
                defines={}, parameters={}, includeDirs=[], hasIncludes=False, includeEdges={})
    return elaboration.compile_profile(data)


def states(result):
    return {r["stage"]: r["state"] for r in ed.stage_report(result)}


class IncludeEvidenceTests(unittest.TestCase):
    def test_stage_one_is_unknown_without_include_graph(self):
        result = dict(status="elaborated", items=[])
        self.assertEqual(states(result)[1], "unknown")

    def test_stage_one_is_done_with_include_graph(self):
        result = dict(status="elaborated", items=[], includeEdges={})
        self.assertEqual(states(result)[1], "done")


class ConnectionEvidenceTests(unittest.TestCase):
    def test_failed_and_limited_extraction_are_distinct_from_empty(self):
        instance = SimpleNamespace(portConnections=[1, 2])
        with patch.object(elaboration, "_connections", return_value=[{}]):
            _, evidence = elaboration._connection_evidence(None, instance, None)
        self.assertEqual((evidence["state"], evidence["total"]), ("partial", 2))
        with patch.object(elaboration, "_connections", side_effect=ValueError):
            _, evidence = elaboration._connection_evidence(None, instance, None)
        self.assertEqual(evidence["state"], "unknown")
        instance.portConnections = []
        with patch.object(elaboration, "_connections", return_value=[]):
            _, evidence = elaboration._connection_evidence(None, instance, None)
        self.assertEqual((evidence["state"], evidence["total"]), ("complete", 0))


class BindAndInterfaceTests(unittest.TestCase):
    def test_bind_instance_is_expanded_under_its_target(self):
        result = compile_text("module c; endmodule\nmodule leaf; endmodule\n"
                              "module top; leaf u(); bind leaf c c1(); endmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        self.assertIn("top.u.c1", [row["path"] for row in result["items"]])

    def test_modport_named_in_connection_is_reported(self):
        result = compile_text("module leaf(bus.m i); endmodule\n"
                              "interface bus; logic a; modport m(input a); endinterface\n"
                              "module top; bus b(); leaf u(b.m); endmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        row = next(r for r in result["items"] if r["path"] == "top.u")["connections"][0]
        self.assertEqual((row["formKind"], row["modport"]), ("interface", "m"))

    def test_unknown_modport_is_an_error_not_a_guess(self):
        result = compile_text("module leaf(bus.m i); endmodule\n"
                              "interface bus; logic a; modport m(input a); endinterface\n"
                              "module top; bus b(); leaf u(b.nope); endmodule\n")
        self.assertEqual(result["status"], "error")
        self.assertEqual(states(result)[6], "failed")


class RecursionLimitTests(unittest.TestCase):
    def test_recursive_instantiation_is_a_diagnosed_error(self):
        result = compile_text("module top; top u(); endmodule\n")
        self.assertEqual(result["status"], "error")
        self.assertIn("recursive", result["diagnostics"])
        self.assertEqual(result["items"], [])
        current, outcome = ed.publish("old", result)
        self.assertEqual(current, "old")
        self.assertFalse(outcome["published"])


def compile_with(text, parameters, tops=("top",)):
    data = dict(sources=[dict(id="A", path="t.sv", text=text)], includes=[], tops=list(tops),
                defines={}, parameters=parameters, includeDirs=[], hasIncludes=False, includeEdges={})
    return elaboration.compile_profile(data)


def bindings_of(result, path):
    row = next(r for r in result["items"] if r["path"] == path)
    return {b["parameterRef"]: b for b in row["parameterBindings"]}


class PortWidthFrontendTests(unittest.TestCase):
    def test_unpacked_port_keeps_declared_dimensions_and_leaves_width_unresolved(self):
        result = compile_text("module leaf #(parameter W=4, parameter N=2) (input logic [W-1:0] a, output logic [W-1:0] m [N]);\n"
                              "endmodule\nmodule top; leaf #(.W(8)) u(); endmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        ports = {p["name"]: p["width"] for p in next(r for r in result["items"] if r["path"] == "top.u")["ports"]}
        self.assertEqual(ports["a"], {"resolved": 8, "expression": "logic [W-1:0]"})
        self.assertEqual(ports["m"], {"resolved": None, "expression": "logic [W-1:0] [N]"})


class ParameterBindingFrontendTests(unittest.TestCase):
    def test_localparam_is_unknown_not_derived(self):
        result = compile_text("module leaf #(parameter W=4); localparam L = W*2; endmodule\n"
                              "module top; leaf u(); endmodule\n")
        binding = bindings_of(result, "top.u")["L"]
        self.assertEqual((binding["source"], binding["resolution"]), (None, "unknown"))
        self.assertNotIn("value", binding)

    def test_untouched_parameter_is_default_with_its_declaration_span(self):
        result = compile_text("module leaf #(parameter W=4); endmodule\nmodule top; leaf u(); endmodule\n")
        binding = bindings_of(result, "top.u")["W"]
        self.assertEqual((binding["source"], binding["value"], binding["resolution"]), ("default", "4", "resolved"))
        self.assertIsNotNone(binding["expressionSpan"])

    def test_instance_override_is_reported_as_such(self):
        result = compile_text("module leaf #(parameter W=4); endmodule\n"
                              "module top; leaf #(.W(8)) u(); endmodule\n")
        binding = bindings_of(result, "top.u")["W"]
        self.assertEqual((binding["source"], binding["value"]), ("instance_override", "8"))

    def test_profile_override_on_top_has_no_declaration_span(self):
        result = compile_with("module top #(parameter N=2); endmodule\n", {"N": "3"})
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        binding = bindings_of(result, "top")["N"]
        self.assertEqual((binding["source"], binding["value"], binding["resolution"]),
                         ("profile_override", "3", "resolved"))
        self.assertIsNone(binding["expressionSpan"])

    def test_type_parameter_is_elaborated_without_error(self):
        result = compile_text("module leaf #(parameter type T=logic) (); endmodule\n"
                              "module top; leaf #(.T(int)) u(); endmodule\n")
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        binding = bindings_of(result, "top.u")["T"]
        self.assertEqual((binding["source"], binding["typeRef"]), ("instance_override", "int"))

    def test_defparam_is_never_reported_as_default(self):
        result = compile_text("module leaf #(parameter W=4); endmodule\n"
                              "module top; leaf u(); defparam u.W = 5; endmodule\n")
        binding = bindings_of(result, "top.u")["W"]
        self.assertNotEqual(binding["source"], "default")
        if binding["resolution"] != "resolved":
            self.assertNotIn("value", binding)

    def test_value_beyond_the_limit_is_unknown_not_truncated(self):
        result = compile_text("module leaf #(parameter string S = \"" + "a" * 300 + "\"); endmodule\n"
                              "module top; leaf u(); endmodule\n")
        binding = bindings_of(result, "top.u")["S"]
        self.assertEqual(binding["resolution"], "unknown")
        self.assertNotIn("value", binding)


if __name__ == "__main__":
    unittest.main()
