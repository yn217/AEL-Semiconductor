import sys
import tempfile
import unittest
from pathlib import Path
from collections import OrderedDict
from threading import Lock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import open_source
from sv_adapter import MAX_BYTES, module_units, parse_module, parse
from model_loader import Model


def isolated_model():
    model = Model.__new__(Model)
    model._sv_unit_lock = Lock()
    model._sv_anchor_lock = Lock()
    model._sv_unit_builds = {}
    model._sv_named_builds = {}
    model._sv_named_cache = {}
    return model


class UnitStreamTest(unittest.TestCase):
    def test_anchor_cache_concurrent_eviction(self):
        from concurrent.futures import ThreadPoolExecutor
        model = isolated_model()
        model.sv_anchor_indexes = OrderedDict()

        def exercise(worker):
            for i in range(500):
                key = ('ART', (i + worker) % 12)
                model._remember_sv_anchor_index(key, key)
                cached = model._get_sv_anchor_index(key)
                if cached is not None:
                    self.assertEqual(cached, key)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(exercise, range(8)))
        self.assertLessEqual(len(model.sv_anchor_indexes), 4)

    def test_large_symbol_batch_keeps_selective_candidates(self):
        from sv_adapter import candidate_named_units, candidate_named_units_batch, named_design_units
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'many.sv'
            symbols = [f'signal_{i:04d}' for i in range(1025)]
            path.write_text('module top;\n' + '\n'.join('logic ' + s + ';' for s in symbols)
                            + '\nendmodule\n', encoding='utf8')
            source = open_source(path)
            units = sorted(u for group in named_design_units(source).values() for u in group)
            candidates = candidate_named_units_batch(source, units, symbols)
            self.assertEqual(len(candidates), len(symbols))
            for symbol in (symbols[0], symbols[-1]):
                self.assertEqual(candidates[symbol], candidate_named_units(source, units, symbol))
                self.assertTrue(candidates[symbol])

    def test_multiline_design_unit_headers(self):
        from sv_adapter import named_design_units
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'headers.sv'
            raw = (b'module\n/* name follows */ automatic\nfirst; endmodule\n'
                   b'package // comment\nsecond; endpackage\n'
                   b'module /*' + b'x' * 600 + b'*/ third; endmodule\n')
            path.write_bytes(raw)
            source = open_source(path)
            self.assertEqual(set(module_units(source)), {'first', 'third'})
            self.assertEqual(set(named_design_units(source)), {'first', 'second', 'third'})
            for name, ranges in module_units(source).items():
                index = parse_module(source, name, unit_ranges=ranges)
                self.assertEqual(index.parseLevel, 'L1-selective', index.diagnostics)

    def test_unresolved_header_is_not_silently_omitted(self):
        from sv_adapter import named_design_units
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'long.sv'
            path.write_bytes(b'module /*' + b'x' * 65536 + b'*/ hidden; endmodule\n')
            with self.assertRaisesRegex(ValueError, 'name unresolved'):
                named_design_units(open_source(path))

    def test_bulk_scan_matches_line_scan(self):
        from sv_adapter import _large_units, _skip_unit_lines
        class LineReader:
            def __init__(self, stream): self.stream = stream
            def __getattr__(self, name):
                if name == 'peek': raise AttributeError(name)
                return getattr(self.stream, name)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bulk.sv'
            path.write_bytes(b'module first;\n' +
                b'assign a = (b / c) & fn(d); // endmodule " ` \\ /*\n' * 3000 +
                b'// endmodule\n/* endmodule\n */\n(* keep = "true" *) logic x;\n'
                b'always @(*) x = a;\ninitial $display("endmodule");\n'
                b'initial $display("// endmodule");\r\n'
                b'wire \\escaped//name ; // comment\r\n'
                + b'assign x = a; // repeated " /* ` endmodule\r\n' * 3 +
                b'endmodule\nmodule second; endmodule\n')
            source = open_source(path)
            with path.open('rb') as stream:
                expected = list(_large_units(LineReader(stream), source))
            with path.open('rb') as stream:
                actual = list(_large_units(stream, source))
            self.assertEqual(actual, expected)
            with path.open('rb') as stream:
                self.assertTrue(_skip_unit_lines(stream, 'endmodule'))

    def test_bulk_scan_rejects_nul_in_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.sv'
            path.write_bytes(b'module m;\n' + b'assign a = b; // bad\0\n' + b'endmodule\n')
            with self.assertRaisesRegex(ValueError, 'Non-text'):
                module_units(open_source(path))

    def test_unterminated_unit_is_not_published_as_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'unfinished.sv'
            path.write_bytes(b'module complete; endmodule\nmodule unfinished;\n'
                             b'assign x = y; // endmodule\n')
            source = open_source(path)
            with self.assertRaisesRegex(ValueError, 'Unterminated design unit at line 2: expected endmodule'):
                module_units(source)
            with patch('sv_adapter.MAX_BYTES', 32):
                index = parse(source)
            self.assertEqual(index.parseLevel, 'L1-partial')
            self.assertTrue(any('Unterminated design unit' in message for message in index.diagnostics))

    def test_plain_line_skip_preserves_lexical_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "boundaries.sv"
            raw = (b'module first;\nassign x = a & b;\n'
                   b'assign y = z; // endmodule `ignored\n'
                   b'initial $display("// endmodule");\n'
                   b'initial $display("endmodule");\n'
                   b'/* comment\nendmodule\n*/ assign y = x;\n'
                   b'(* note = "endmodule" *) logic z;\nendmodule\n'
                   b'module second;\nassign q = z;\nendmodule\n')
            path.write_bytes(raw)
            units = module_units(open_source(path))
            self.assertEqual(set(units), {"first", "second"})
            for name in ("first", "second"):
                start, end, _, _ = units[name][0]
                expected_start = raw.index(("module " + name).encode())
                expected_end = raw.index(b"endmodule\n", expected_start) if name == "second" else raw.index(
                    b"endmodule\nmodule second", expected_start)
                self.assertEqual((start, end), (expected_start, expected_end + len(b"endmodule")))

    def test_large_parse_reuses_source_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "many.sv"
            path.write_text("".join(f"module m{i}; assign x = y; endmodule\n"
                                    for i in range(100)), encoding="utf8")
            source = open_source(path)
            original_open = Path.open
            opened = []
            def counted_open(file, *args, **kwargs):
                if file == path:
                    opened.append(file)
                return original_open(file, *args, **kwargs)
            with patch("sv_adapter.MAX_BYTES", 128), patch.object(Path, "open", counted_open):
                index = parse(source)
            self.assertEqual(index.parseLevel, "L1", index.diagnostics)
            self.assertEqual(len(index.modules), 100)
            self.assertEqual(len(opened), 1)

    def test_anchor_uses_unique_selected_module_after_global_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "many.sv"
            path.write_text("".join(f"module m{i}; assign x = y; endmodule\n"
                                    for i in range(30)), encoding="utf8")
            source = open_source(path)
            model = isolated_model()
            model.sources = {"ART": source}
            model.sv_indexes = {}
            model.sv_unit_ranges = {}
            model.sv_anchor_indexes = OrderedDict()
            with patch("sv_adapter.MAX_BYTES", 128), patch("sv_adapter.MAX_NODES", 8):
                selected = parse_module(source, "m29")
                node = next(n for n in selected.nodes
                            if n["locator"]["nodeKind"] == "ContinuousAssign")
                anchor = dict(id="ANC", locator=node["locator"],
                              snapshot=dict(contentHash=source.hash, span=node["span"]))
                index = model.sv_anchor_index("ART", anchor)
                self.assertEqual(index.resolve([anchor])["ANC"]["status"], "resolved")
                self.assertFalse(model.sv_indexes)
                self.assertIs(index, model.sv_anchor_index("ART", anchor))
            duplicate = Path(tmp) / "duplicate.sv"
            duplicate.write_text("module dup; endmodule\n" * 20, encoding="utf8")
            model.sources["DUP"] = open_source(duplicate)
            with patch("sv_adapter.MAX_BYTES", 128):
                with self.assertRaisesRegex(ValueError, "ambiguous"):
                    model.sv_anchor_index("DUP", {"locator":{"symbol":"dup"}})

    def test_medium_anchor_uses_selected_module_without_full_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'medium.sv'
            path.write_text(''.join(f'module m{i}; assign x = y; endmodule\n'
                                    for i in range(30)), encoding='utf8')
            source = open_source(path)
            model = isolated_model()
            model.sources, model.sv_indexes, model.sv_unit_ranges = {'ART': source}, {}, {}
            model.sv_anchor_indexes = OrderedDict()
            with patch('sv_adapter.SELECTIVE_INDEX_BYTES', 128), \
                 patch('sv_adapter.parse', side_effect=AssertionError('full AST must not run')):
                index = model.sv_anchor_index('ART', {'locator': {'symbol': 'm29.x'}})
            self.assertIn('m29', index.modules)
            self.assertFalse(model.sv_indexes)

    def test_package_anchor_uses_containing_unit_without_full_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'package.sv'
            path.write_text('package p; parameter int WIDTH = 8; endpackage\n'
                            'module WIDTH; endmodule\n' +
                            ''.join(f'module m{i}; endmodule\n' for i in range(30)), encoding='utf8')
            source = open_source(path)
            full = parse(source)
            node = next(n for n in full.nodes if n['locator']['nodeKind'] == 'ParameterDeclaration')
            anchor = dict(id='ANC', locator=node['locator'],
                          snapshot=dict(contentHash=source.hash, span=node['span']))
            model = isolated_model()
            model.sources, model.sv_indexes, model.sv_unit_ranges = {'ART': source}, {}, {}
            model.sv_anchor_indexes = OrderedDict()
            with patch('sv_adapter.SELECTIVE_INDEX_BYTES', 128), \
                 patch('sv_adapter.parse', side_effect=AssertionError('full AST must not run')):
                index = model.sv_anchor_index('ART', anchor)
            self.assertEqual(index.resolve([anchor])['ANC']['status'], 'resolved')
            self.assertFalse(model.sv_indexes)

    def test_batched_candidates_match_individual_scans(self):
        from sv_adapter import candidate_named_units, candidate_named_units_batch, named_design_units
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'packages.sv'
            # Place a name across the streaming chunk boundary.
            prefix = '//'.ljust(256 * 1024 - len('package p; parameter int ') - 3, 'x') + '\n'
            path.write_text(prefix + 'package p; parameter int WIDTH = 8; endpackage\n'
                            + 'package q; parameter int WIDTH_MAX = 9; endpackage\n'
                            + '// GLOBAL\n', encoding='utf8')
            source = open_source(path)
            ordered = sorted(u for entries in named_design_units(source).values() for u in entries)
            names = {'WIDTH', 'WIDTH_MAX', 'GLOBAL', 'ABSENT'}
            batch = candidate_named_units_batch(source, ordered, names)
            for name in names:
                self.assertEqual(batch[name], candidate_named_units(source, ordered, name), name)

    def test_many_candidate_groups_read_the_source_once(self):
        from sv_adapter import candidate_named_units, candidate_named_units_batch, named_design_units
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'many.sv'
            path.write_text('package p; parameter int WIDTH = 8; endpackage\n'
                            'package q; parameter int WIDTH_MAX = 9; endpackage\n', encoding='utf8')
            source = open_source(path)
            ordered = sorted(u for entries in named_design_units(source).values() for u in entries)
            names = {f'UNUSED_{i}' for i in range(2100)} | {'WIDTH', 'WIDTH_MAX'}
            original_open = Path.open
            opened = []
            def tracked_open(p, *args, **kwargs):
                if p == path:
                    opened.append(p)
                return original_open(p, *args, **kwargs)
            with patch.object(Path, 'open', tracked_open):
                batch = candidate_named_units_batch(source, ordered, names)
            self.assertEqual(len(opened), 1)
            for name in ('WIDTH', 'WIDTH_MAX', 'UNUSED_0'):
                self.assertEqual(batch[name], candidate_named_units(source, ordered, name))

    def test_same_version_package_anchor_detects_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'packages.sv'
            path.write_text('package p; parameter int WIDTH = 8; endpackage\n'
                            'package q; parameter int WIDTH = 8; endpackage\n'
                            + 'module m; endmodule\n' * 10, encoding='utf8')
            source = open_source(path)
            node = next(n for n in parse(source).nodes
                        if n['locator']['nodeKind'] == 'ParameterDeclaration')
            anchor = dict(id='ANC', locator=node['locator'],
                          snapshot=dict(contentHash=source.hash, span=node['span']))
            model = isolated_model()
            model.sources, model.sv_indexes, model.sv_unit_ranges = {'ART': source}, {}, {}
            model.sv_anchor_indexes = OrderedDict()
            with patch('sv_adapter.SELECTIVE_INDEX_BYTES', 128):
                result = model.sv_anchor_index('ART', anchor).resolve([anchor])['ANC']
            self.assertEqual(result['status'], 'ambiguous')

    def test_changed_package_anchor_does_not_trust_old_span(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'package.sv'
            raw = 'package p; parameter int WIDTH = 8; endpackage\n' + 'module m; endmodule\n' * 10
            path.write_text(raw, encoding='utf8')
            original = open_source(path)
            node = next(n for n in parse(original).nodes if n['locator']['nodeKind'] == 'ParameterDeclaration')
            anchor = dict(id='ANC', locator=node['locator'],
                          snapshot=dict(contentHash=original.hash, span=node['span']))
            path.write_text('// inserted\n' + raw, encoding='utf8')
            model = isolated_model()
            model.sources, model.sv_indexes, model.sv_unit_ranges = {'ART': open_source(path)}, {}, {}
            model.sv_anchor_indexes = OrderedDict()
            with patch('sv_adapter.SELECTIVE_INDEX_BYTES', 128), \
                 patch('sv_adapter.parse', side_effect=AssertionError('full AST must not run')):
                result = model.sv_anchor_index('ART', anchor).resolve([anchor])['ANC']
            self.assertEqual(result['status'], 'resolved')
            self.assertEqual(result['span']['startLine'], node['span']['startLine'] + 1)
            self.assertFalse(model.sv_indexes)

            from types import SimpleNamespace
            limited = isolated_model()
            limited.sources, limited.sv_indexes, limited.sv_unit_ranges = model.sources, {}, {}
            limited.sv_anchor_indexes = OrderedDict()
            with patch('sv_adapter.SELECTIVE_INDEX_BYTES', 128), patch('sv_adapter.parse_module',
                    return_value=SimpleNamespace(parseLevel='L1-partial', diagnostics=['budget'])):
                result = limited.sv_anchor_index('ART', anchor).resolve([anchor])['ANC']
            self.assertEqual(result['status'], 'resolved')
            self.assertIn('ART', limited.sv_indexes)

            # A compilation-unit declaration can share the same locator.
            # It must not be omitted by selective candidate parsing.
            path.write_text('parameter int WIDTH = 8;\n' + raw, encoding='utf8')
            model = isolated_model()
            model.sources, model.sv_indexes, model.sv_unit_ranges = {'ART': open_source(path)}, {}, {}
            model.sv_anchor_indexes = OrderedDict()
            with patch('sv_adapter.SELECTIVE_INDEX_BYTES', 128):
                result = model.sv_anchor_index('ART', anchor).resolve([anchor])['ANC']
            self.assertEqual(result['status'], 'ambiguous')
            self.assertIn('ART', model.sv_indexes)

    def test_standalone_directives_preserve_source_positions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "directives.sv"
            path.write_bytes(b"`timescale 1ns/1ps\r\n`default_nettype none\r\n"
                             b"module gate;\r\nassign x = y;\r\nendmodule\r\n`resetall\r\n")
            source = open_source(path)
            index = parse(source)
            self.assertEqual(index.parseLevel, "L1", index.diagnostics)
            self.assertIn("gate", index.modules)
            self.assertEqual(module_units(source)["gate"][0][2], 3)
            path.write_bytes(b"`include \"outside.svh\"\nmodule gate; endmodule\n")
            index = parse(open_source(path))
            self.assertEqual(index.parseLevel, "L0")
            self.assertTrue(index.diagnostics)

    def test_named_lookup_preserves_scanner_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "large.sv"
            filler = (b"//" + b"x" * 1021 + b"\n") * (MAX_BYTES // 1024 + 1)
            path.write_bytes(b"module first;\nendmodule\n" + filler +
                             b"module second;\nassign x = y;\nendmodule\n"
                             b"module third;\nendmodule\n")
            source = open_source(path)
            units = module_units(source)
            self.assertEqual(set(units), {"first", "second", "third"})
            with path.open("rb") as stream:
                for name, ranges in units.items():
                    start, end, _, _ = ranges[0]
                    stream.seek(start)
                    self.assertTrue(stream.read(end-start).startswith(("module " + name).encode()))
            index = parse_module(source, "second", unit_ranges=units["second"])
            self.assertEqual(index.parseLevel, "L1-selective", index.diagnostics)
            self.assertIn("second", index.modules)


if __name__ == "__main__":
    unittest.main()
