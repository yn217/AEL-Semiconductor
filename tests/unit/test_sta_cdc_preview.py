import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from sael.integration.sta_cdc_preview import preview
from test_sta_cdc_text import setup


class PreviewTest(unittest.TestCase):
    def test_pinned_cdc_preview_pages_and_never_approves(self):
        raw = ('Rule: CDC01 Severity: warning Message: crossing\nSource: a\nDestination: b\n'
               'Source Domain: x\nDestination Domain: y\nCrossing: a -> b\nWaiver: none\n\n') * 101
        with TemporaryDirectory() as tmp:
            _, model, _ = setup(tmp, raw)
            source = model.sources['ART-CDC']
            params = dict(format='cdc-rule-subset', tool='CDC', toolVersion='1', conditionsDigest='a'*64)
            with source.path.open('rb') as stream:
                first = preview(model, 'ART-CDC', stream, params)
            self.assertEqual((first['total'], len(first['items']), first['nextOffset']), (101, 100, 100))
            self.assertEqual(first['metadata']['sha256'], hashlib.sha256(source.path.read_bytes()).hexdigest())
            self.assertFalse(first['approval'])
            self.assertFalse(first['executionVerified'])
            self.assertEqual(first['items'][0]['waiver']['state'], 'none')
            with source.path.open('rb') as stream:
                last = preview(model, 'ART-CDC', stream, dict(params, offset='100'))
            self.assertEqual(len(last['items']), 1)
            self.assertIsNone(last['nextOffset'])
            for change in (dict(format='unknown'), dict(conditionsDigest='bad'), dict(offset='999'),
                           dict(timeUnit='cycles'), dict(extra='x')):
                with source.path.open('rb') as stream, self.assertRaises(ValueError):
                    preview(model, 'ART-CDC', stream, dict(params, **change))
            from sael.source.source_index import Changed
            source.path.write_text('changed', encoding='utf-8')
            with source.path.open('rb') as stream, self.assertRaises(Changed):
                preview(model, 'ART-CDC', stream, params)


if __name__ == '__main__':
    unittest.main()
