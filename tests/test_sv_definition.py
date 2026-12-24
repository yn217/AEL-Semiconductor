from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source
from sv_adapter import definition_at, definition_in_profile, module_reference_at, module_units


class DefinitionTests(unittest.TestCase):
    def test_cross_file_module_reference_requires_unique_profile_definition(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            top, leaf = root / "top.sv", root / "fifo.sv"
            top.write_bytes("// 信号\r\nmodule top;\r\n  fifo #(.W(8)) u_fifo();\r\nendmodule\r\n".encode())
            leaf.write_bytes("// 日本語\r\nmodule fifo #(parameter W=8)(); endmodule\r\n".encode())
            sources = {"ART-TOP": open_source(top), "ART-FIFO": open_source(leaf)}
            catalog = {"top": ("ART-TOP",), "fifo": ("ART-FIFO",)}
            model = SimpleNamespace(sources=sources, profile="default",
                profile_module_sources=lambda profile: (catalog, None),
                sv_units=lambda artifact: module_units(sources[artifact]),
                sv_navigation_units=lambda artifact: sorted((start, end)
                    for group in module_units(sources[artifact]).values() for start, end, _, _ in group))
            self.assertEqual(module_reference_at(sources["ART-TOP"], 3, 5), "fifo")
            self.assertIsNone(module_reference_at(sources["ART-TOP"], 3, 19))
            result = definition_in_profile(model, "ART-TOP", 3, 5)
            self.assertEqual(result["artifactId"], "ART-FIFO")
            self.assertEqual(result["span"], dict(startLine=2, startColumn=8, endLine=2, endColumn=12))
            catalog["fifo"] = ("ART-FIFO", "ART-TOP")
            self.assertIsNone(definition_in_profile(model, "ART-TOP", 3, 5))
            catalog.pop("fifo")
            self.assertIsNone(definition_in_profile(model, "ART-TOP", 3, 5))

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

    def test_navigation_marks_only_ast_tokens_and_reads_identifier_boundaries(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.sv"
            path.write_text("module m(input logic long_clk);\n"
                            "  logic value; // long_clk\n"
                            "  assign value = long_clk;\nendmodule\n", encoding="utf8")
            source = open_source(path)
            for column in range(18, 26):
                result = definition_at(source, 3, column)
                self.assertEqual(result["name"], "long_clk")
            self.assertIsNone(definition_at(source, 2, 20))
            self.assertIsNone(definition_at(source, 3, 26))

    def test_navigation_module_build_is_shared(self):
        import sv_adapter
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.sv"
            path.write_text("module m; endmodule\n", encoding="utf8")
            source = open_source(path)
            started, release = Event(), Event()
            calls = []
            def build(*_args):
                calls.append(1)
                started.set()
                release.wait(3)
                return ("index",)
            with patch.object(sv_adapter, "_navigation_module_impl", side_effect=build):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    first = pool.submit(sv_adapter._navigation_module, source, 0, 19)
                    self.assertTrue(started.wait(2))
                    second = pool.submit(sv_adapter._navigation_module, source, 0, 19)
                    release.set()
                    self.assertEqual(first.result(), second.result())
                    self.assertEqual(calls, [1])

    def test_navigation_excludes_nested_scopes_without_hiding_outer_references(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.sv"
            path.write_text("module m(input logic clk);\n"
                            "logic value;\n"
                            "function logic f(); return clk; endfunction\n"
                            "assign value = clk;\nendmodule\n", encoding="utf8")
            source = open_source(path)
            self.assertIsNone(definition_at(source, 3, 28))
            self.assertEqual(definition_at(source, 4, 17)["name"], "clk")
