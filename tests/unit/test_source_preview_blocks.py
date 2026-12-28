import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import Source, version


class PreviewBlockTest(unittest.TestCase):
    def test_deep_preview_jumps_share_a_bounded_line_index(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.sv'
            path.write_text(''.join(f'line {i}\n' for i in range(256)), encoding='utf8')
            source = Source(path, version(path.stat()))
            build = Source._build_line_block
            with patch.object(Source, '_build_line_block', autospec=True, side_effect=build) as indexed:
                self.assertEqual(source.preview(100, 1)['rows'], ['line 99'])
                self.assertEqual(source.preview(101, 1)['rows'], ['line 100'])
                self.assertEqual(indexed.call_count, 1)


if __name__ == '__main__':
    unittest.main()
