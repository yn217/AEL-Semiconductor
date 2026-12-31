from contextlib import closing
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sael.combination import decision_enumeration as enumeration
from sael.core import exploration_queue as queue


def model():
    table = dict(id='DT-1', kind='DecisionTable', profileId='default', lifecycle='draft',
                 axes=[dict(id='A', partitions=[dict(id=f'P-{i:03}') for i in range(120)])],
                 outputs=[dict(id='OUT')], rules=[])
    return SimpleNamespace(by_kind={'DecisionTable': [table]}, profile='default', snapshot_id='S1',
                           config={'projectId': 'P1'}, diagnostics=[], reviews={}, resolved=set())


class DecisionEnumerationTest(unittest.TestCase):
    def test_compare_current_keeps_old_results_read_only_and_marks_stale(self):
        m = model()
        with closing(queue.open_queue()) as conn:
            enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 3)
            same = enumeration.compare_run(m, conn, 'RUN-1', 'DT-1', size=2)
            self.assertFalse(same['inputsChanged'])
            self.assertTrue(all(item['sameIdentity'] for item in same['items']))
            m.snapshot_id = 'S2'
            changed = enumeration.compare_run(m, conn, 'RUN-1', 'DT-1', size=2)
            self.assertTrue(changed['inputsChanged'])
            self.assertTrue(all(item['status'] == 'stale' for item in changed['items']))
            self.assertEqual(changed['next'], '2')
            self.assertEqual(conn.execute('SELECT state FROM exploration_run').fetchone()[0], 'running')
            self.assertEqual(conn.execute('SELECT status FROM exploration_item LIMIT 1').fetchone()[0], 'queued')
            m.by_kind['DecisionTable'] = []
            unavailable = enumeration.compare_run(m, conn, 'RUN-1', 'DT-1', size=1)
            self.assertFalse(unavailable['currentAvailable'])
            self.assertIsNone(unavailable['items'][0]['sameIdentity'])

    def test_reopen_resume_and_read_only_inspection(self):
        m = model()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'queue.sqlite'
            with closing(queue.open_queue(path)) as conn:
                first = enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 50)
                self.assertEqual(first['progress']['remaining'], '70')
            with closing(queue.open_queue(path)) as conn:
                inspected = enumeration.inspect_run(m, conn, 'RUN-1', 'DT-1', '45', 10)
                self.assertEqual(len(inspected['items']), 5)
                self.assertEqual(inspected['progress']['enumerated'], '50')
                second = enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 100)
                self.assertEqual(second['progress']['remaining'], '0')
                self.assertTrue(second['progress']['exhausted'])
                self.assertEqual(second['progress']['items'], {'queued': 120})
                all_rows = enumeration.inspect_run(m, conn, 'RUN-1', 'DT-1', '0', 100)['items']
                self.assertEqual(len({r['caseId'] for r in all_rows}), 100)
                self.assertFalse(second['evaluated'])
                self.assertFalse(second['approved'])

    def test_failed_page_rolls_back_and_changed_snapshot_is_stale(self):
        m = model()
        with closing(queue.open_queue()) as conn:
            save = queue.save_page
            def fail(*args, **kwargs):
                return save(*args, **kwargs, fail_after_items=True)
            with patch.object(queue, 'save_page', side_effect=fail):
                with self.assertRaises(RuntimeError):
                    enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 50)
            self.assertEqual(queue.progress(conn, 'RUN-1')['enumerated'], '0')
            self.assertEqual(queue.progress(conn, 'RUN-1')['items'], {})
            enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 50)
            m.snapshot_id = 'S2'
            with self.assertRaises(queue.QueueError):
                enumeration.inspect_run(m, conn, 'RUN-1', 'DT-1')
            self.assertEqual(conn.execute('SELECT state FROM exploration_run').fetchone()[0], 'running')
            with self.assertRaises(queue.QueueError):
                enumeration.register_page(m, conn, 'RUN-1', 'DT-1')
            self.assertEqual(conn.execute('SELECT state FROM exploration_run').fetchone()[0], 'stale')

    def test_cursor_replay_pause_and_fixed_budget(self):
        m = model()
        with closing(queue.open_queue()) as conn:
            first = enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 3, at_ordinal='0', budget='5')
            replay = enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 3, at_ordinal='0')
            self.assertEqual(first['page'], replay['page'])
            self.assertTrue(replay['replayed'])
            self.assertEqual(replay['progress']['enumerated'], '3')
            enumeration.control_run(m, conn, 'RUN-1', 'DT-1', 'pause')
            with self.assertRaises(queue.QueueError):
                enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 3, at_ordinal='3')
            enumeration.control_run(m, conn, 'RUN-1', 'DT-1', 'resume')
            with self.assertRaises(queue.QueueError):
                enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 3, budget='6')
            self.assertEqual(enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 3,
                                                       at_ordinal='3')['progress']['enumerated'], '6')

    def test_blocking_table_and_invalid_bounds_are_rejected(self):
        m = model()
        with closing(queue.open_queue()) as conn:
            with self.assertRaises(ValueError):
                enumeration.register_page(m, conn, 'RUN-1', 'DT-1', 101)
            m.diagnostics = [dict(entityId='DT-1', blocking=True)]
            with self.assertRaises(ValueError):
                enumeration.register_page(m, conn, 'RUN-1', 'DT-1')
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_run').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
