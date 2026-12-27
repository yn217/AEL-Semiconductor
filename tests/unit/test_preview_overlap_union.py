import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index


class PreviewOverlapUnionTest(unittest.TestCase):
    def test_reads_only_gaps_between_cached_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sv"
            lines = [f"line {i}" for i in range(1, 13)]
            lines[5] = "x" * 5000
            path.write_text("\n".join(lines) + "\n", encoding="utf8")
            source = source_index.open_source(path)
            source.preview(2, 3)
            source.preview(7, 3)
            with patch.object(source, "_preview", wraps=source._preview) as read:
                result = source.preview(2, 8)
                read.assert_called_once_with(5, 2)
            self.assertEqual(result["rows"][0], "line 2")
            self.assertEqual(result["rows"][-1], "line 9")
            self.assertEqual(result["truncated"], [6])
            self.assertEqual(len(result["rows"][4]), 4096)
            path.write_text("changed\n", encoding="utf8")
            with self.assertRaises(source_index.Changed):
                source.preview(2, 8)
