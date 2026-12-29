import shutil
import tempfile
import unittest
from pathlib import Path

from sael.source import model_loader

ROOT = Path(__file__).resolve().parents[2]


class FifoReindexAnchorTest(unittest.TestCase):
    def test_reindex_shift_duplicate_and_semantic_change(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            path = project / 'rtl/sync_fifo.sv'
            original = path.read_text(encoding='utf8')
            anchor = 'ANC-RTL-WR-ACCEPT'

            def reindex(text):
                path.write_bytes(text.encode('utf8'))
                return model_loader.load(project, full=True)

            baseline = reindex(original)
            self.assertIn(anchor, baseline.resolved)
            line = '  assign wr_accept = rst_n && wr_en && !full;'
            self.assertEqual(original.count(line), 1)
            moved = reindex(original.replace(line, '// 挿入 🙂\n' + line))
            self.assertEqual(moved.anchor_spans[anchor]['startLine'],
                             baseline.anchor_spans[anchor]['startLine'] + 1)
            duplicated = reindex(original.replace(line, line + '\n' + line))
            self.assertNotIn(anchor, duplicated.resolved)
            self.assertIn(anchor, duplicated.ambiguous_anchors)
            changed = reindex(original.replace(line, line.replace('wr_en', 'rd_en')))
            self.assertNotIn(anchor, changed.resolved)
            self.assertTrue(any(d['ruleId'] == 'ANC-001' and d['entityId'] == anchor
                                for d in changed.diagnostics))
            deleted = reindex(original.replace(line, ''))
            self.assertNotIn(anchor, deleted.resolved)
            self.assertTrue(any(d['ruleId'] == 'ANC-001' and d['entityId'] == anchor
                                for d in deleted.diagnostics))


if __name__ == '__main__':
    unittest.main()
