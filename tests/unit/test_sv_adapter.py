"""Optional pyslang integration: exact syntax anchors and stable relocation."""
from importlib.util import find_spec
from pathlib import Path
from hashlib import sha256
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import source_index
import sv_adapter
import model_loader
import reviews
import serve


class BoundedDiagnosticTest(unittest.TestCase):
    def test_retains_samples_and_exact_omitted_count(self):
        import json
        diagnostics = sv_adapter.BoundedDiagnostics()
        diagnostics.extend(f'error {i}' for i in range(5000))
        self.assertEqual(len(diagnostics), sv_adapter.MAX_DIAGNOSTICS + 1)
        self.assertEqual(diagnostics[0], 'error 0')
        self.assertEqual(diagnostics.omitted, 5000 - sv_adapter.MAX_DIAGNOSTICS)
        self.assertIn(str(diagnostics.omitted), json.loads(json.dumps(diagnostics))[-1])
        diagnostics.append('x' * 10000)
        self.assertEqual(diagnostics.omitted, 5001 - sv_adapter.MAX_DIAGNOSTICS)


@unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
class SvAdapterTest(unittest.TestCase):
    def test_list_declarators_have_independent_relocatable_anchors(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'declarations.sv'
            raw = b'module m; logic x, y; wire p, q; parameter int A=1, B=2; endmodule\n'
            path.write_bytes(raw)
            before = sv_adapter.parse(source_index.open_source(path))
            self.assertEqual(before.parseLevel, 'L1', before.diagnostics)
            extra = {n['locator']['symbol']: n for n in before.nodes if n['locator']['nodeKind'] == 'Declarator'}
            self.assertEqual(set(extra), {'m.x', 'm.y', 'm.p', 'm.q', 'm.A', 'm.B'})
            self.assertEqual(raw[extra['m.x']['startByte']:extra['m.x']['endByte']], b'x')
            self.assertEqual(raw[extra['m.B']['startByte']:extra['m.B']['endByte']], b'B=2')
            ranges = []
            for symbol, node in extra.items():
                text = raw[node['startByte']:node['endByte']]
                ranges.append(dict(id=symbol, locator=dict(type='range', textHash=sha256(text).hexdigest()),
                                   snapshot=dict(contentHash=before.hash, span=node['span'])))
            bound = before.bind(ranges)
            self.assertEqual({key: value['symbol'] for key, value in bound.items()},
                             {symbol: symbol for symbol in extra})
            anchor = dict(id='ANC-B', locator=extra['m.B']['locator'],
                          snapshot=dict(contentHash=before.hash, span=extra['m.B']['span']))
            path.write_bytes(b'// inserted\n' + raw)
            after = sv_adapter.parse(source_index.open_source(path))
            result = after.resolve([anchor])['ANC-B']
            self.assertEqual(result['status'], 'resolved')
            self.assertEqual(result['span']['startLine'], 2)

    def test_duplicate_and_removed_assignment_never_supply_a_jump(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fifo.sv"
            prefix = "module fifo(input logic a, output logic ready);\n"
            assignment = "assign ready = a;\n"
            path.write_text(prefix + assignment + "endmodule\n", encoding="utf8")
            before = sv_adapter.parse(source_index.open_source(path))
            node = next(n for n in before.nodes if n["locator"]["nodeKind"] == "ContinuousAssign")
            anchor = dict(id="ANC-READY", locator=node["locator"],
                          snapshot=dict(contentHash=before.hash, span=node["span"]))
            for body, status, count in ((assignment * 2, "ambiguous", 2), ("", "missing", 0)):
                path.write_text(prefix + body + "endmodule\n", encoding="utf8")
                current = sv_adapter.parse(source_index.open_source(path))
                result = current.resolve([anchor])["ANC-READY"]
                self.assertEqual(result["status"], status)
                self.assertEqual(result["count"], count)
                self.assertIsNone(result["span"])

    def test_literal_backticks_do_not_disable_source_anchors(self):
        raw = (b'// example `include "outside.svh"\r\n'
               b'/* documentation\r\n`timescale 1ns/1ps // */\r\n'
               b'`timescale 1ns/1ps\r\n'
               b'module m; string s = "literal `name"; assign ready = 1; endmodule\r\n')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'literal.sv'
            path.write_bytes(raw)
            source = source_index.open_source(path)
            index = sv_adapter.parse(source)
            self.assertEqual(index.parseLevel, 'L1', index.diagnostics)
            assign = next(n for n in index.nodes if n['locator']['nodeKind'] == 'ContinuousAssign')
            self.assertEqual(assign['span']['startLine'], 5)
            self.assertEqual(sv_adapter.parse_module(source, 'm').parseLevel, 'L1-selective')
            self.assertIsNone(sv_adapter._prepare_syntax(b'module m; `MACRO endmodule'))
            self.assertIsNone(sv_adapter._prepare_syntax(b'`include "outside.svh"\nmodule m; endmodule'))

    def test_selected_unit_rejects_preprocessor_includes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "unsafe.sv"
            raw = b'module m;\n`include "outside.svh"\nendmodule\n'
            path.write_bytes(raw)
            source = source_index.open_source(path)
            index = sv_adapter.parse_module(source, "m", unit_ranges=[(0, len(raw), 1, 1)])
            self.assertNotEqual(index.parseLevel, "L1-selective")
            self.assertTrue(any("Unsupported preprocessing" in d for d in index.diagnostics))
            self.assertFalse(index.nodes)

    def test_assignment_control_hints_include_enclosing_conditions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "controls.sv"
            raw = (b"module m; always_ff @(posedge clk) begin "
                   b"if (full && wr_en) q <= data; "
                   b"else case (mode) chosen: q <= other; default: q <= zero; endcase "
                   b"end endmodule\n")
            path.write_bytes(raw)
            index = sv_adapter.parse(source_index.open_source(path))
            self.assertEqual(index.parseLevel, "L1", index.diagnostics)
            controls = {(name, raw[a:b]) for name, a, b in index.assignment_controls}
            self.assertIn(("full", b"q <= data"), controls)
            self.assertIn(("wr_en", b"q <= data"), controls)
            self.assertIn(("mode", b"q <= other"), controls)
            self.assertIn(("chosen", b"q <= other"), controls)
            self.assertNotIn(("chosen", b"q <= zero"), controls)

    def test_assignment_read_hints_are_syntax_scoped_ranges(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reads.sv"
            path.write_text("module m; assign ready = valid & enabled; "
                            "always_ff @(posedge clk) q <= ready; endmodule\n", encoding="utf8")
            index = sv_adapter.parse(source_index.open_source(path))
            self.assertEqual(index.parseLevel, "L1", index.diagnostics)
            raw = path.read_bytes()
            reads = [(name, raw[start:end]) for name, start, end in index.assignment_reads]
            self.assertIn(("valid", b"ready = valid & enabled"), reads)
            self.assertIn(("ready", b"q <= ready"), reads)

    def test_indexed_module_parse_reuses_unit_boundaries(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "units.sv"
            path.write_text("module leaf(input logic clk); endmodule\n"
                            "module top(input logic clk); leaf u_leaf(.clk(clk)); endmodule\n",
                            encoding="utf8")
            source = source_index.open_source(path)
            units = sv_adapter.module_units(source)
            ordinary = sv_adapter.parse_module(source, "top")
            with patch("sv_adapter._large_units", side_effect=AssertionError("unexpected rescan")):
                indexed = sv_adapter.parse_module(source, "top", unit_ranges=units["top"])
            self.assertEqual(indexed.parseLevel, "L1-selective", indexed.diagnostics)
            self.assertEqual(indexed.nodes, ordinary.nodes)
            self.assertEqual(indexed.instances, ordinary.instances)
            self.assertEqual(indexed.instances["top"][0]["instance"], "u_leaf")

    def test_fifo_ast_anchor_relocates_after_comments(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fifo.sv"
            path.write_text("module fifo(input logic clk);\nassign ready = clk;\nendmodule\n", encoding="utf8")
            before = sv_adapter.parse(source_index.open_source(path))
            self.assertEqual(before.parseLevel, "L1", before.diagnostics)
            ports, error = before.module_ports("fifo", {})
            self.assertIsNone(error)
            self.assertEqual(ports["clk"]["direction"], "input")
            self.assertEqual(ports["clk"]["width"], 1)
            node = next(item for item in before.nodes if item["locator"]["nodeKind"] == "ModuleDeclaration")
            anchor = {
                "id": "ANC-FIFO-MODULE",
                "kind": "Anchor",
                "anchorKind": "sv_ast",
                "artifact": "ART-FIFO-RTL",
                "locator": node["locator"],
                "snapshot": {"contentHash": before.hash, "span": node["span"]},
            }
            self.assertEqual(before.resolve([anchor])[anchor["id"]]["status"], "resolved")
            path.write_text("// 日本語コメント\n// retained\n" + path.read_text(encoding="utf8"), encoding="utf8")
            after = sv_adapter.parse(source_index.open_source(path))
            result = after.resolve([anchor])[anchor["id"]]
            self.assertEqual(result["status"], "resolved", result)
            self.assertEqual(result["span"]["startLine"], node["span"]["startLine"] + 2)

            model = model_loader.Model.__new__(model_loader.Model)
            model.records = {"ART-FIFO-RTL": {"id": "ART-FIFO-RTL", "kind": "Artifact",
                                               "artifactKind": "rtl", "path": "fifo.sv"}}
            model.sources = {"ART-FIFO-RTL": source_index.open_source(path)}
            model.sv_indexes = {}
            model.anchor_spans = {}
            model.resolved = set()
            model.stale = {"ART-FIFO-RTL"}
            model.profile = "default"
            model.profiles = {"default": {}}
            model.complete = True
            model.fatal = False
            model.diagnostics = []
            assignment = "assign ready = clk;"
            selected = {
                "id": "ANC-FIFO-ASSIGN",
                "anchorKind": "range",
                "artifact": "ART-FIFO-RTL",
                "locator": {"type": "range", "textHash": sha256(assignment.encode()).hexdigest()},
                "snapshot": {"contentHash": model.sources["ART-FIFO-RTL"].hash,
                             "span": {"startLine": 4, "startColumn": 1,
                                      "endLine": 4, "endColumn": len(assignment) + 1}},
            }
            reviews._upgrade_sv_anchor(model, selected)
            self.assertEqual(selected["anchorKind"], "sv_ast")
            self.assertEqual(selected["locator"]["nodeKind"], "ContinuousAssign")
            model.check_anchor(anchor)
            self.assertIn(anchor["id"], model.resolved)
            self.assertEqual(model.anchor_spans[anchor["id"]]["startLine"], node["span"]["startLine"] + 2)
            model.records[anchor["id"]] = anchor
            model.records["ART-FIFO-RTL"].update(artifactKind="rtl", title="FIFO", path="fifo.sv",
                                                   profiles=["default"])
            visible = next(item for item in serve.display_records(model) if item.get("id") == anchor["id"])
            self.assertEqual(visible["snapshot"]["span"]["startLine"], node["span"]["startLine"] + 2)

    def test_large_file_is_partitioned_without_losing_absolute_spans(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "large.sv"
            with path.open("w", encoding="utf8", newline="\n") as stream:
                for _ in range(9):
                    stream.write("// module fake endmodule " + "x" * 999_950 + "\n")
                stream.write("module alpha; endmodule\n")
                stream.write("// 日本語\n")
                prefix = "/* 日本語 */ "
                code = "module beta(input logic clk); assign ready = clk; endmodule\n"
                stream.write(prefix + code)
            source = source_index.open_source(path)
            self.assertGreater(source.stamp[2], sv_adapter.MAX_BYTES)
            index = sv_adapter.parse(source)
            self.assertEqual(index.parseLevel, "L1", index.diagnostics)
            modules = {n["locator"]["symbol"]: n for n in index.nodes
                       if n["locator"]["nodeKind"] == "ModuleDeclaration"}
            self.assertEqual(set(modules), {"alpha", "beta"})
            self.assertEqual(modules["beta"]["span"]["startLine"], 12)
            self.assertEqual(modules["beta"]["span"]["startColumn"], len(prefix) + 1)
            selected = "assign ready = clk;"
            code = prefix + "module beta(input logic clk); " + selected + " endmodule\n"
            left = code.index(selected) + 1
            span = {"startLine":12,"startColumn":left,"endLine":12,"endColumn":left+len(selected)}
            anchor = {"id":"ANC-LARGE","locator":{"type":"range",
                "textHash":sha256(selected.encode()).hexdigest()},
                "snapshot":{"contentHash":source.hash,"span":span}}
            self.assertEqual(index.bind([anchor])["ANC-LARGE"]["nodeKind"], "ContinuousAssign")

    def test_large_scanner_handles_always_event_control_and_nested_module_spans(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.sv"
            path.write_text("module a; always @(*) begin end endmodule\n"
                            "module b; always @(posedge clk) begin end endmodule\n",
                            encoding="utf8", newline="\n")
            with patch("sv_adapter.MAX_BYTES", 64), patch("sv_adapter.MAX_LINE_BYTES", 64):
                index = sv_adapter.parse(source_index.open_source(path))
            self.assertEqual(index.parseLevel, "L1", index.diagnostics)
            modules = [item for item in index.nodes if item["locator"]["nodeKind"] == "ModuleDeclaration"]
            self.assertEqual({item["locator"]["symbol"] for item in modules}, {"a", "b"})

    def test_large_scanner_stops_at_bounded_overlong_physical_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "one_line.sv"
            path.write_bytes(b"// " + b"x" * 256 + b"\nmodule after; endmodule\n")
            with patch("sv_adapter.MAX_BYTES", 64), patch("sv_adapter.MAX_LINE_BYTES", 64):
                index = sv_adapter.parse(source_index.open_source(path))
            self.assertTrue(any("Physical source line exceeds" in d for d in index.diagnostics))
            self.assertEqual(index.parseLevel, "L0")

    def test_large_parse_stops_when_global_ast_node_budget_is_exhausted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "many_units.sv"
            path.write_text("module first; logic a; assign a = 1'b0; endmodule\n"
                            "module second; logic b; assign b = 1'b1; endmodule\n"
                            "module third(); logic c; assign c = 1'b0; endmodule\n",
                            encoding="utf8", newline="\n")
            with patch("sv_adapter.MAX_BYTES", 128), patch("sv_adapter.MAX_NODES", 6):
                index = sv_adapter.parse(source_index.open_source(path))
            modules = {item["locator"]["symbol"] for item in index.nodes
                       if item["locator"]["nodeKind"] == "ModuleDeclaration"}
            self.assertEqual(modules, {"first"})
            self.assertLessEqual(len(index.nodes), 6)
            self.assertEqual(index.parseLevel, "L1-partial")
            self.assertIn("Syntax node budget exceeded", index.diagnostics)
            self.assertEqual(index.module_ports("first", {})[1], "complete L1 parse required")
            with patch("sv_adapter.MAX_BYTES", 128), patch("sv_adapter.MAX_NODES", 64):
                targeted = sv_adapter.parse_module(source_index.open_source(path), "third")
            self.assertEqual(targeted.parseLevel, "L1-selective", targeted.diagnostics)
            ports, error = targeted.module_ports("third", {})
            self.assertIsNone(error)
            self.assertEqual(ports, {})


if __name__ == "__main__":
    unittest.main()
