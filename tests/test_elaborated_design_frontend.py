from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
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


if __name__ == "__main__":
    unittest.main()
