import sys
import tempfile
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index


class BrowseSourceHotPathTests(unittest.TestCase):
    def test_adjacent_blocks_share_handle_and_cached_read_checks_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(b'wire x;\n' * 600)
            source = source_index.Source(path, source_index.version(path.stat()))
            seen = OrderedDict(((path, source.stamp, source.hash, block), None) for block in (0, 1))
            original_open = Path.open
            with patch.object(source_index, '_line_blocks', OrderedDict()), \
                 patch.object(source_index, '_line_block_seen', seen), \
                 patch.object(source_index, '_line_block_bytes', 0), \
                 patch.object(Path, 'open', autospec=True, side_effect=original_open) as opened:
                self.assertEqual(source.read(250, 20), ['wire x;'] * 20)
                self.assertEqual(opened.call_count, 1)
                opened.reset_mock()
                self.assertEqual(source.read(250, 20), ['wire x;'] * 20)
                opened.assert_not_called()
                path.write_bytes(b'changed\n')
                with self.assertRaises(source_index.Changed):
                    source.read(250, 20)


if __name__ == '__main__':
    unittest.main()
