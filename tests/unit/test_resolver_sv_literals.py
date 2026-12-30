import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from resolver import resolve, source_map
from source_index import open_source


class ResolverSvLiteralTests(unittest.TestCase):
    def test_identifier_fragment_does_not_relocate_to_different_symbol(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / 'old.sv'
            original.write_text('rd_accept\n', encoding='utf8')
            baseline = open_source(original)
            anchor = dict(locator=dict(type='range', textHash=sha256(b'rd_accept').hexdigest()),
                          snapshot=dict(contentHash=baseline.hash, span=dict(
                              startLine=1, startColumn=1, endLine=1, endColumn=10)))
            self.assertEqual(resolve(baseline, anchor)['status'], 'resolved')
            edited = Path(folder) / 'new.sv'
            edited.write_text('assign other_rd_accept = rd_accept_next;\n', encoding='utf8')
            self.assertIsNone(resolve(open_source(edited), anchor)['span'])
            edited.write_text('assign other_rd_accept = rd_accept;\n', encoding='utf8')
            result = resolve(open_source(edited), anchor)
            self.assertEqual(result['status'], 'resolved')
            self.assertEqual(result['span']['startColumn'], 26)

    def test_escaped_identifier_is_not_a_keyword_or_relocation_target(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / 'old.sv'
            original.write_text('always_ff @(posedge clk) x <= y;\n', encoding='utf8')
            baseline = open_source(original)
            anchor = dict(locator=dict(type='range', textHash=sha256(b'always_ff').hexdigest()),
                          snapshot=dict(contentHash=baseline.hash, span=dict(
                              startLine=1, startColumn=1, endLine=1, endColumn=10)))
            self.assertEqual(resolve(baseline, anchor)['status'], 'resolved')
            edited = Path(folder) / 'new.sv'
            edited.write_text('wire \\always_ff ; assign x = y;\n', encoding='utf8')
            source = open_source(edited)
            self.assertEqual([kind for kind, _ in source_map(source)], ['signal', 'assign'])
            self.assertIsNone(resolve(source, anchor)['span'])

    def test_escaped_identifier_does_not_start_a_comment_or_string(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'rtl.sv'
            path.write_text('wire \\foo//bar ; assign x = y;\n', encoding='utf8')
            self.assertEqual([kind for kind, _ in source_map(open_source(path))], ['signal', 'assign'])

    def test_relocates_code_with_string_without_matching_comment(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / 'old.sv'
            statement = 'assign label = "hello";'
            original.write_text(statement + '\n', encoding='utf8')
            baseline = open_source(original)
            anchor = dict(locator=dict(type='range', textHash=sha256(statement.encode()).hexdigest()),
                          snapshot=dict(contentHash=baseline.hash, span=dict(
                              startLine=1, startColumn=1, endLine=1, endColumn=len(statement) + 1)))
            self.assertEqual(resolve(baseline, anchor)['status'], 'resolved')
            edited = Path(folder) / 'new.sv'
            edited.write_text('/* ' + statement + ' */\n  ' + statement + '\n', encoding='utf8')
            result = resolve(open_source(edited), anchor)
            self.assertEqual(result['status'], 'resolved')
            self.assertEqual(result['span'], dict(startLine=2, startColumn=3,
                                                 endLine=2, endColumn=len(statement) + 3))
            edited.write_text('/* ' + statement + ' */\n', encoding='utf8')
            self.assertIsNone(resolve(open_source(edited), anchor)['span'])
