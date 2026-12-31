import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from sael.verification import formal_run_history as history


class FormalRunHistoryTests(unittest.TestCase):
    def test_canceled_runs_remain_separate_from_results_and_scoped(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root, '.sael', 'coverage')
            folder.mkdir(parents=True)
            run = history.start(root, 'scope-a', 'model', 'reviewer', 'inspect', 'preview')
            history.finish(root, 'scope-a', 'model', run, 'CANCELED')
            with closing(sqlite3.connect(folder / 'formal.sqlite3')) as db:
                self.assertEqual(history.page(db, 'scope-b', 'model')['items'], [])
                event = history.page(db, 'scope-a', 'model')['items'][0]
                self.assertEqual((event['runId'], event['status']), (run, 'CANCELED'))
                self.assertEqual(event['previewDigest'], 'preview')
            with self.assertRaises(ValueError):
                history.finish(root, 'scope-a', 'model', run, 'COMPLETED')


if __name__ == '__main__':
    unittest.main()
