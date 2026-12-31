from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from exploration_queue import (QueueError, acquire, add_dependency, approve, commit_item, create_run, finalize, mark_stale,
                               open_queue, pause, progress, resume, retry, save_page, stale_items, submit_request)
from exploration_status import reevaluation_diff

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
    def test_page_accepts_one_shot_iterator_without_losing_items(self):
        conn = fresh()
        self.addCleanup(conn.close)
        self.assertEqual(save_page(conn, 'R', '0', iter(page(0, 3)), '3', False, T1), 3)
        self.assertEqual([r[0] for r in rows(conn)], ['T0', 'T1', 'T2'])

    def test_stale_items_invalidates_transitive_dependents(self):
        conn = fresh()
        self.addCleanup(conn.close)
        save_page(conn, 'R', '0', page(0, 3), '3', False, T1)
        add_dependency(conn, 'R', 'T1', 'T0')
        add_dependency(conn, 'R', 'T2', 'T1')
        self.assertEqual(stale_items(conn, 'R', ['T0'], T2), 3)
        self.assertEqual([r[2] for r in rows(conn)], ['stale'] * 3)

    def test_unvalidated_result_cannot_unlock_or_be_approved(self):
        conn = fresh()
        self.addCleanup(conn.close)
        save_page(conn, 'R', '0', page(0, 2), '2', False, T1)
        add_dependency(conn, 'R', 'T1', 'T0')
        acquire(conn, 'R', 'lease', T1, T3)
        commit_item(conn, 'R', 'T0', 'lease', 'proposed', T2, '{}')
        self.assertIsNone(acquire(conn, 'R', 'next', T2, T3))
        with self.assertRaises(QueueError):
            approve(conn, 'R', 'T0', T2)
        retry(conn, 'R', 'T0', T2)
        self.assertEqual(acquire(conn, 'R', 'retry', T2, T3)['targetKey'], 'T0')

    def test_finalizing_a_paused_run_does_not_allow_enumeration_to_resume(self):
        conn = fresh()
        self.addCleanup(conn.close)
        save_page(conn, 'R', '0', page(0, 2), '2', False, T1)
        self.assertEqual(pause(conn, 'R', T1), 'paused')
        self.assertEqual(finalize(conn, 'R', T2), 'paused')
        with self.assertRaises(QueueError):
            save_page(conn, 'R', '2', page(2, 2), '4', False, T2)
        resume(conn, 'R', T3)
        self.assertEqual(save_page(conn, 'R', '2', page(2, 2), '4', False, T3), 2)

    def test_known_total_cannot_be_exhausted_with_unregistered_targets(self):
        conn = fresh()
        self.addCleanup(conn.close)
        with self.assertRaises(QueueError):
            save_page(conn, 'R', '0', page(0, 50), '50', True, T1)
        self.assertEqual((progress(conn, 'R')['enumerated'], progress(conn, 'R')['exhausted']), ('0', False))
        self.assertEqual(save_page(conn, 'R', '0', page(0, 50), '50', False, T1), 50)
        self.assertEqual(save_page(conn, 'R', '50', page(50, 70), '120', True, T2), 70)

    def test_huge_decimal_cursor_never_expands_the_denominator(self):
        conn = fresh()
        huge = '9' * 5000
        with self.assertRaises(QueueError):
            save_page(conn, 'R', '0', [], huge, False, T1)
        # Simulate a persisted cursor from a very large enumeration.
        next_cursor = '1' + '0' * 5000
        total = '1' + '0' * 4999 + '5'
        conn.execute('UPDATE exploration_run SET next_ordinal=?, total=?, budget=? WHERE run_id=?',
                     (huge, total, huge, 'R'))
        self.assertEqual(save_page(conn, 'R', huge, [(huge, 'large')], next_cursor, False, T1), 1)
        self.assertEqual(progress(conn, 'R')['remaining'], '5')
        self.assertEqual(acquire(conn, 'R', 'lease', T1, T3)['ordinal'], huge)
        conn.close()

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
        save_page(conn, 'R', '0', page(0, 3), '3', False, T1)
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
        self.assertEqual(attempts, [(1, 'worker-A', 'expired'), (2, 'worker-B', 'proposed')])

    def test_lease_expiration_is_exclusive_at_exact_deadline(self):
        conn = fresh()
        self.addCleanup(conn.close)
        save_page(conn, 'R', '0', page(0, 1), '1', False, T1)
        acquire(conn, 'R', 'first', T1, T2)
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'T0', 'first', 'proposed', T2)
        lease = acquire(conn, 'R', 'second', T2, T3)
        self.assertEqual((lease['targetKey'], lease['attempt']), ('T0', 2))
        commit_item(conn, 'R', 'T0', 'second', 'proposed', T2)

    def test_decimal_ordinals_are_ordered_numerically_and_final_states_are_not_completion(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 12), '12', False, T1)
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

    def test_review_defects_pages_tokens_timestamps_and_json_are_refused_cleanly(self):
        conn = fresh()
        for items, nxt in (([('5', 'x'), ('6', 'y')], '2'),            # ordinals unrelated to the cursor
                           ([('2', 'k'), ('2', 'm')], '2'),            # duplicate ordinal
                           ([('0', 'k'), ('1', 'k')], '2'),            # duplicate target
                           ([('1', 'a'), ('0', 'b')], '2'),            # out of order
                           (page(0, 121), '121')):                      # beyond the known total of 120
            with self.assertRaises(QueueError, msg=(items, nxt)):
                save_page(conn, 'R', '0', items, nxt, False, T1)
        self.assertEqual((rows(conn), progress(conn, 'R')['enumerated']), ([], '0'))
        save_page(conn, 'R', '0', page(0, 3), '3', False, T1)
        acquire(conn, 'R', 't1', T1, T2)
        with self.assertRaises(QueueError):
            acquire(conn, 'R', 't1', T1, T2)                           # token reuse is a QueueError, not IntegrityError
        for now, until in (('2026-01-01T00:30:00+09:00', T3), (T1, '2026-01-01T00:10:00.5Z'), ('2026-01-01 00:00:01Z', T3),
                           (T3, T1), (T1, T1)):
            with self.assertRaises(QueueError, msg=(now, until)):
                acquire(conn, 'R', 'tz-' + now + until, now, until)
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'T0', 't1', 'proposed', T1, output_json='{not json')
        self.assertEqual(rows(conn)[0][2], 'running')                  # the bad commit changed nothing
        commit_item(conn, 'R', 'T0', 't1', 'proposed', T1, output_json='{"ok": true}')
        self.assertEqual(rows(conn)[0][2], 'proposed')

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
        conn = open_queue()
        create_run(conn, dict(RUN, total='3'), T0)
        for call in (lambda: save_page(conn, 'NOPE', '0', [], '0', False, T1), lambda: progress(conn, 'NOPE'),
                     lambda: save_page(conn, 'R', '00', [], '0', False, T1), lambda: save_page(conn, 'R', '0', [], '-1', False, T1)):
            with self.assertRaises(QueueError):
                call()
        save_page(conn, 'R', '0', page(0, 3), '3', True, T1)
        with self.assertRaises(QueueError):
            save_page(conn, 'R', '3', page(3, 1), '4', False, T1)  # an exhausted run takes no more pages


class StaleAndRetryTests(unittest.TestCase):
    def test_a_changed_input_digest_stales_the_run_and_every_item_without_deleting_anything(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 4), '4', False, T1)
        lease = acquire(conn, 'R', 'tok-1', T1, T3)
        key = lease['targetKey']
        self.assertEqual(mark_stale(conn, 'R', 'd', T2), 0)                       # same digest: nothing changes
        self.assertEqual({r[2] for r in rows(conn)} - {'running'}, {'queued'})
        revision = conn.execute('SELECT run_revision FROM exploration_run').fetchone()[0]
        self.assertEqual(mark_stale(conn, 'R', 'd2', T2), 4)
        self.assertEqual({r[2] for r in rows(conn)}, {'stale'})
        self.assertEqual(len(rows(conn)), 4)                                       # past results stay as stale rows
        run = conn.execute('SELECT state, run_revision FROM exploration_run').fetchone()
        self.assertEqual((run['state'], run['run_revision']), ('stale', revision + 1))
        with self.assertRaises(QueueError):                                        # the old worker's late commit is refused
            commit_item(conn, 'R', key, 'tok-1', 'proposed', T2, '{}')
        self.assertEqual(conn.execute("SELECT result FROM exploration_attempt WHERE lease_token='tok-1'").fetchone()[0], 'stale')
        self.assertEqual(mark_stale(conn, 'R', 'd3', T3), 0)                       # already stale: nothing changes
        self.assertEqual(conn.execute('SELECT run_revision FROM exploration_run').fetchone()[0], revision + 1)
        for bad in ('', None, 5):
            with self.assertRaises(QueueError):
                mark_stale(conn, 'R', bad, T3)
        with self.assertRaises(QueueError):
            mark_stale(conn, 'NOPE', 'x', T3)

    def test_reevaluation_diff_is_persisted_as_per_item_stale(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 4), '4', False, T1)
        for token, status in (('a', 'proposed'), ('b', 'failed'), ('c', 'proposed')):
            lease = acquire(conn, 'R', token, T1, T3)
            commit_item(conn, 'R', lease['targetKey'], token, status, T2, '{}')
        held = acquire(conn, 'R', 'd', T1, T3)['targetKey']
        status = dict((r[0], r[2]) for r in rows(conn))
        old = {k: 'v1' for k in status}
        results = {k: dict(status=v, digest='v1') for k, v in status.items()}
        new = dict(old, **{held: 'v2'})
        diff = reevaluation_diff(old, new, results, 'd', 'd')
        self.assertEqual(diff['stale'], [held])
        self.assertEqual(stale_items(conn, 'R', diff['stale'], T2), 1)
        after = dict((r[0], r[2]) for r in rows(conn))
        self.assertEqual(after[held], 'stale')
        self.assertEqual({k: v for k, v in after.items() if k != held}, {k: v for k, v in status.items() if k != held})
        with self.assertRaises(QueueError):                                        # the old worker's late commit is refused
            commit_item(conn, 'R', held, 'd', 'proposed', T2, '{}')
        self.assertEqual(stale_items(conn, 'R', diff['stale'], T3), 0)             # already stale: no change
        self.assertEqual(stale_items(conn, 'R', ['nope'], T3), 0)
        with self.assertRaises(QueueError):
            stale_items(conn, 'NOPE', [], T3)
        with self.assertRaises(QueueError):
            stale_items(conn, 'R', [''], T3)

    def test_blocked_and_failed_items_retry_explicitly_while_independent_items_keep_going(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 3), '3', False, T1)
        for token, status in (('a', 'blocked'), ('b', 'failed'), ('c', 'proposed')):
            lease = acquire(conn, 'R', token, T1, T3)
            commit_item(conn, 'R', lease['targetKey'], token, status, T2, '{}')
        before = dict((r[0], r[2]) for r in rows(conn))
        self.assertEqual(sorted(before.values()), ['blocked', 'failed', 'proposed'])
        blocked = next(k for k, v in before.items() if v == 'blocked')
        retry(conn, 'R', blocked, T3)
        self.assertEqual(dict((r[0], r[2]) for r in rows(conn))[blocked], 'queued')
        proposed = next(k for k, v in before.items() if v == 'proposed')
        with self.assertRaises(QueueError):                                        # a finished item is not retried by accident
            retry(conn, 'R', proposed, T3)
        with self.assertRaises(QueueError):
            retry(conn, 'R', 'NOPE', T3)
        failed = next(k for k, v in before.items() if v == 'failed')
        conn.execute("UPDATE exploration_run SET state='canceled' WHERE run_id='R'")
        with self.assertRaises(QueueError):                                        # a canceled run is not revived by a retry
            retry(conn, 'R', failed, T3)
        conn.execute("UPDATE exploration_run SET state='running' WHERE run_id='R'")
        mark_stale(conn, 'R', 'd9', T3)
        with self.assertRaises(QueueError):                                        # stale runs cannot be retried: re-evaluate in a new plan
            retry(conn, 'R', next(k for k, v in before.items() if v == 'failed'), T3)


def status_of(conn):
    return {r['target_key']: r['status'] for r in conn.execute('SELECT target_key, status FROM exploration_item')}


class BudgetTests(unittest.TestCase):
    def make(self, budget, count=5):
        conn = open_queue()
        create_run(conn, dict(RUN, total=str(count), budget=str(budget)), T0)
        save_page(conn, 'R', '0', page(0, count), str(count), True, T1)
        return conn

    def test_the_budget_caps_started_targets_not_the_total_and_the_rest_stays_queued(self):
        conn = self.make(2)
        for n in range(2):
            lease = acquire(conn, 'R', f'w{n}', T1, T3)
            commit_item(conn, 'R', lease['targetKey'], f'w{n}', 'proposed', T2, '{}')
        self.assertIsNone(acquire(conn, 'R', 'w9', T1, T3))                            # budget spent; nothing more starts
        state = progress(conn, 'R')
        self.assertEqual((state['budget'], state['started'], state['budgetExhausted'], state['total']), ('2', 2, True, '5'))
        self.assertEqual(state['items'], {'proposed': 2, 'queued': 3})                  # unstarted targets are not dropped
        self.assertEqual(finalize(conn, 'R', T2), 'partial')                            # a spent budget is never complete
        exact = self.make(2, 2)                                                         # budget equals the work: not 'exhausted'
        for n in range(2):
            lease = acquire(exact, 'R', f'e{n}', T1, T3)
            commit_item(exact, 'R', lease['targetKey'], f'e{n}', 'proposed', T2, '{}')
        self.assertFalse(progress(exact, 'R')['budgetExhausted'])
        self.assertEqual(finalize(exact, 'R', T2), 'partial')

    def test_retrying_or_re_leasing_a_started_target_does_not_spend_more_budget(self):
        conn = self.make(1, 2)
        first = acquire(conn, 'R', 'a', T1, T2)
        self.assertEqual(first['targetKey'], 'T0')
        again = acquire(conn, 'R', 'b', T3, '2026-01-01T00:10:00Z')                    # lease of T0 expired: same target again
        self.assertEqual((again['targetKey'], again['attempt']), ('T0', 2))
        commit_item(conn, 'R', 'T0', 'b', 'failed', T3, '{}')
        retry(conn, 'R', 'T0', T3)
        self.assertEqual(acquire(conn, 'R', 'c', T3, '2026-01-01T00:20:00Z')['targetKey'], 'T0')   # retry is allowed
        self.assertEqual(progress(conn, 'R')['started'], 1)

    def test_a_started_target_is_chosen_over_a_fresh_one_when_the_budget_is_spent_and_unknown_runs_fail_cleanly(self):
        conn = self.make(1, 3)
        lease = acquire(conn, 'R', 'a', T1, T3)
        commit_item(conn, 'R', lease['targetKey'], 'a', 'blocked', T2, '{}')
        retry(conn, 'R', 'T0', T3)
        self.assertEqual(acquire(conn, 'R', 'b', T3, '2026-01-01T00:10:00Z')['targetKey'], 'T0')
        with self.assertRaises(QueueError):
            acquire(conn, 'NOPE', 'z', T1, T3)
        zero = self.make(0)
        self.assertIsNone(acquire(zero, 'R', 'a', T1, T3))
        self.assertTrue(progress(zero, 'R')['budgetExhausted'])


class DependencyAndFinalizeTests(unittest.TestCase):
    def setUp(self):
        self.conn = fresh()
        save_page(self.conn, 'R', '0', page(0, 4), '4', False, T1)   # T0..T3, 116 targets remain

    def run_one(self, token, status):
        lease = acquire(self.conn, 'R', token, T1, T3)
        commit_item(self.conn, 'R', lease['targetKey'], token, status, T2, '{}')
        return lease['targetKey']

    def test_a_dependent_waits_for_its_dependency_and_independent_items_keep_going(self):
        add_dependency(self.conn, 'R', 'T0', 'T1')          # T0 needs T1
        self.assertEqual(acquire(self.conn, 'R', 'a', T1, T3)['targetKey'], 'T1')      # T0 skipped while T1 is unfinished
        self.assertEqual(acquire(self.conn, 'R', 'b', T1, T3)['targetKey'], 'T2')      # an independent item continues
        commit_item(self.conn, 'R', 'T1', 'a', 'proposed', T2, '{}')
        self.assertEqual(acquire(self.conn, 'R', 'c', T1, T3)['targetKey'], 'T0')      # released once T1 is done

    def test_a_failed_dependency_blocks_every_dependent_transitively_but_nothing_else(self):
        add_dependency(self.conn, 'R', 'T0', 'T1')
        add_dependency(self.conn, 'R', 'T3', 'T0')
        self.assertEqual(acquire(self.conn, 'R', 'a', T1, T3)['targetKey'], 'T1')
        commit_item(self.conn, 'R', 'T1', 'a', 'failed', T2, '{}')
        self.assertEqual(status_of(self.conn), {'T0': 'blocked', 'T1': 'failed', 'T2': 'queued', 'T3': 'blocked'})
        row = self.conn.execute("SELECT diagnostic_json, evaluation_status FROM exploration_item WHERE target_key='T0'").fetchone()
        self.assertEqual((row['diagnostic_json'], row['evaluation_status']), ('{"blockedBy": ["T1"]}', 'unknown'))
        self.assertEqual(acquire(self.conn, 'R', 'b', T1, T3)['targetKey'], 'T2')

    def test_target_keys_with_commas_are_kept_whole_and_retry_under_a_failed_dependency_re_blocks_with_a_reason(self):
        conn = open_queue()
        create_run(conn, dict(RUN, total='3'), T0)
        save_page(conn, 'R', '0', [('0', 'A,B'), ('1', 'C'), ('2', 'D')], '3', True, T1)
        add_dependency(conn, 'R', 'C', 'A,B')
        lease = acquire(conn, 'R', 'x', T1, T3)
        self.assertEqual(lease['targetKey'], 'A,B')
        commit_item(conn, 'R', 'A,B', 'x', 'failed', T2, '{}')
        diag = conn.execute("SELECT diagnostic_json FROM exploration_item WHERE target_key='C'").fetchone()[0]
        self.assertEqual(diag, '{"blockedBy": ["A,B"]}')
        retry(conn, 'R', 'C', T3)                                                      # dependency still failed
        row = conn.execute("SELECT status, diagnostic_json FROM exploration_item WHERE target_key='C'").fetchone()
        self.assertEqual((row['status'], row['diagnostic_json']), ('blocked', '{"blockedBy": ["A,B"]}'))
        retry(conn, 'R', 'A,B', T3)
        self.assertEqual(status_of(conn)['A,B'], 'queued')

    def test_retrying_an_item_reopens_a_completed_run(self):
        conn = open_queue()
        create_run(conn, dict(RUN, total='1'), T0)
        save_page(conn, 'R', '0', page(0, 1), '1', True, T1)
        lease = acquire(conn, 'R', 'w', T1, T3)
        commit_item(conn, 'R', lease['targetKey'], 'w', 'failed', T2, '{}')
        conn.execute("UPDATE exploration_run SET state='completed' WHERE run_id='R'")   # as if finalized earlier
        retry(conn, 'R', 'T0', T3)
        self.assertEqual(conn.execute('SELECT state FROM exploration_run').fetchone()[0], 'partial')

    def test_cycles_self_edges_and_unknown_targets_are_refused_without_changes(self):
        add_dependency(self.conn, 'R', 'T0', 'T1')
        add_dependency(self.conn, 'R', 'T1', 'T2')
        for args in (('T2', 'T0'), ('T1', 'T0'), ('T0', 'T0'), ('T0', 'NOPE'), ('NOPE', 'T0')):
            with self.assertRaises(QueueError, msg=args):
                add_dependency(self.conn, 'R', *args)
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM exploration_dependency').fetchone()[0], 2)
        add_dependency(self.conn, 'R', 'T0', 'T1')                                      # a repeated edge is harmless
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM exploration_dependency').fetchone()[0], 2)

    def test_finalize_completes_only_a_fully_enumerated_and_fully_finished_run(self):
        conn = open_queue()
        create_run(conn, dict(RUN, total='2'), T0)
        save_page(conn, 'R', '0', page(0, 2), '2', True, T1)
        self.assertEqual(finalize(conn, 'R', T2), 'partial')                           # still queued
        statuses = ('proposed', 'needs_review')
        for n, status in enumerate(statuses):
            lease = acquire(conn, 'R', f'w{n}', T1, T3)
            commit_item(conn, 'R', lease['targetKey'], f'w{n}', status, T2, '{}')
        self.assertEqual(finalize(conn, 'R', T2, budget_stopped=True), 'partial')      # a budget stop is never complete
        self.assertEqual(finalize(conn, 'R', T3), 'partial')  # unvalidated output
        self.assertEqual(conn.execute('SELECT state FROM exploration_run').fetchone()[0], 'partial')

    def test_finalize_is_partial_for_blocked_items_unknown_totals_and_short_enumerations(self):
        self.run_one('a', 'blocked')
        self.assertEqual(finalize(self.conn, 'R', T2), 'partial')                       # total 120, only 4 enumerated
        for label, total, exhausted in (('unknown total', None, True), ('short', '9', True)):
            conn = open_queue()
            create_run(conn, dict(RUN, total=total), T0)
            if total is not None:
                with self.assertRaises(QueueError):
                    save_page(conn, 'R', '0', page(0, 1), '1', exhausted, T1)
                exhausted = False
            save_page(conn, 'R', '0', page(0, 1), '1', exhausted, T1)
            lease = acquire(conn, 'R', 'w', T1, T3)
            commit_item(conn, 'R', lease['targetKey'], 'w', 'proposed', T2, '{}')
            self.assertEqual(finalize(conn, 'R', T2), 'partial', label)
        empty = open_queue()
        create_run(empty, dict(RUN, total='0'), T0)
        save_page(empty, 'R', '0', [], '0', True, T1)
        self.assertEqual(finalize(empty, 'R', T2), 'partial')                           # nothing evaluated is not complete

    def test_finalize_leaves_stale_and_canceled_runs_and_rejects_unknown_runs(self):
        mark_stale(self.conn, 'R', 'other', T2)
        self.assertEqual(finalize(self.conn, 'R', T3), 'stale')
        with self.assertRaises(QueueError):
            finalize(self.conn, 'NOPE', T3)

    def test_human_approval_makes_a_proposed_item_reviewed_and_refuses_other_states(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 2), '2', False, T1)
        lease = acquire(conn, 'R', 'a', T1, T3)
        commit_item(conn, 'R', lease['targetKey'], 'a', 'proposed', T1, '{}')
        approve(conn, 'R', lease['targetKey'], T2)
        self.assertEqual(rows(conn)[0][2], 'reviewed')
        with self.assertRaises(QueueError):
            approve(conn, 'R', lease['targetKey'], T2)
        with self.assertRaises(QueueError):
            approve(conn, 'R', 'T1', T2)
        self.assertEqual(rows(conn)[1][2], 'queued')


class ReceiptTests(unittest.TestCase):
    def test_pause_freezes_enumeration_until_explicit_resume(self):
        conn = fresh()
        save_page(conn, 'R', '0', page(0, 2), '2', False, T1)
        self.assertEqual(pause(conn, 'R', T1), 'paused')
        with self.assertRaises(QueueError):
            save_page(conn, 'R', '2', page(2, 2), '4', False, T2)
        self.assertEqual(progress(conn, 'R')['enumerated'], '2')
        self.assertEqual(resume(conn, 'R', T2), 'running')
        self.assertEqual(save_page(conn, 'R', '2', page(2, 2), '4', False, T3), 2)

    def test_request_failure_rolls_back_page_and_receipt_together(self):
        conn = fresh()

        def fail():
            save_page(conn, 'R', '0', page(0, 2), '2', False, T1)
            raise RuntimeError('lost before receipt')

        with self.assertRaisesRegex(RuntimeError, 'lost before receipt'):
            submit_request(conn, 'P', 'req', 'd', 'R', fail)
        self.assertEqual(progress(conn, 'R')['enumerated'], '0')
        self.assertEqual(rows(conn), [])
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM work_request').fetchone()[0], 0)
        result = submit_request(conn, 'P', 'req', 'd', 'R',
                                lambda: save_page(conn, 'R', '0', page(0, 2), '2', False, T1))
        self.assertEqual(result, 2)
        self.assertEqual(progress(conn, 'R')['enumerated'], '2')

    def test_concurrent_retries_run_the_callback_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'queue.db'
            with closing(fresh(open_queue(path))):
                pass
            barrier, calls = Barrier(2), []

            def request():
                with closing(open_queue(path)) as conn:
                    barrier.wait(timeout=5)

                    def make():
                        calls.append(1)
                        save_page(conn, 'R', '0', page(0, 2), '2', False, T1)
                        return {'cursor': '2'}

                    return submit_request(conn, 'P', 'req', 'd', 'R', make)

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: request(), range(2)))
            self.assertEqual(results, [{'cursor': '2'}, {'cursor': '2'}])
            self.assertEqual(len(calls), 1)

    def test_a_repeated_request_returns_the_stored_response_without_running_again(self):
        conn = fresh()
        calls = []

        def make():
            calls.append(1)
            return dict(created=len(calls))
        first = submit_request(conn, 'P', 'req-1', 'dig-1', 'R', make)
        again = submit_request(conn, 'P', 'req-1', 'dig-1', 'R', make)
        self.assertEqual((first, again, len(calls)), ({'created': 1}, {'created': 1}, 1))
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM work_request').fetchone()[0], 1)

    def test_the_producer_may_use_the_queue_itself_and_the_run_must_belong_to_the_project(self):
        conn = open_queue()
        create_run(conn, dict(RUN, total='2'), T0)

        def make():                                   # the request creates the items and finalizes: own transactions
            save_page(conn, 'R', '0', page(0, 2), '2', True, T1)
            return dict(state=finalize(conn, 'R', T2), enumerated=progress(conn, 'R')['enumerated'])
        self.assertEqual(submit_request(conn, 'P', 'req', 'd', 'R', make), {'enumerated': '2', 'state': 'partial'})
        self.assertEqual(submit_request(conn, 'P', 'req', 'd', 'R', make), {'enumerated': '2', 'state': 'partial'})  # no second save_page
        self.assertEqual(len(rows(conn)), 2)
        with self.assertRaises(QueueError):           # RUN belongs to project P
            submit_request(conn, 'OTHER', 'req', 'd', 'R', lambda: {})
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM work_request').fetchone()[0], 1)

    def test_when_another_caller_stores_the_same_request_first_that_response_wins(self):
        conn = fresh()

        def racing():                                  # a concurrent caller stores the request while this one produces
            submit_request(conn, 'P', 'req', 'd', 'R', lambda: {'winner': 1})
            return {'loser': 2}
        self.assertEqual(submit_request(conn, 'P', 'req', 'd', 'R', racing), {'winner': 1})
        self.assertEqual(submit_request(conn, 'P', 'req', 'd', 'R', lambda: {'again': 3}), {'winner': 1})
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM work_request').fetchone()[0], 1)

    def test_the_same_id_with_other_content_conflicts_and_bad_input_stores_nothing(self):
        conn = fresh()
        submit_request(conn, 'P', 'req-1', 'dig-1', 'R', lambda: {'ok': True})
        with self.assertRaises(QueueError):
            submit_request(conn, 'P', 'req-1', 'dig-2', 'R', lambda: {'ok': False})
        for args in (('', 'r', 'd', 'R'), ('P', '', 'd', 'R'), ('P', 'r', '', 'R'), ('P', 'r', 'd', 'NOPE'), ('P', 'r', 5, 'R')):
            with self.assertRaises(QueueError, msg=args):
                submit_request(conn, *args, lambda: {})
        with self.assertRaises(QueueError):                                            # not JSON: nothing is stored
            submit_request(conn, 'P', 'req-2', 'd', 'R', lambda: {'x': float('nan')})
        with self.assertRaises(RuntimeError):                                          # a failing producer stores nothing
            submit_request(conn, 'P', 'req-3', 'd', 'R', lambda: (_ for _ in ()).throw(RuntimeError('boom')))
        self.assertEqual(conn.execute('SELECT request_id FROM work_request').fetchall()[0][0], 'req-1')
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM work_request').fetchone()[0], 1)
        self.assertEqual(submit_request(conn, 'P', 'req-3', 'd', 'R', lambda: {'retry': 1}), {'retry': 1})   # id is reusable
        

class QueueSchemaSafetyTest(unittest.TestCase):
    def test_unknown_or_modified_schema_is_never_initialized(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'queue.db'
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE unrelated(value TEXT)')
                db.commit()
            original = path.read_bytes()
            with self.assertRaisesRegex(QueueError, 'Unknown exploration queue schema'):
                open_queue(path)
            self.assertEqual(path.read_bytes(), original)
            path.unlink()
            open_queue(path).close()
            with closing(sqlite3.connect(path)) as db:
                db.execute('ALTER TABLE exploration_run ADD COLUMN unexpected TEXT')
                db.commit()
            original = path.read_bytes()
            with self.assertRaisesRegex(QueueError, 'Unknown exploration queue schema'):
                open_queue(path)
            self.assertEqual(path.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
