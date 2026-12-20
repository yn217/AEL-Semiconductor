from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from exploration_queue import QueueError, acquire, commit_item, create_run, open_queue, progress, save_page

T0, T1, T2, T3 = ('2026-01-01T00:00:0%dZ' % n for n in range(4))
RUN = dict(runId='R', projectId='P', snapshotId='S', profileId='default', planId='PL', planRevision=1,
           inputDigest='d', total='120')


def page(start, count):
    return [(str(i), f'T{i}') for i in range(start, start + count)]


def fresh(conn=None):
    conn = conn or open_queue()
    create_run(conn, RUN, T0)
    return conn


def rows(conn):
    return [tuple(r) for r in conn.execute('SELECT target_key, ordinal, status FROM exploration_item ORDER BY CAST(ordinal AS INTEGER)')]


class ExplorationQueueTests(unittest.TestCase):
    def test_exp_d02_stops_at_50_of_120_and_keeps_70_remaining(self):
        conn = fresh()
        self.assertEqual(save_page(conn, 'R', '0', page(0, 50), '50', False, T1), 50)
        state = progress(conn, 'R')
        self.assertEqual((state['enumerated'], state['remaining'], state['exhausted']), ('50', '70', False))
        self.assertEqual(state['items'], {'queued': 50})

    def test_exp_d03_a_failure_mid_page_leaves_neither_items_nor_cursor_progress(self):
        conn = fresh()
        with self.assertRaises(RuntimeError):
            save_page(conn, 'R', '0', page(0, 50), '50', False, T1, fail_after_items=True)
        self.assertEqual(rows(conn), [])
        self.assertEqual(progress(conn, 'R')['enumerated'], '0')
        self.assertEqual(save_page(conn, 'R', '0', page(0, 50), '50', False, T1), 50)  # resumes from the same cursor
        self.assertEqual(len(rows(conn)), 50)

    def test_exp_d04_a_replayed_page_registers_nothing_twice_and_cursor_gaps_are_refused(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 10), '10', False, T1)
        with self.assertRaises(QueueError):  # a replay of the first page: the stored cursor is already 10
            save_page(conn, 'R', '0', page(0, 10), '10', False, T1)
        with self.assertRaises(QueueError):  # skipping ahead would leave a hole
            save_page(conn, 'R', '20', page(20, 10), '30', False, T1)
        with self.assertRaises(QueueError):  # the page must cover exactly the cursor advance
            save_page(conn, 'R', '10', page(10, 5), '20', False, T1)
        with self.assertRaises(QueueError):  # the same target at another ordinal
            save_page(conn, 'R', '10', [('10', 'T3')], '11', False, T1)
        self.assertEqual((len(rows(conn)), progress(conn, 'R')['enumerated']), (10, '10'))
        # an idempotent retry of the pending page after a lost response: same target and ordinal are skipped
        conn.execute("INSERT INTO exploration_item(run_id,target_key,ordinal,status,revision,attempts,evaluation_status,diagnostic_json)"
                     " VALUES('R','T10','10','queued',1,0,'not_evaluated','[]')")
        self.assertEqual(save_page(conn, 'R', '10', [('10', 'T10')], '11', False, T1), 0)
        self.assertEqual(len(rows(conn)), 11)

    def test_exp_d07_a_late_commit_from_an_expired_lease_is_refused(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 3), '3', True, T1)
        first = acquire(conn, 'R', 'worker-A', T1, T2)
        self.assertEqual((first['targetKey'], first['attempt']), ('T0', 1))
        second = acquire(conn, 'R', 'worker-B', T3, '2026-01-01T00:10:00Z')  # A's lease expired at T2
        self.assertEqual(second['targetKey'], 'T0')       # the expired item is taken again, lowest ordinal first
        self.assertEqual(second['attempt'], 2)
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'T0', 'worker-A', 'proposed', T3)     # late, stale token
        self.assertEqual(rows(conn)[0][2], 'running')
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'T0', 'worker-B', 'proposed', '2026-01-01T01:00:00Z')  # B's own lease expired
        commit_item(conn, 'R', 'T0', 'worker-B', 'proposed', T3)
        self.assertEqual(rows(conn)[0][2], 'proposed')
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'T0', 'worker-B', 'failed', T3)  # no second commit
        attempts = [tuple(r) for r in conn.execute('SELECT attempt_no, lease_token, result FROM exploration_attempt ORDER BY attempt_no')]
        self.assertEqual(attempts, [(1, 'worker-A', None), (2, 'worker-B', 'proposed')])

    def test_decimal_ordinals_are_ordered_numerically_and_final_states_are_not_completion(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 12), '12', True, T1)
        order = []
        for n in range(12):
            item = acquire(conn, 'R', f'w{n}', T1, T2)
            order.append(item['ordinal'])
            commit_item(conn, 'R', item['targetKey'], f'w{n}', 'blocked' if n == 3 else 'proposed', T1)
        self.assertEqual(order, [str(i) for i in range(12)])  # '9' before '10'
        self.assertIsNone(acquire(conn, 'R', 'w99', T1, T2))
        state = progress(conn, 'R')
        self.assertEqual(state['items'], {'proposed': 11, 'blocked': 1})
        self.assertEqual(conn.execute("SELECT evaluation_status FROM exploration_item WHERE target_key='T3'").fetchone()[0], 'unknown')
        for bad in ('reviewed', 'queued', 'weird'):
            conn.execute("UPDATE exploration_item SET status='queued' WHERE target_key='T0'")
            token = 'wz-' + bad  # the candidate DDL makes (run, lease_token) unique, so every attempt needs a fresh token
            item = acquire(conn, 'R', token, T1, T2)
            with self.assertRaises(QueueError):
                commit_item(conn, 'R', item['targetKey'], token, bad, T1)
            conn.execute("UPDATE exploration_item SET status='proposed', lease_token=NULL, lease_until=NULL WHERE target_key='T0'")

    def test_state_survives_closing_and_reopening_the_database_file(self):
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / 'work.db')
            conn = fresh(open_queue(path))
            save_page(conn, 'R', '0', page(0, 5), '5', False, T1)
            acquire(conn, 'R', 'worker-A', T1, T2)
            conn.close()
            conn = open_queue(path)
            self.assertEqual(progress(conn, 'R')['enumerated'], '5')
            self.assertEqual(rows(conn)[0][2], 'running')
            self.assertEqual(acquire(conn, 'R', 'worker-B', T3, '2026-01-01T00:10:00Z')['attempt'], 2)  # recovered by expiry
            self.assertEqual(save_page(conn, 'R', '5', page(5, 5), '10', False, T3), 5)
            conn.close()

    def test_unknown_runs_and_malformed_cursors_are_rejected(self):
        conn = fresh()
        for call in (lambda: save_page(conn, 'NOPE', '0', [], '0', False, T1), lambda: progress(conn, 'NOPE'),
                     lambda: save_page(conn, 'R', '00', [], '0', False, T1), lambda: save_page(conn, 'R', '0', [], '-1', False, T1)):
            with self.assertRaises(QueueError):
                call()
        save_page(conn, 'R', '0', page(0, 3), '3', True, T1)
        with self.assertRaises(QueueError):
            save_page(conn, 'R', '3', page(3, 1), '4', False, T1)  # an exhausted run takes no more pages


if __name__ == '__main__':
    unittest.main()
