from pathlib import Path
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import source_index
import sv_macros
from sael.parsers.sv_unit_cache import DerivedUnitCache

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


class MacroNavigationTest(unittest.TestCase):
    def model(self, root, texts):
        sources, records = {}, {}
        for i, text in enumerate(texts):
            path = root / f'{i}.sv'
            path.write_text(text, encoding='utf8')
            aid = f'ART-{i}'
            sources[aid] = source_index.open_source(path)
            records[aid] = dict(path=path.name, artifactKind='rtl')
        return SimpleNamespace(sources=sources, records=records, profile='default', profiles={
            'default': dict(orderedSources=[f'{i}.sv' for i in range(len(texts))], defines={})})

    def test_unique_literal_definition_and_source_coordinates(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), ['`define WIDTH 32\n',
                '// `WIDTH\nstring s = "`WIDTH";\n/* `WIDTH */\n日本語 `WIDTH\n'])
            found, result = sv_macros.definition(model, 'ART-1', 4, 6)
            self.assertTrue(found)
            self.assertEqual(result['artifactId'], 'ART-0')
            self.assertEqual(result['span'], dict(startLine=1, startColumn=9, endLine=1, endColumn=14))
            self.assertNotEqual(result['span'], result['expansionSpan'])
            self.assertEqual(result['expansionSpan'], dict(startLine=4, startColumn=5, endLine=4, endColumn=11))
            for line, col in ((1, 5), (2, 14), (3, 5)):
                self.assertIsNone(sv_macros.definition(model, 'ART-1', line, col)[1])

    def test_oversized_scan_is_returned_without_retention(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), ['`define W 1\n`W\n'])
            cache = DerivedUnitCache(weight=sv_macros._scan_weight, max_units=1)
            with patch.object(sv_macros, '_scan_cache', cache):
                definitions, calls, _, _ = sv_macros.scan(model.sources['ART-0'])
                self.assertIn('W', definitions)
                self.assertTrue(any(calls))
                self.assertEqual(len(cache), 0)

    def test_compiler_origins_are_unique_and_all_sources_must_be_current(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            model = self.model(root, ['`define W 1\n', '`W\n', '2\n'])
            call = dict(artifactId="ART-1", startLine=1, startColumn=1)
            a = dict(artifactId="ART-0", startLine=1, startColumn=11, endLine=1, endColumn=12)
            b = dict(artifactId="ART-2", startLine=1, startColumn=1, endLine=1, endColumn=2)
            model.elaboration_result = dict(macroProvenance=dict(tokens=[
                dict(name="W", invocation=call, origin=o) for o in (a, a, b)]))
            _, target = sv_macros.definition(model, "ART-1", 1, 2)
            self.assertEqual(target["origins"], [a, b])
            (root / "2.sv").write_text("changed\n", encoding="utf8")
            with self.assertRaises(source_index.Changed):
                sv_macros.definition(model, "ART-1", 1, 2)

    def test_incomplete_compiler_provenance_never_claims_a_unique_origin(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), ['`define W 1\n', '`W\n'])
            call = dict(artifactId='ART-1', startLine=1, startColumn=1)
            origin = dict(artifactId='ART-0', startLine=1, startColumn=9, endLine=1, endColumn=10)
            tokens = [dict(name='W', invocation=call, origin=origin)]
            model.elaboration_result = dict(macroProvenance=dict(tokens=tokens, truncated=True))
            _, result = sv_macros.definition(model, 'ART-1', 1, 2)
            self.assertEqual(result['reason'], 'incomplete-compiler-provenance')
            model.elaboration_result = dict(macroProvenance=dict(
                tokens=tokens + [dict(name='W', invocation=call, origin=None)], truncated=False))
            _, result = sv_macros.definition(model, 'ART-1', 1, 2)
            self.assertEqual(result['reason'], 'unmapped-compiler-token')

    def test_conditional_duplicate_undefined_and_later_definitions_are_not_resolved(self):
        for texts, line in [
            (['`ifdef X\n`define W 1\n`endif\n`W\n'], 4),
            (['`define W 1\n`define W 2\n`W\n'], 3),
            (['`define W 1\n`undef W\n`W\n'], 3),
            (['`W\n`define W 1\n'], 1),
        ]:
            with tempfile.TemporaryDirectory() as folder:
                model = self.model(Path(folder), texts)
                found, result = sv_macros.definition(model, 'ART-0', line, 2)
                self.assertTrue(found)
                self.assertEqual(result['kind'], 'macro-unresolved')
                self.assertEqual(result['expansionSpan'], dict(startLine=line, startColumn=1, endLine=line, endColumn=3))
                self.assertNotIn('artifactId', result)

    def test_registered_nested_includes_and_order(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), [
                '`include "1.sv"\n`W\n',
                '`include "2.sv"\n',
                '`define W 8\n',
            ])
            model.profiles['default']['orderedSources'] = ['0.sv']
            found, result = sv_macros.definition(model, 'ART-0', 2, 2)
            self.assertTrue(found)
            self.assertEqual(result['artifactId'], 'ART-2')
            self.assertEqual(sv_macros.definition(model, 'ART-1', 1, 2), (True, None))

    def test_unsafe_or_ambiguous_includes_are_not_resolved(self):
        for directive in ['`include "../1.sv"', '`include "missing.sv"',
                          '`include "0.sv"', '`include `FILE',
                          '`ifdef X\n`include "1.sv"\n`endif']:
            with self.subTest(directive=directive), tempfile.TemporaryDirectory() as folder:
                model = self.model(Path(folder), [directive + '\n`W\n', '`define W 8\n'])
                model.profiles['default']['orderedSources'] = ['0.sv']
                self.assertEqual(sv_macros.definition(model, 'ART-0', directive.count('\n') + 2, 2)[1]['kind'],
                                 'macro-unresolved')

    def test_include_directory_ambiguity(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), ['`include "1.sv"\n`W\n', '`define W 8\n', '`define W 9\n'])
            model.records['ART-2']['path'] = 'inc/1.sv'
            model.profiles['default'].update(orderedSources=['0.sv'], includeDirs=['inc'])
            self.assertEqual(sv_macros.definition(model, 'ART-0', 2, 2)[1]['kind'], 'macro-unresolved')
            model.profiles['default']['includeDirs'] = []
            self.assertEqual(sv_macros.definition(model, 'ART-0', 2, 2)[1]['artifactId'], 'ART-1')

    def test_profile_summaries_are_reused_beyond_scan_cache_size(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), ['`W\n`W\n', '`define W 8\n'] + ['// source\n'] * 10)
            model.profiles['default']['orderedSources'] = ['1.sv', '0.sv'] + [f'{i}.sv' for i in range(2, 12)]
            first = sv_macros.definition(model, 'ART-0', 2, 2)
            self.assertEqual(first[1]['artifactId'], 'ART-1')
            with patch.object(sv_macros, 'scan', wraps=sv_macros.scan) as scan:
                self.assertEqual(sv_macros.definition(model, 'ART-0', 2, 2), first)
                self.assertEqual(scan.call_count, 1)
            opened = []
            original_open = Path.open
            def tracked_open(path, *args, **kwargs):
                opened.append(path.name)
                return original_open(path, *args, **kwargs)
            with patch.object(Path, 'open', tracked_open):
                self.assertEqual(sv_macros.definition(model, 'ART-0', 2, 2), first)
            self.assertTrue(set(opened) <= {'0.sv', '1.sv'})

    def test_cached_summary_rejects_changed_source(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), ['`define W 8\n', '`W\n'])
            self.assertIsNotNone(sv_macros.definition(model, 'ART-1', 1, 2)[1])
            (Path(folder) / '0.sv').write_text('`define W 16\n', encoding='utf8')
            with self.assertRaises(source_index.Changed):
                sv_macros.definition(model, 'ART-1', 1, 2)

    def test_responses_match_openapi_definition_schema(self):
        schema = API['paths']['/api/v1/sv-definition']['get']['responses']['200']['content']['application/json']['schema']
        validator = Draft202012Validator(dict(schema, components=API['components']))
        with tempfile.TemporaryDirectory() as folder:
            unresolved = self.model(Path(folder), ['`define W 1\n`define W 2\n`W\n'])
            _, result = sv_macros.definition(unresolved, 'ART-0', 3, 2)
            self.assertEqual(result['kind'], 'macro-unresolved')
            self.assertTrue(validator.is_valid(result), list(validator.iter_errors(result)))
            candidate = self.model(Path(folder), ['`define W 8\n', '`W\n'])
            _, result = sv_macros.definition(candidate, 'ART-1', 1, 2)
            self.assertEqual(result['kind'], 'macro-source-candidate')
            self.assertTrue(validator.is_valid(result), list(validator.iter_errors(result)))
            self.assertFalse(validator.is_valid(dict(result, expansionSpan=None)))

    def test_many_calls_use_bounded_position_index(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), ['`define W 8\n', '`W\n' * 100001])
            found, result = sv_macros.definition(model, 'ART-1', 100001, 2)
            self.assertTrue(found)
            self.assertEqual(result['artifactId'], 'ART-0')
            _, calls, _, _ = sv_macros.scan(model.sources['ART-1'])
            self.assertEqual(len(calls), (model.sources['ART-1'].stamp[2] + 7) // 8)


if __name__ == '__main__':
    unittest.main()
