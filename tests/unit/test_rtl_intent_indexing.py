import hashlib
import json
import unittest

from sael.analysis.rtl_intent_workbench import _digest, extract_sources, validate_evidence


class RtlIntentIndexingTest(unittest.TestCase):
    def test_streaming_digest_preserves_cursor_and_unicode_contract(self):
        value = ['snapshot', {'日本語.sv': 'module x; // 日本語\n', 'a.sv': '"\\'}, None]
        canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        self.assertEqual(_digest(value), hashlib.sha256(canonical.encode()).hexdigest())

    def test_multiple_modules_share_file_without_mixing_spans(self):
        sources = {'both.sv': 'module a(input x, output y); assign y = x; endmodule\n'
                              'module b(input x, output z); assign z = !x; endmodule\n'}
        first = extract_sources(sources, 'snap', 'profile', budget=1)
        final = extract_sources(sources, 'snap', 'profile', resume=first['cursor'])
        self.assertEqual(final['status'], 'complete')
        self.assertEqual({c['module'] for c in final['candidates']}, {'a', 'b'})
        for candidate in final['candidates']:
            self.assertTrue(validate_evidence(candidate, sources, 'snap', profile_id='profile')['accepted'])
