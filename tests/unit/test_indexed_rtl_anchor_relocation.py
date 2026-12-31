"""PRD-007: reload actual project indexes after RTL edits, including a cold cache."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sael.source import model_loader
from sael.core import resolver

ROOT = Path(__file__).resolve().parents[2]


class IndexedRtlAnchorRelocation(unittest.TestCase):
    def test_insert_duplicate_delete_and_change(self):
        with TemporaryDirectory() as folder:
            project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(folder) / 'fifo',
                                      ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            rtl = project / 'rtl/sync_fifo.sv'
            original = rtl.read_bytes()
            line = next(line for line in original.splitlines(keepends=True) if b'assign wr_accept =' in line)
            baseline = model_loader.load(project)
            aid = 'ANC-RTL-WR-ACCEPT'
            start = baseline.anchor_spans[aid]['startLine']
            variants = [
                (original.replace(line, b'// inserted\r\n' + line), start + 1, False),
                (original.replace(line, line + line), None, True),
                (original.replace(line, b''), None, False),
                (original.replace(line, line.replace(b'!full', b'full')), None, False),
            ]
            for data, expected_line, ambiguous in variants:
                with self.subTest(expected_line=expected_line, ambiguous=ambiguous):
                    rtl.write_bytes(data)
                    with patch.dict(resolver._known, {}, clear=True):
                        current = model_loader.load(project)
                    if expected_line is not None:
                        self.assertEqual(current.anchor_spans[aid]['startLine'], expected_line)
                    else:
                        self.assertNotIn(aid, current.resolved)
                        self.assertEqual(aid in current.ambiguous_anchors, ambiguous)
                    self.assertIn('ART-RTL', current.stale)
