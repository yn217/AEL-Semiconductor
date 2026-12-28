from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_coverage_store import SourceCoverageStore, workbench_page
import source_coverage_ledger as ledger
from unit.test_source_coverage_store import base_scope


class CoveragePageCacheTests(unittest.TestCase):
    def test_reuses_versioned_page_and_invalidates_after_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / '.sael/coverage/source.sqlite3'
            path.parent.mkdir(parents=True)
            store = SourceCoverageStore(path)
            try:
                s = base_scope()
                store.save_scope(s, 'test', 'initial')
                with patch.object(ledger, 'current_view', wraps=ledger.current_view) as view:
                    first = workbench_page(root, s['snapshotId'], s['profileId'], 'COV', limit=1)
                    first['items'].clear()
                    second = workbench_page(root, s['snapshotId'], s['profileId'], 'COV', limit=1)
                    self.assertEqual(view.call_count, 1)
                    self.assertTrue(second['items'])
                    store.update_entry('COV', 'E2', dict(reviewState='IN_REVIEW'), 'test', 'edit')
                    third = workbench_page(root, s['snapshotId'], s['profileId'], 'COV', limit=1)
                    self.assertEqual(view.call_count, 2)
                    self.assertGreater(third['version'], second['version'])
            finally:
                store.close()
