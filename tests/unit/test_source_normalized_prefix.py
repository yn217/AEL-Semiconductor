import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index as index


class NormalizedPrefixTests(unittest.TestCase):
    def test_large_unicode_crlf_search_cursor_keeps_raw_source_position(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'large.sv'
            path.write_bytes(('日本語\r\n' * 400000 + 'needle').encode('utf8'))
            source = index.open_source(path)
            page = source.search_page('needle')
            self.assertEqual(page['items'], [])
            self.assertEqual(page['next'], dict(line=262145, column=1))
            self.assertEqual(source.byte_offset(**page['next']), len('日本語\r\n'.encode()) * 262144)

    def test_prefix_matches_normalized_character_budget(self):
        rng = random.Random(668)
        for text in ('日本語\r\n' * 18000, '😀\n' * 10000, 'x' * 65535 + '\r\n終',
                     ''.join(rng.choice(('日', '😀', '\r\n', '\n', 'x')) for _ in range(90000))):
            for limit in (1, 2, 5, 65535, 65536, 65537, 90000, len(text)):
                end = index.normalized_prefix_end(text, limit)
                self.assertNotEqual(text[max(0, end-1):end+1], '\r\n')
                self.assertLessEqual(len(text[:end].replace('\r\n', '\n')), limit)
                if end < len(text):
                    next_end = end + (2 if text.startswith('\r\n', end) else 1)
                    self.assertGreater(len(text[:next_end].replace('\r\n', '\n')), limit)


if __name__ == '__main__':
    unittest.main()
