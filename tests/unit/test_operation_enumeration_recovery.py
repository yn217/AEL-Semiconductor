"""Faults at the existing candidate queue boundary, with a reopened database."""
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/unit'))
from test_combination_catalog import fixture
from sael.combination.combination_skeletons import register_page, work_run
from sael.core import exploration_queue as queue


class OperationRecoveryTest(unittest.TestCase):
    def test_rollback_expired_lease_and_replayed_commit(self):
        model, entries, _, _ = fixture()
        model.config = {'projectId': 'P'}
        ops = ['OP-RD', 'OP-WR']
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'queue.sqlite'
            with closing(queue.open_queue(path)) as db:
                save = queue.save_page

                def interrupted(*args, **kwargs):
                    return save(*args, **kwargs, fail_after_items=True)

                with patch('sael.combination.combination_skeletons.queue.save_page', side_effect=interrupted):
                    with self.assertRaises(RuntimeError):
                        register_page(model, entries, 'ordered_pair', ops, db, 'R', 2, at_ordinal='0')
                self.assertEqual(queue.progress(db, 'R')['enumerated'], '0')
            with closing(queue.open_queue(path)) as db:
                page = register_page(model, entries, 'ordered_pair', ops, db, 'R', 2, at_ordinal='0')
                self.assertEqual(page['progress']['enumerated'], '2')
                old = work_run(model, entries, 'ordered_pair', ops, db, 'R', 'acquire-old', 'acquire', dict(token='old', leaseSeconds=1),
                               '2026-01-01T00:00:00Z')['response']['item']
            with closing(queue.open_queue(path)) as db:
                new = work_run(model, entries, 'ordered_pair', ops, db, 'R', 'acquire-new', 'acquire', dict(token='new', leaseSeconds=30),
                               '2026-01-01T00:00:02Z')['response']['item']
                self.assertEqual(old['targetKey'], new['targetKey'])
                self.assertEqual(new['attempt'], 2)
                commit = dict(targetKey=new['targetKey'], token='new', status='proposed', output='{"x":1}')
                with self.assertRaises(queue.QueueError):
                    work_run(model, entries, 'ordered_pair', ops, db, 'R', 'late', 'commit', dict(commit, token='old'), '2026-01-01T00:00:02Z')
                first = work_run(model, entries, 'ordered_pair', ops, db, 'R', 'commit', 'commit', commit, '2026-01-01T00:00:03Z')
            with closing(queue.open_queue(path)) as db:
                retry = work_run(model, entries, 'ordered_pair', ops, db, 'R', 'commit', 'commit', commit, '2026-01-01T00:00:04Z')
                self.assertEqual(first['response'], retry['response'])
                self.assertEqual(queue.progress(db, 'R')['enumerated'], '2')
                self.assertEqual(db.execute("SELECT COUNT(*) FROM exploration_item WHERE status='proposed'").fetchone()[0], 1)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM exploration_attempt').fetchone()[0], 2)


if __name__ == '__main__':
    unittest.main()
