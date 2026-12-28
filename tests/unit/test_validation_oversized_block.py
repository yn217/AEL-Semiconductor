import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import Source, ValidationReader, LIMIT, version


class ValidationOversizedBlockTests(unittest.TestCase):
    def test_oversized_block_anchors_use_existing_stream(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'wide.sv'
            path.write_bytes(('信' * (LIMIT // 3 + 20) + '\r\n次😀abc\r\n終').encode('utf8'))
            source = Source(path, version(path.stat()))
            spans = [(1, 3, 1, 9), (2, 2, 2, 4), (2, 2, 3, 2)]
            expected = [source.range_text(*span) for span in spans]
            with ValidationReader(source) as reader:
                with patch.object(Path, 'open', side_effect=AssertionError('unexpected file reopen')):
                    self.assertEqual([reader.range_text(*span) for span in spans], expected)
                    self.assertEqual(reader.byte_offset(2, 2), source.stamp[2] - len('😀abc\r\n終'.encode()))
                with self.assertRaises(ValueError):
                    reader.range_text(1, 1, 1, 10, max_bytes=2)
