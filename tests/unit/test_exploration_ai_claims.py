from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from exploration_queue import QueueError, acquire, commit_item, create_run, finalize, open_queue, save_page
from exploration_status import completion

T0, T1, T2, T3 = ('2026-01-01T00:00:0%dZ' % n for n in range(4))
RUN = dict(runId='R', projectId='P', snapshotId='S', profileId='default', planId='PL', planRevision=1,
           inputDigest='d', total='6')
AI_CLAIMS = json.dumps({'aiSelfEvaluation': 'complete', 'status': 'completed', 'sufficient': True,
                        'generatedCount': 6, 'message': 'N items generated, exploration is sufficient'})


def run_with(enumerated, exhausted=None):
    conn = open_queue()
    create_run(conn, RUN, T0)
    save_page(conn, 'R', '0', [(str(i), f'T{i}') for i in range(enumerated)], str(enumerated),
              enumerated == 6 if exhausted is None else exhausted, T1)
    return conn


def work(conn, count, final='proposed'):
    for n in range(count):
        lease = acquire(conn, 'R', f'L{n}', T1, T3)
        commit_item(conn, 'R', lease['targetKey'], lease['leaseToken'], final, T2, AI_CLAIMS)


class QueueIgnoresAiClaimsTests(unittest.TestCase):
    def test_ai_claims_do_not_complete_a_run_whose_enumeration_is_unfinished(self):
        conn = run_with(3)
        work(conn, 3)
        self.assertEqual(finalize(conn, 'R', T3), 'partial')

    def test_ai_claims_do_not_complete_a_run_with_unprocessed_items(self):
        conn = run_with(6)
        work(conn, 5)
        self.assertEqual(finalize(conn, 'R', T3), 'partial')
        conn2 = run_with(6)
        work(conn2, 5)
        lease = acquire(conn2, 'R', 'LX', T1, T3)
        commit_item(conn2, 'R', lease['targetKey'], lease['leaseToken'], 'blocked', T2, AI_CLAIMS)
        self.assertEqual(finalize(conn2, 'R', T3), 'partial')

    def test_ai_claims_do_not_override_a_budget_stop_or_an_unknown_total(self):
        conn = run_with(6)
        work(conn, 6)
        self.assertEqual(finalize(conn, 'R', T3, budget_stopped=True), 'partial')
        unknown = open_queue()
        create_run(unknown, dict(RUN, total=None), T0)
        save_page(unknown, 'R', '0', [(str(i), f'T{i}') for i in range(6)], '6', True, T1)
        work(unknown, 6)
        self.assertEqual(finalize(unknown, 'R', T3), 'partial')

    def test_a_claimed_status_is_not_a_valid_result_and_leaves_the_item_running(self):
        conn = run_with(6)
        lease = acquire(conn, 'R', 'L0', T1, T3)
        for claimed in ('completed', 'complete', 'sufficient', 'ai_done'):
            with self.assertRaises(QueueError, msg=claimed):
                commit_item(conn, 'R', lease['targetKey'], lease['leaseToken'], claimed, T2, AI_CLAIMS)
        self.assertEqual(conn.execute("SELECT status FROM exploration_item WHERE target_key=?",
                                      (lease['targetKey'],)).fetchone()[0], 'running')
        self.assertEqual(finalize(conn, 'R', T3), 'partial')

    def test_self_claims_do_not_validate_all_registered_outputs(self):
        conn = run_with(6)
        work(conn, 6)
        self.assertEqual(finalize(conn, 'R', T3), 'partial')

    def test_core_validated_context_is_bound_to_the_target(self):
        conn = run_with(1, exhausted=False)
        lease = acquire(conn, 'R', 'L', T1, T3)
        key = lease['targetKey']
        output = json.dumps(dict(snapshotId='S', profileId='default', inputDigest='d',
            records=[dict(candidate={}, independent=dict(generator='G', reviewer='V',
                checks=dict(sideEffect=True, retention=True, conditionInversion=True)))]))
        detail = json.dumps(dict(outputRef=dict(runId='R', targetKey=key)))
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', key, 'L', 'needs_review', T2, output, detail,
                        validated_context=('S', 'default', 'd', 'wrong'))
        commit_item(conn, 'R', key, 'L', 'needs_review', T2, output, detail,
                    validated_context=('S', 'default', 'd', key))
        row = conn.execute('SELECT evaluation_status FROM exploration_item WHERE target_key=?', (key,)).fetchone()
        self.assertEqual(row[0], 'valid')


class StatusIgnoresAiClaimsTests(unittest.TestCase):
    def test_completion_accepts_no_ai_input_and_no_self_reported_status(self):
        for key in ('ai_generated_count', 'ai_self_evaluation', 'sufficient', 'generated'):
            with self.assertRaises(TypeError, msg=key):
                completion(4, 2, False, {'a': 'proposed'}, **{key: 4})
        for claimed in ('complete', 'completed', 'done', 'sufficient', 'ai_complete'):
            with self.assertRaises(ValueError, msg=claimed):
                completion(4, 4, True, {'a': claimed})

    def test_a_generated_count_equal_to_the_total_does_not_count_as_enumerated(self):
        got = completion(120, 50, False, {str(i): 'proposed' for i in range(50)})
        self.assertEqual((got['state'], got['enumerationComplete'], got['remaining']), ('partial', False, 70))
        with self.assertRaises(ValueError):   # a count beyond the registered targets cannot be claimed
            completion(120, 50, False, {str(i): 'proposed' for i in range(120)})

    def test_unprocessed_targets_keep_the_state_below_evaluated(self):
        got = completion(4, 4, True, {'a': 'proposed', 'b': 'proposed', 'c': 'proposed'})
        self.assertEqual((got['state'], got['evaluationComplete']), ('enumerated', False))


if __name__ == '__main__':
    unittest.main()
