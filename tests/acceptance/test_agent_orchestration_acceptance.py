"""Acceptance tests for docs/85 §5 and §7.4 (issue #527).

Expectations are written from the spec text and tests/contracts/ai-harness-cases.json, not copied from
implementation output. They run against the existing library spikes (exploration_queue,
ai_verification_generation, ai_spec_authoring); there is no AgentTask runner yet, so tests that need
behaviour the libraries lack fail instead of being skipped. Passing here is not independent review.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from exploration_queue import (QueueError, acquire, add_dependency, commit_item, create_run, finalize, mark_stale,
                               open_queue, progress, save_page)
from ai_verification_generation import GenerationError, GenerationRun, target_key
from ai_spec_authoring import transition_decision

T0, T1, T2, T3, T4 = ('2026-01-01T00:00:%02dZ' % n for n in (0, 10, 20, 30, 40))
CASES = {c['id']: c for c in json.loads((ROOT / 'tests/contracts/ai-harness-cases.json').read_text(encoding='utf-8'))['cases']}


def make_run(conn, keys, **extra):
    run = dict(runId='R', projectId='P', snapshotId='S', profileId='default', planId='PL', planRevision=1,
               inputDigest='d1', total=str(len(keys)))
    run.update(extra)
    create_run(conn, run, T0)
    save_page(conn, 'R', '0', [(str(i), k) for i, k in enumerate(keys)], str(len(keys)), True, T0)
    return conn


def statuses(conn):
    return {r[0]: r[1] for r in conn.execute('SELECT target_key, status FROM exploration_item')}


def work(conn, token, status='proposed', now=T1, until=T3):
    got = acquire(conn, 'R', token, now, until)
    commit_item(conn, 'R', got['targetKey'], token, status, now)
    return got['targetKey']


def gen_run(n=1, **kw):
    keys = [target_key(f'OB-{i}', 'P1', 'v1') for i in range(n)]
    return GenerationRun('S1', 'P1', iter(keys), anchors={k: {'A1'} for k in keys}, **kw), keys


def candidate(key, **kw):
    c = {'preconditions': ['idle'], 'stimulus': ['push'], 'expected': [{'checkpoint': 'after_push', 'check': 'full=1'}], 'observables': ['full'],
         'obligationRefs': [json.loads(key)[0]], 'profiles': ['P1'], 'method': 'sim', 'limitations': [],
         'sourceAnchorRefs': ['A1'], 'expectedOrigin': 'approved_spec', 'detectionRationale': 'flag stuck'}
    c.update(kw)
    return c


def pass_all(_):
    return {'sideEffect': True, 'retention': True, 'conditionInversion': True}


class AI8501(unittest.TestCase):
    def test_blocked_item_does_not_stop_independent_items(self):
        conn = make_run(open_queue(), ['A', 'B', 'C'])
        add_dependency(conn, 'R', 'B', 'A')
        work(conn, 'L1', 'blocked')
        self.assertEqual(statuses(conn), {'A': 'blocked', 'B': 'blocked', 'C': 'queued'})
        self.assertEqual(work(conn, 'L2'), 'C')
        self.assertEqual(statuses(conn)['C'], 'proposed')

    def test_lease_expiry_resume_registers_once_and_late_worker_is_refused(self):
        conn = make_run(open_queue(), ['A', 'B'])
        first = acquire(conn, 'R', 'L1', T1, T2)
        again = acquire(conn, 'R', 'L2', T3, T4)             # L1 expired: same target is resumed
        self.assertEqual((again['targetKey'], again['attempt']), (first['targetKey'], 2))
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'A', 'L1', 'proposed', T3)
        commit_item(conn, 'R', 'A', 'L2', 'proposed', T3)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_item').fetchone()[0], 2)
        self.assertEqual(statuses(conn)['A'], 'proposed')

    def test_replayed_page_after_resume_does_not_double_register(self):
        conn = make_run(open_queue(), ['A', 'B'])
        with self.assertRaises(QueueError):
            save_page(conn, 'R', '0', [('0', 'A'), ('1', 'B')], '2', True, T1)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_item').fetchone()[0], 2)


class AI8502(unittest.TestCase):
    def test_reopen_after_interruption_keeps_all_targets_and_cursor(self):
        with TemporaryDirectory() as d:
            path = str(Path(d) / 'q.db')
            conn = open_queue(path)
            create_run(conn, dict(runId='R', projectId='P', snapshotId='S', profileId='default', planId='PL',
                                  planRevision=1, inputDigest='d1', total='4'), T0)
            save_page(conn, 'R', '0', [('0', 'A'), ('1', 'B')], '2', False, T0)
            acquire(conn, 'R', 'L1', T1, T2)
            conn.close()                                     # interruption with a lease still open
            conn = open_queue(path)
            self.assertEqual(sorted(statuses(conn)), ['A', 'B'])
            self.assertEqual(progress(conn, 'R')['enumerated'], '2')
            save_page(conn, 'R', '2', [('2', 'C'), ('3', 'D')], '4', True, T3)
            self.assertEqual(sorted(statuses(conn)), ['A', 'B', 'C', 'D'])
            self.assertEqual(acquire(conn, 'R', 'L2', T3, T4)['targetKey'], 'A')   # expired lease returns A
            conn.close()

    def test_failed_page_write_loses_nothing_and_leaves_no_hole(self):
        conn = open_queue()
        create_run(conn, dict(runId='R', projectId='P', snapshotId='S', profileId='default', planId='PL',
                              planRevision=1, inputDigest='d1', total='2'), T0)
        with self.assertRaises(RuntimeError):
            save_page(conn, 'R', '0', [('0', 'A'), ('1', 'B')], '2', True, T1, fail_after_items=True)
        self.assertEqual(statuses(conn), {})
        self.assertEqual(progress(conn, 'R')['enumerated'], '0')
        self.assertEqual(save_page(conn, 'R', '0', [('0', 'A'), ('1', 'B')], '2', True, T1), 2)


class AI8503(unittest.TestCase):
    def test_candidate_with_known_anchor_is_accepted(self):
        r, (k,) = gen_run()
        r.next_batch()
        r.submit('S1', {k: [candidate(k)]})
        self.assertEqual(r.targets[k]['state'], 'awaiting_independent')

    def test_missing_evidence_is_rejected(self):
        r, (k,) = gen_run(max_attempts=1)
        r.next_batch()
        r.submit('S1', {k: [candidate(k, sourceAnchorRefs=['NOPE'])]})
        self.assertEqual(r.targets[k]['state'], 'blocked')
        self.assertIn('not found', r.targets[k]['reason'])
        self.assertNotIn(k, r.candidates)

    def test_version_mismatch_response_is_rejected(self):
        r, (k,) = gen_run()
        r.next_batch()
        with self.assertRaises(GenerationError):
            r.submit('S0', {k: [candidate(k)]})
        self.assertEqual(r.targets[k]['state'], 'in_flight')
        self.assertNotIn(k, r.candidates)


class AI8504(unittest.TestCase):
    def test_passing_candidate_ends_in_needs_review_not_approved(self):
        r, (k,) = gen_run()
        r.next_batch()
        r.submit('S1', {k: [candidate(k)]})
        r.independent_review(k, 'rev', 'gen', pass_all)
        self.assertEqual(r.targets[k]['state'], 'needs_review')
        counts = r.counts()
        self.assertEqual(counts['humanApproved'], 0)
        self.assertIsNone(counts['obligationsSatisfied'])

    def test_worker_cannot_commit_a_reviewed_state(self):
        conn = make_run(open_queue(), ['A'])
        acquire(conn, 'R', 'L1', T1, T3)
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'A', 'L1', 'reviewed', T2)
        self.assertEqual(statuses(conn)['A'], 'running')


class OrchD01(unittest.TestCase):
    def test_acyclic_dag_is_accepted(self):
        conn = make_run(open_queue(), ['A', 'B', 'C'])
        add_dependency(conn, 'R', 'B', 'A')
        add_dependency(conn, 'R', 'C', 'A')
        add_dependency(conn, 'R', 'C', 'B')
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_dependency').fetchone()[0], 3)

    def test_cycle_and_self_edge_are_rejected_without_storing_an_edge(self):
        conn = make_run(open_queue(), ['A', 'B', 'C'])
        add_dependency(conn, 'R', 'B', 'A')
        add_dependency(conn, 'R', 'C', 'B')
        for edge in (('A', 'C'), ('A', 'A')):
            with self.assertRaises(QueueError):
                add_dependency(conn, 'R', *edge)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_dependency').fetchone()[0], 2)


class OrchD02(unittest.TestCase):
    def test_contract_case_ready_and_blocked_sets(self):
        case = CASES['ORCH-D02']
        conn = make_run(open_queue(), [t['id'] for t in case['input']['tasks']])
        for t in case['input']['tasks']:
            for dep in t.get('dependsOn', []):
                add_dependency(conn, 'R', t['id'], dep)
        work(conn, 'L1', 'blocked')                          # T1 is first in order
        st = statuses(conn)
        self.assertEqual(sorted(k for k, v in st.items() if v == 'blocked'), case['expected']['blocked'])
        ready = acquire(conn, 'R', 'L2', T1, T3)
        self.assertEqual([ready['targetKey']], case['expected']['ready'])

    def test_dependent_of_unfinished_item_is_never_handed_out(self):
        conn = make_run(open_queue(), ['A', 'B'])
        add_dependency(conn, 'R', 'B', 'A')
        acquire(conn, 'R', 'L1', T1, T3)
        self.assertIsNone(acquire(conn, 'R', 'L2', T1, T3))


class OrchD03(unittest.TestCase):
    def test_contract_case_late_lease_response_is_not_committed(self):
        self.assertEqual(CASES['ORCH-D03']['expected'], {'commit': False})
        conn = make_run(open_queue(), ['A'])
        acquire(conn, 'R', 'L1', T1, T2)
        acquire(conn, 'R', 'L2', T3, T4)
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'A', 'L1', 'proposed', T3)
        self.assertEqual(statuses(conn)['A'], 'running')

    def test_current_lease_commits(self):
        conn = make_run(open_queue(), ['A'])
        acquire(conn, 'R', 'L1', T1, T2)
        acquire(conn, 'R', 'L2', T3, T4)
        commit_item(conn, 'R', 'A', 'L2', 'proposed', T3)
        self.assertEqual(statuses(conn)['A'], 'proposed')

    def test_expired_own_lease_is_refused(self):
        conn = make_run(open_queue(), ['A'])
        acquire(conn, 'R', 'L1', T1, T2)
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'A', 'L1', 'proposed', T3)


class OrchD04(unittest.TestCase):
    def test_retries_below_limit_requeue(self):
        r, (k,) = gen_run(max_attempts=3)
        for _ in range(2):
            r.next_batch()
            r.submit('S1', {k: {'error': 'boom'}})
            self.assertEqual(r.targets[k]['state'], 'queued')

    def test_retry_limit_leaves_failed_and_it_is_not_picked_again(self):
        r, (k,) = gen_run(max_attempts=3)
        for _ in range(3):
            r.next_batch()
            r.submit('S1', {k: {'error': 'boom'}})
        self.assertEqual((r.targets[k]['state'], r.targets[k]['attempts']), ('failed', 3))
        self.assertEqual(r.next_batch()['targets'], [])
        self.assertEqual(r.targets[k]['state'], 'failed')


class OrchD05(unittest.TestCase):
    def test_budget_stop_is_partial(self):
        conn = make_run(open_queue(), ['A', 'B', 'C'], budget='2')
        work(conn, 'L1')
        work(conn, 'L2')
        self.assertIsNone(acquire(conn, 'R', 'L3', T1, T3))
        self.assertTrue(progress(conn, 'R')['budgetExhausted'])
        self.assertEqual(finalize(conn, 'R', T2, budget_stopped=True), 'partial')
        self.assertEqual(statuses(conn)['C'], 'queued')       # unprocessed stays visible

    def test_within_budget_completes(self):
        conn = make_run(open_queue(), ['A', 'B'], budget='2')
        work(conn, 'L1')
        work(conn, 'L2')
        self.assertEqual(finalize(conn, 'R', T2), 'completed')

    def test_zero_batch_budget_is_partial(self):
        r, _ = gen_run(2)
        batch = r.next_batch(budget=0)
        self.assertTrue(batch['partial'])
        self.assertEqual(batch['targets'], [])


class OrchD06(unittest.TestCase):
    def test_reviewer_must_differ_from_generator(self):
        r, (k,) = gen_run()
        r.next_batch()
        r.submit('S1', {k: [candidate(k)]})
        with self.assertRaises(GenerationError):
            r.independent_review(k, 'gen', 'gen', pass_all)

    def test_independent_reviewer_passes_with_candidate_content(self):
        r, (k,) = gen_run()
        r.next_batch()
        r.submit('S1', {k: [candidate(k, selfEvaluation='I verified this is correct')]})
        seen = []

        def checker(c):
            seen.append(dict(c))
            return pass_all(c)
        r.independent_review(k, 'rev', 'gen', checker)
        self.assertEqual(r.targets[k]['state'], 'needs_review')
        self.assertEqual(seen[0]['stimulus'], ['push'])

    def test_checker_does_not_receive_generator_self_evaluation(self):
        r, (k,) = gen_run()
        r.next_batch()
        r.submit('S1', {k: [candidate(k, selfEvaluation='I verified this is correct')]})
        seen = []

        def checker(c):
            seen.append(dict(c))
            return pass_all(c)
        r.independent_review(k, 'rev', 'gen', checker)
        self.assertEqual(len(seen), 1)
        self.assertNotIn('selfEvaluation', seen[0])


class OrchD07(unittest.TestCase):
    ITEM = dict(id='D1', question='q', alternatives=['a'], affectedRequirementRefs=['R1'],
                affectedCaseRefs=['C1'], status='open')

    def test_designer_may_decide(self):
        out = transition_decision(self.ITEM, 'decided', actor={'kind': 'designer', 'id': 'u1'})
        self.assertEqual(out['status'], 'decided')

    def test_non_human_actors_are_rejected(self):
        for actor in ({'kind': 'ai', 'id': 'agent-1'}, {'kind': 'system', 'id': 's'}, None):
            with self.assertRaises(ValueError):
                transition_decision(self.ITEM, 'decided', actor=actor)


class OrchD08(unittest.TestCase):
    def test_version_change_makes_old_tasks_stale_and_late_commit_is_refused(self):
        conn = make_run(open_queue(), ['A', 'B'])
        work(conn, 'L1')
        acquire(conn, 'R', 'L2', T1, T3)
        mark_stale(conn, 'R', 'd2', T2)
        self.assertEqual(statuses(conn), {'A': 'stale', 'B': 'stale'})
        with self.assertRaises(QueueError):
            commit_item(conn, 'R', 'B', 'L2', 'proposed', T2)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_item').fetchone()[0], 2)

    def test_same_version_leaves_tasks_untouched(self):
        conn = make_run(open_queue(), ['A'])
        work(conn, 'L1')
        mark_stale(conn, 'R', 'd1', T2)
        self.assertEqual(statuses(conn), {'A': 'proposed'})


if __name__ == '__main__':
    unittest.main()
