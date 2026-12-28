import tempfile
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

from sael.source import source_index


class SingleLinePromotionTests(unittest.TestCase):
    def test_promotes_only_when_same_block_has_locality(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.sv'
            path.write_text('wire x;\n' * 600, encoding='utf8')
            source = source_index.Source(path, source_index.version(path.stat()))
            with patch.object(source_index, '_line_blocks', OrderedDict()), \
                 patch.object(source_index, '_line_block_seen', OrderedDict()), \
                 patch.object(source_index, '_line_block_bytes', 0):
                for _ in range(3):
                    self.assertEqual(source.read(50, 1), ['wire x;'])
                self.assertFalse(source_index._line_blocks)
                self.assertEqual(source.read(51, 1), ['wire x;'])
                self.assertTrue(source_index._line_blocks)
                path.write_text('changed\n', encoding='utf8')
                with self.assertRaises(source_index.Changed):
                    source.read(50, 1)
