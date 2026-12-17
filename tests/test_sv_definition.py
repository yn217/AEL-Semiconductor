from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source
from sv_adapter import definition_at


class DefinitionTests(unittest.TestCase):
    def test_navigation_uses_selected_unit_budget(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.sv"
            path.write_text("module m(input logic clk);\n  logic value;\n"
                            "  assign value = clk;\n" + "// padding\n" * 30 + "endmodule\n",
                            encoding="utf8")
            source = open_source(path)
            with patch("sv_adapter.MAX_BYTES", 64), patch("sv_adapter.MAX_SELECTED_UNIT_BYTES", 1024):
                result = definition_at(source, 3, 18)
            self.assertEqual(result["name"], "clk")
            self.assertEqual(result["span"]["startLine"], 1)

    def test_module_local_reference_and_crlf_coordinates(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.sv"
            path.write_bytes(("// 信号\r\nmodule m(input logic clk);\r\n"
                              "  logic value;\r\n  assign value = clk;\r\nendmodule\r\n").encode())
            source = open_source(path)
            self.assertEqual(definition_at(source, 4, 18), {
                "name": "clk", "span": dict(startLine=2, startColumn=22, endLine=2, endColumn=25)})
            self.assertIsNone(definition_at(source, 1, 4))
            self.assertIsNone(definition_at(source, 4, 16))

    def test_shadowed_names_are_not_resolved(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.sv"
            path.write_text("module m(input logic clk);\n"
                            "  logic value;\n"
                            "  always_comb begin : block_a\n"
                            "    logic value;\n"
                            "    value = clk;\n"
                            "  end\nendmodule\n", encoding="utf8")
            self.assertIsNone(definition_at(open_source(path), 5, 6))

    def test_preprocessor_is_unsupported(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.sv"
            path.write_text("module m(input logic clk);\n"
                            "  assign x = `MACRO;\nendmodule\n", encoding="utf8")
            self.assertIsNone(definition_at(open_source(path), 2, 14))
