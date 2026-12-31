from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from resolver import resolve, relocate_from_baseline, relocate_batch_from_baseline
from source_index import Changed, IndexCancelled, ValidationReader, open_source


class AnchorRelocationTest(unittest.TestCase):
    def test_oversized_sv_relocation_window_is_unresolved(self):
        old, new = self.root / 'old.sv', self.root / 'new.sv'
        old.write_text('assign x = y;\n', encoding='utf8')
        baseline = open_source(old)
        anchor = dict(locator=dict(type='range', textHash=sha256(b'assign x = y;').hexdigest()),
                      snapshot=dict(contentHash=baseline.hash,
                                    span=dict(startLine=1, startColumn=1, endLine=1, endColumn=14)))
        self.assertEqual(resolve(baseline, anchor)['status'], 'resolved')
        new.write_text(' ' * (2**20 + 1) + 'assign x = y;\n', encoding='utf8')
        result = resolve(open_source(new), anchor)
        self.assertEqual(result['status'], 'unsupported')
        self.assertIsNone(result['span'])

    def test_resolve_single_line_after_oversized_markdown_line(self):
        anchor = dict(locator=dict(type='range', textHash=sha256('要件😀'.encode()).hexdigest()),
                      snapshot=dict(contentHash=self.baseline.hash,
                                    span=dict(startLine=2, startColumn=1, endLine=2, endColumn=4)))
        self.assertEqual(resolve(self.baseline, anchor)['status'], 'resolved')
        self.new.write_bytes(('😀' * 300000 + '要件😀\r\n').encode())
        result = resolve(open_source(self.new), anchor)
        self.assertEqual(result['status'], 'resolved')
        self.assertEqual(result['span'], dict(startLine=1, startColumn=300001, endLine=1, endColumn=300004))
        self.new.write_bytes(('要件😀' + 'x' * 65530 + '要件😀').encode())
        self.assertEqual(resolve(open_source(self.new), anchor)['status'], 'ambiguous')

    def test_sv_macro_body_cannot_replace_code_anchor(self):
        old = self.root / 'baseline.sv'
        new = self.root / 'updated.sv'
        old.write_text('module m;\nassign x = y;\nendmodule\n', encoding='utf8')
        baseline = open_source(old)
        anchor = dict(locator=dict(type='range', textHash=sha256(b'assign x = y;').hexdigest()),
                      snapshot=dict(contentHash=baseline.hash,
                                    span=dict(startLine=2, startColumn=1, endLine=2, endColumn=14)))
        self.assertEqual(resolve(baseline, anchor)['status'], 'resolved')
        new.write_text('`define COPY \\\nassign x = y;\nmodule m;\nendmodule\n', encoding='utf8')
        self.assertNotEqual(resolve(open_source(new), anchor)['status'], 'resolved')
        new.write_text('`define COPY assign x = y;\nmodule m;\nassign x = y;\nendmodule\n', encoding='utf8')
        self.assertEqual(resolve(open_source(new), anchor)['span']['startLine'], 3)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old = self.root / 'old.md'
        self.old.write_bytes('前\r\n要件😀\r\n次行\r\n後'.encode())
        self.baseline = open_source(self.old)
        self.anchor = dict(locator=dict(type='range', textHash=sha256('要件😀\n次行'.encode()).hexdigest()),
            snapshot=dict(contentHash=self.baseline.hash,
                span=dict(startLine=2, startColumn=1, endLine=3, endColumn=3)))
        self.new = self.root / 'new.md'

    def test_moved_multiline_unicode_and_crlf(self):
        self.new.write_bytes(('x'*262143 + '\r\n先頭要件😀\r\n次行末').encode())
        result = relocate_from_baseline(open_source(self.new), self.anchor, self.baseline)
        self.assertEqual(result['status'], 'candidate')
        self.assertEqual(result['candidates'], [dict(startLine=2, startColumn=3, endLine=3, endColumn=3)])
        self.assertTrue(result['candidateOnly'])

    def test_generated_line_exceeding_preview_limit_is_searchable(self):
        prefix = '😀' * 300000
        self.new.write_bytes((prefix + '要件😀\r\n次行末').encode('utf8'))
        result = relocate_from_baseline(open_source(self.new), self.anchor, self.baseline)
        self.assertEqual(result['candidates'], [dict(startLine=1, startColumn=len(prefix)+1,
                                                     endLine=2, endColumn=3)])

    def test_duplicates_missing_and_wrong_baseline(self):
        self.new.write_text('要件😀\n次行\n要件😀\n次行', encoding='utf8')
        result = relocate_from_baseline(open_source(self.new), self.anchor, self.baseline)
        self.assertEqual(result['status'], 'ambiguous')
        self.assertEqual(len(result['candidates']), 2)
        self.new.write_text('変更', encoding='utf8')
        self.assertEqual(relocate_from_baseline(open_source(self.new), self.anchor, self.baseline)['status'], 'missing')
        with self.assertRaises(ValueError):
            relocate_from_baseline(open_source(self.new), self.anchor, open_source(self.new))

    def test_cancellation_and_candidate_limit(self):
        self.new.write_text(('要件😀\n次行\n')*20, encoding='utf8')
        source = open_source(self.new)
        canceled = Event()
        canceled.set()
        with self.assertRaises(IndexCancelled):
            relocate_from_baseline(source, self.anchor, self.baseline, canceled)
        result = relocate_from_baseline(source, self.anchor, self.baseline)
        self.assertTrue(result['truncated'])
        self.assertEqual(len(result['candidates']), 16)

    def test_cli_baseline_does_not_override_waiver_baseline(self):
        from sael import parse
        args = parse(['relocate-anchor', 'ANC-ONE', '--baseline', str(self.old)])
        self.assertFalse(hasattr(args, 'baseline'))
        self.assertEqual(args.baseline_source, self.old)

    def test_batch_matches_single_search_with_overlaps_and_unicode(self):
        short = dict(locator=dict(type='range', textHash=sha256('要件😀'.encode()).hexdigest()),
                     snapshot=dict(contentHash=self.baseline.hash,
                                   span=dict(startLine=2, startColumn=1, endLine=2, endColumn=4)))
        self.new.write_bytes(('x' * 65534 + '要件😀\r\n次行末\r\n要件😀').encode())
        source = open_source(self.new)
        batch = relocate_batch_from_baseline(source, [('long', self.anchor), ('short', short),
                                                       ('same', short)], self.baseline)
        for key, anchor in [('long', self.anchor), ('short', short), ('same', short)]:
            single = relocate_from_baseline(source, anchor, self.baseline)
            for field in ('status', 'candidates', 'truncated', 'candidateOnly'):
                self.assertEqual(batch[key][field], single[field])

    def test_batch_rejects_invalid_baseline_and_cancels(self):
        self.new.write_text('要件😀\n次行', encoding='utf8')
        source = open_source(self.new)
        with self.assertRaises(ValueError):
            relocate_batch_from_baseline(source, [('one', self.anchor), ('one', self.anchor)], self.baseline)
        with self.assertRaises(ValueError):
            relocate_batch_from_baseline(source, [('one', self.anchor)], source)
        canceled = Event()
        canceled.set()
        with self.assertRaises(IndexCancelled):
            relocate_batch_from_baseline(source, [('one', self.anchor)], self.baseline, canceled)

    def test_batch_nested_suffixes_saturate_without_losing_later_matches(self):
        needles = ['a' * n for n in range(1, 41)] + ['終端😀', '未存在']
        self.old.write_text('\n'.join(needles), encoding='utf8')
        baseline = open_source(self.old)
        self.new.write_text('a' * 2000 + '\n終端😀', encoding='utf8')
        source = open_source(self.new)
        anchors = [(str(i), dict(locator=dict(type='range', textHash=sha256(s.encode()).hexdigest()),
                    snapshot=dict(contentHash=baseline.hash, span=dict(startLine=i+1, startColumn=1,
                                  endLine=i+1, endColumn=len(s)+1)))) for i, s in enumerate(needles)]
        batch = relocate_batch_from_baseline(source, anchors, baseline)
        for key, anchor in anchors:
            single = relocate_from_baseline(source, anchor, baseline)
            for field in ('status', 'candidates', 'truncated', 'candidateOnly'):
                self.assertEqual(batch[key][field], single[field], (key, field))

    def test_batch_rejects_baseline_changed_during_reader_lease(self):
        self.new.write_text('要件😀\n次行', encoding='utf8')
        source = open_source(self.new)
        original = ValidationReader.range_text

        def change_after_read(reader, *args, **kwargs):
            value = original(reader, *args, **kwargs)
            self.old.write_bytes(b'changed baseline with different length')
            return value

        with patch.object(ValidationReader, 'range_text', change_after_read):
            with self.assertRaises(Changed):
                relocate_batch_from_baseline(source, [('one', self.anchor)], self.baseline)


if __name__ == '__main__':
    unittest.main()
