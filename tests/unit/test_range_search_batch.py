from hashlib import sha256
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch

from sael.core import resolver
from sael.core.range_search_batch import search_single_line, search_multiline_text
from sael.source.source_index import open_source, IndexCancelled


def anchor(id, text, line=1, start=1, end=None):
    return dict(id=id, locator=dict(type='range', textHash=sha256(text.encode()).hexdigest()),
                snapshot=dict(contentHash='0' * 64, span=dict(startLine=line, startColumn=start,
                    endLine=line, endColumn=end if end is not None else start + len(text))))


class RangeSearchBatchTest(unittest.TestCase):
    def test_multiline_sv_macro_continuation_is_not_a_code_anchor(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'source.sv'
            path.write_text('`define COPY \\\nassign x =\ny;\n', encoding='utf8')
            source = open_source(path)
            text = 'assign x =\ny;'
            item = anchor('A', text)
            item['snapshot']['span'] = dict(startLine=1, startColumn=1, endLine=2, endColumn=3)
            with patch.object(resolver, '_known', {item['locator']['textHash']: text}):
                result = search_multiline_text(source, [item])['A']
                self.assertNotEqual(result['status'], 'resolved')
                self.assertEqual(result, resolver.resolve(source, item))

    def test_known_sv_text_in_macro_body_is_not_a_code_anchor(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'source.sv'
            path.write_text('`define COPY \\\nassign x = y;\n`define ONE assign x = y;\n', encoding='utf8')
            source = open_source(path)
            item = anchor('A', 'assign x = y;')
            with patch.object(resolver, '_known', {item['locator']['textHash']: 'assign x = y;'}):
                result = search_single_line(source, [item])['A']
                self.assertNotEqual(result['status'], 'resolved')
                self.assertEqual(result, resolver.resolve(source, item))

    def test_project_reindexes_moved_spec_without_per_anchor_search(self):
        from sael.source.model_loader import load
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / 'fifo'
            shutil.copytree('examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            path = project / 'specs' / 'fifo.md'
            path.write_bytes(b'\n' + path.read_bytes())
            with patch.object(resolver, '_windows', side_effect=AssertionError('per-anchor scan')):
                model = load(project)
            self.assertIn('ANC-SPEC-003-A', model.resolved)
            self.assertEqual(model.anchor_spans['ANC-SPEC-003-A']['startLine'], 40)
            self.assertIn('ART-SPEC', model.stale)

    def test_many_missing_ranges_share_one_source_scan(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'spec.md'
            path.write_text(''.join('row %04d\n' % i for i in range(200)), encoding='utf8')
            source = open_source(path)
            anchors = [anchor('A%d' % i, 'abs %04d' % i) for i in range(80)]
            with patch.object(resolver, '_known', {}), patch.object(source, 'check', wraps=source.check) as check:
                expected = {a['id']: resolver.resolve(source, a) for a in anchors}
                legacy_checks = check.call_count
                check.reset_mock()
                self.assertEqual(search_single_line(source, anchors), expected)
                self.assertEqual(check.call_count, 2)
                self.assertGreaterEqual(legacy_checks, 160)

    def test_matches_legacy_for_known_and_unknown_ranges(self):
        with tempfile.TemporaryDirectory() as temp:
            for suffix in ('.md', '.sv'):
                path = Path(temp) / ('source' + suffix)
                path.write_text('/* assign a = b; */\nassign a = b;\nassign a = c;\n'
                                'abc abcd\nabcd\nrepeat\nrepeat\n日本語\n', encoding='utf8')
                source = open_source(path)
                anchors = [anchor('A', 'assign a = b;', 1), anchor('B', 'assign a = x;', 3),
                           anchor('C', 'abc', 4), anchor('D', 'abcd', 4),
                           anchor('E', 'repeat', 6), anchor('F', '日本語', 8),
                           anchor('G', 'abcd', 4, 5, 9)]
                for known in (False, True):
                    remembered = {a['locator']['textHash']: text for a, text in zip(
                        anchors, ('assign a = b;', 'assign a = x;', 'abc', 'abcd', 'repeat', '日本語', 'abcd'))} if known else {}
                    with patch.object(resolver, '_known', remembered):
                        expected = {a['id']: resolver.resolve(source, a) for a in anchors}
                        actual = search_single_line(source, anchors)
                        self.assertEqual(actual, expected, (suffix, known))

    def test_limits_cancel_and_multiline_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'spec.md'
            path.write_text('abc\n', encoding='utf8')
            source = open_source(path)
            a = anchor('A', 'abc')
            event = threading.Event()
            event.set()
            with self.assertRaises(IndexCancelled):
                search_single_line(source, [a], event)
            self.assertEqual(search_single_line(source, [a] * 4097), {})
            multi = dict(a, snapshot=dict(a['snapshot'], span=dict(startLine=1, startColumn=1,
                                                                    endLine=2, endColumn=2)))
            self.assertEqual(search_single_line(source, [multi]), {})


if __name__ == '__main__':
    unittest.main()
