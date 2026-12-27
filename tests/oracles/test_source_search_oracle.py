import random
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index


class SourceSearchOracleTest(unittest.TestCase):
    def test_large_unicode_sources_match_independent_literal_scan(self):
        rng = random.Random(123)
        lines = [''.join(rng.choice('abc😀日本xyz') for _ in range(120)) for _ in range(400)]
        lines[2] = 'aaaaa'  # Overlapping matches must remain reachable.
        lines[200] = 'z' * 70000 + '日本😀abc' + 'z' * 100
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'large.sv'
            for separator, final_newline in (('\n', False), ('\r\n', True)):
                path.write_bytes((separator.join(lines) + (separator if final_newline else '')).encode())
                source = source_index.Source(path, source_index.version(path.stat()))
                for term in ('aaa', '日本😀', '😀a', 'missing'):
                    with self.subTest(separator=repr(separator), term=term):
                        expected = [(line + 1, column + 1)
                                    for line, text in enumerate(lines)
                                    for column in range(len(text)) if text.startswith(term, column)]
                        actual, cursor = [], dict(line=1, column=1)
                        while cursor:
                            page = source.search_page(term, **cursor)
                            actual.extend((item['line'], item['column']) for item in page['items'])
                            cursor = page['next']
                        self.assertEqual(actual, expected)
