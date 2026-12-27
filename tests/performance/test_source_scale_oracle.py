from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import Source, version
from source_file_scale import line_hash_oracle


class SourceScaleOracleTests(unittest.TestCase):
    def test_hashes_match_independent_lines_and_terminal_empty_line(self):
        cases = [(b'', ['']), ('要求\r\nabc\n'.encode(), ['要求', 'abc', '']),
                 (b'one\ntwo', ['one', 'two'])]
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            for raw, lines in cases:
                with self.subTest(raw=raw):
                    path.write_bytes(raw)
                    source = Source(path, version(path.stat()))
                    hashes = line_hash_oracle(source, [1, len(lines)], size=2)
                    self.assertEqual(hashes, {i: sha256(line.encode()).digest()
                                              for i, line in enumerate(lines, 1)})

    def test_measure_checks_restored_windows(self):
        from source_file_scale import measure
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(b'wire x;\n' * 400)
            result = measure(path, samples=3)
            self.assertEqual(result['windows']['assessment']['counts']['success'], 3)


if __name__ == '__main__':
    unittest.main()
