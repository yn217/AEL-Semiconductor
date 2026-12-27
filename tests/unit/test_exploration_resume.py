"""EXP-AT-04/05/10 end to end: plan paging + durable queue + status, across closing and reopening a database file."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from exploration_plan import new_cursor, page
from exploration_queue import (QueueError, acquire, commit_item, create_run, finalize, mark_stale, open_queue, progress,
                               retry, save_page)
from exploration_status import completion, reevaluation_diff

T = ['2026-01-01T00:%02d:00Z' % n for n in range(40)]
TOTAL = 30
PLAN = dict(id='PL', revision=1)


def run_row(**extra):
    return dict(dict(runId='R', projectId='P', snapshotId='S', profileId='default', planId='PL', planRevision=1,
                     inputDigest='d1', total=str(TOTAL)), **extra)


def produce(ordinal):
    return f'K{ordinal}'


def enumerate_pages(conn, cursor, now, pages, size=7):
    for _ in range(pages):
        items, nxt = page(PLAN, cursor, TOTAL, produce, size)
        if not items:
            break
        save_page(conn, 'R', cursor['nextOrdinal'], [(i['ordinal'], i['value']) for i in items], nxt['nextOrdinal'],
                  nxt['exhausted'], now)
        cursor = nxt
    return cursor


def stored_cursor(conn):
    row = conn.execute('SELECT next_ordinal, exhausted FROM exploration_run WHERE run_id=?', ('R',)).fetchone()
    return dict(new_cursor('PL', 1), nextOrdinal=row['next_ordinal'], exhausted=bool(row['exhausted']))


def statuses(conn):
    return {r['target_key']: r['status'] for r in conn.execute('SELECT target_key, status FROM exploration_item')}


class ResumeTests(unittest.TestCase):
    def test_exp_at_04_restart_in_the_middle_of_enumeration_and_work_loses_and_duplicates_nothing(self):
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / 'work.db')
            conn = open_queue(path)
            create_run(conn, run_row(), T[0])
            enumerate_pages(conn, new_cursor('PL', 1), T[1], 2)           # 14 of 30 registered, then the process "dies"
            lost = acquire(conn, 'R', 'dead-worker', T[1], T[2])           # holds a lease that is never committed
            done = acquire(conn, 'R', 'w-ok', T[1], T[9])
            commit_item(conn, 'R', done['targetKey'], 'w-ok', 'proposed', T[1], '{}')
            conn.close()

            conn = open_queue(path)                                        # restart: resume from the STORED cursor
            self.assertEqual(progress(conn, 'R')['enumerated'], '14')
            enumerate_pages(conn, stored_cursor(conn), T[5], 10)
            self.assertEqual((progress(conn, 'R')['enumerated'], progress(conn, 'R')['exhausted']), (str(TOTAL), True))
            keys = [r[0] for r in conn.execute('SELECT target_key FROM exploration_item ORDER BY CAST(ordinal AS INTEGER)')]
            self.assertEqual(keys, [f'K{i}' for i in range(TOTAL)])        # no hole, no duplicate

            seen = [done['targetKey']]
            n = 0
            while True:                                                    # the dead worker's lease has expired by T[5]
                n += 1
                item = acquire(conn, 'R', f'w{n}', T[5], T[8])
                if item is None:
                    break
                seen.append(item['targetKey'])
                commit_item(conn, 'R', item['targetKey'], f'w{n}', 'proposed', T[5], '{}')
            self.assertEqual(sorted(seen), sorted(keys))                   # each target finished exactly once
            self.assertEqual(conn.execute("SELECT attempts FROM exploration_item WHERE target_key=?", (lost['targetKey'],)).fetchone()[0], 2)
            with self.assertRaises(QueueError):                            # the dead worker cannot commit after the restart
                commit_item(conn, 'R', lost['targetKey'], 'dead-worker', 'failed', T[5])
            self.assertEqual(finalize(conn, 'R', T[6]), 'completed')
            conn.close()

    def test_exp_at_05_a_spec_change_makes_a_new_plan_revision_and_stales_old_results_with_a_delta(self):
        conn = open_queue()
        create_run(conn, run_row(total='4'), T[0])
        save_page(conn, 'R', '0', [(str(i), f'K{i}') for i in range(4)], '4', True, T[1])
        for n in range(4):
            item = acquire(conn, 'R', f't{n}', T[1], T[3])
            commit_item(conn, 'R', item['targetKey'], f't{n}', 'proposed', T[1], '{}')
        self.assertEqual(finalize(conn, 'R', T[2]), 'completed')
        old = {f'K{i}': f'g{i}' for i in range(4)}
        results = {k: dict(status=s, digest=old[k]) for k, s in statuses(conn).items()}
        self.assertEqual(mark_stale(conn, 'R', 'd2', T[4]), 4)             # new input digest = new plan revision
        self.assertEqual(set(statuses(conn).values()), {'stale'})
        self.assertEqual(finalize(conn, 'R', T[5]), 'stale')               # the old run is never completed again
        new = dict(old, K1='g1x')
        del new['K3']
        new['K4'] = 'g4'
        diff = reevaluation_diff(old, new, results, 'd1', 'd2')
        self.assertEqual((diff['evaluate'], diff['removed'], diff['added']), (['K0', 'K1', 'K2', 'K4'], ['K3'], ['K4']))
        self.assertEqual(sorted(diff['stale']), ['K0', 'K1', 'K2', 'K3'])
        with self.assertRaises(QueueError):
            save_page(conn, 'R', '4', [], '4', True, T[5])                 # the old run takes no more pages
        with self.assertRaises(QueueError):
            retry(conn, 'R', 'K0', T[5])
        new_run = run_row(runId='R2', planRevision=2, inputDigest='d2', total='4')
        create_run(conn, new_run, T[5])                                    # old rows stay readable next to the new run
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM exploration_item WHERE run_id='R' AND status='stale'").fetchone()[0], 4)
        self.assertEqual(progress(conn, 'R2')['enumerated'], '0')

    def test_exp_at_10_budget_blocked_and_failed_never_look_complete_and_independent_work_continues(self):
        conn = open_queue()
        create_run(conn, run_row(total='6', budget='5'), T[0])
        save_page(conn, 'R', '0', [(str(i), f'K{i}') for i in range(6)], '6', True, T[1])
        plan = ['failed', 'blocked', 'proposed', 'proposed', 'proposed']
        for n, status in enumerate(plan):
            item = acquire(conn, 'R', f'b{n}', T[1], T[3])
            commit_item(conn, 'R', item['targetKey'], f'b{n}', status, T[1], '{}')
        self.assertIsNone(acquire(conn, 'R', 'b-over', T[1], T[3]))        # the budget is spent; K5 stays queued
        state = progress(conn, 'R')
        self.assertEqual((state['budgetExhausted'], state['items']['queued'], state['items']['proposed']), (True, 1, 3))
        self.assertEqual(finalize(conn, 'R', T[2], budget_stopped=True), 'partial')
        got = completion(6, 6, True, statuses(conn), budget_stopped=True)
        self.assertEqual((got['state'], got['evaluationComplete'], got['reviewComplete'], got['failed'], got['unknown']),
                         ('partial', False, False, 1, 0))
        self.assertEqual(finalize(conn, 'R', T[2]), 'partial')             # even unflagged, unfinished work is not completion
        retry(conn, 'R', 'K0', T[3])
        item = acquire(conn, 'R', 'b-retry', T[3], T[5])
        self.assertEqual((item['targetKey'], item['attempt']), ('K0', 2))  # an explicit retry does not spend more budget


if __name__ == '__main__':
    unittest.main()
