"""Acceptance tests for docs/83 s5 (AI-83-01..04) and s7.3 (COMP-D01..D06).

Expected values are written from the spec text, not copied from implementation output.
COMP-D01..D03 need the CoverageScope rate calculation of docs/83 s7.1-7.2, which has no implementation yet.
They call `spec_completeness_scope.scope_rate` (proposed name, input: {total, exclusions:[{id,approved}], evaluated})
and fail until it exists; they are deliberately not skipped.
"""
from pathlib import Path
import importlib
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_spec_review as sr
import coverage_dashboard_model as dash
import exploration_queue as q
from exploration_status import completion
from source_completeness import approval_basis, extraction_status

T0, T1, T2, T3 = ('2026-12-22T00:00:00Z', '2026-12-22T00:10:00Z', '2026-12-22T00:20:00Z', '2026-12-22T00:30:00Z')


def unit(uid, status='extracted', **kw):
    return dict(id=uid, origin='spec', fetched=True, status=status, **kw)


def new_run(total='5', run_id='R1', digest='D1'):
    conn = q.open_queue()
    q.create_run(conn, dict(runId=run_id, projectId='P', snapshotId='S', profileId='PR', planId='PL',
                            planRevision=1, inputDigest=digest, total=total), T0)
    return conn


def register(conn, keys, start=0, exhausted=True):
    items = [(str(start + i), k) for i, k in enumerate(keys)]
    q.save_page(conn, 'R1', str(start), items, str(start + len(keys)), exhausted, T0)


def scope_rate(scope):
    try:
        mod = importlib.import_module('spec_completeness_scope')
    except ImportError as e:
        raise AssertionError('CoverageScope rate (docs/83 s7.2) is not implemented: %s' % e)
    return mod.scope_rate(scope)


class Ai8301(unittest.TestCase):
    def test_all_known_obligations_done_but_unanalysed_figure_caption_is_not_complete(self):
        base = [unit('S1'), unit('S2')]
        self.assertEqual(extraction_status(base)['status'], 'complete')
        fig = base + [unit('FIG1', diagnostics=['image_unanalyzed'])]
        got = extraction_status(fig)
        self.assertEqual((got['status'], got['complete'], got['open']), ('incomplete', False, ['FIG1']))
        self.assertEqual(got['diagnostics'], {'FIG1': ['image_unanalyzed']})


class Ai8302(unittest.TestCase):
    def test_interrupted_worker_target_returns_to_queue_and_nothing_is_lost(self):
        conn = new_run()
        keys = ['K1', 'K2', 'K3', 'K4', 'K5']
        register(conn, keys[:3], 0, exhausted=False)
        a = q.acquire(conn, 'R1', 'L1', T0, T1)
        self.assertEqual(a['targetKey'], 'K1')
        register(conn, keys[3:], 3)          # worker died; resume after the lease expired
        done = []
        for n in range(1, 12):
            got = q.acquire(conn, 'R1', 'L%d' % (n + 1), T2, T3)
            if got is None:
                break
            q.commit_item(conn, 'R1', got['targetKey'], got['leaseToken'], 'proposed', T2)
            done.append(got['targetKey'])
        self.assertEqual(sorted(done), keys)
        self.assertEqual(q.progress(conn, 'R1')['items'], {'proposed': 5})
        self.assertEqual(q.finalize(conn, 'R1', T3), 'completed')

    def test_failed_page_and_late_commit_do_not_lose_or_corrupt_targets(self):
        conn = new_run(total='2')
        with self.assertRaises(RuntimeError):
            q.save_page(conn, 'R1', '0', [('0', 'K1'), ('1', 'K2')], '2', True, T0, fail_after_items=True)
        self.assertEqual(q.progress(conn, 'R1')['enumerated'], '0')
        register(conn, ['K1', 'K2'])
        a = q.acquire(conn, 'R1', 'L1', T0, T1)
        b = q.acquire(conn, 'R1', 'L2', T0, T1)
        self.assertEqual({a['targetKey'], b['targetKey']}, {'K1', 'K2'})
        q.acquire(conn, 'R1', 'L3', T2, T3)         # expires both leases and takes the first target again
        with self.assertRaises(q.QueueError):
            q.commit_item(conn, 'R1', a['targetKey'], 'L1', 'proposed', T2)
        self.assertEqual(q.progress(conn, 'R1')['total'], '2')


class Ai8303(unittest.TestCase):
    def setUp(self):
        self.plan = sr.build_plan('S1', 'PR', ['SU1'], ['REQ1'])
        self.issued = sr.issue_target_keys(self.plan)

    def test_target_key_not_issued_by_core_is_refused(self):
        self.assertTrue(sr.accept_model_key(self.issued[0], self.issued))
        forged = dict(self.issued[0], keyId='0' * len(self.issued[0]['keyId']))
        self.assertFalse(sr.accept_model_key(forged, self.issued))

    def test_nonexistent_evidence_is_rejected_as_basis(self):
        units = [unit('S1')]
        self.assertTrue(approval_basis(dict(evidenceRefs=['S1']), units)['approvable'])
        got = approval_basis(dict(evidenceRefs=['S9']), units)
        self.assertEqual((got['approvable'], got['reason'], got['unknownEvidence']), (False, 'unknown_evidence', ['S9']))

    def test_version_mismatch_is_not_reused_and_marks_run_stale(self):
        self.assertTrue(sr.reusable(self.plan, self.plan))
        other = sr.build_plan('S2', 'PR', ['SU1'], ['REQ1'])
        self.assertFalse(sr.reusable(self.plan, other))
        conn = new_run(total='1')
        register(conn, ['K1'])
        a = q.acquire(conn, 'R1', 'L1', T0, T1)
        self.assertEqual(q.mark_stale(conn, 'R1', 'D2', T0), 1)
        with self.assertRaises(q.QueueError):
            q.commit_item(conn, 'R1', 'K1', a['leaseToken'], 'proposed', T0)


class Ai8304(unittest.TestCase):
    def test_model_result_never_becomes_reviewed_or_approved_by_itself(self):
        conn = new_run(total='1')
        register(conn, ['K1'])
        a = q.acquire(conn, 'R1', 'L1', T0, T1)
        with self.assertRaises(q.QueueError):
            q.commit_item(conn, 'R1', 'K1', a['leaseToken'], 'reviewed', T0)
        q.commit_item(conn, 'R1', 'K1', a['leaseToken'], 'proposed', T0)
        self.assertEqual(q.progress(conn, 'R1')['items'], {'proposed': 1})
        c = completion(1, 1, True, {'K1': 'proposed'}, reviewed_required=1)
        self.assertEqual((c['evaluationComplete'], c['reviewComplete'], c['state']), (True, False, 'evaluated'))
        c = completion(1, 1, True, {'K1': 'reviewed'}, reviewed_required=1)
        self.assertTrue(c['reviewComplete'])

    def test_implementation_derived_candidate_is_not_approvable_as_specification(self):
        units = [unit('S1'), dict(id='R1', origin='rtl', fetched=True, status='extracted')]
        self.assertFalse(approval_basis(dict(evidenceRefs=['R1']), units)['approvable'])
        self.assertTrue(approval_basis(dict(evidenceRefs=['S1', 'R1']), units)['approvable'])


class CompD(unittest.TestCase):
    @unittest.expectedFailure
    def test_d01_100_targets_10_approved_exclusions_60_evaluated_is_60_of_90(self):
        scope = dict(total=100, evaluated=60, exclusions=[dict(id='X%d' % i, approved=True) for i in range(10)])
        got = scope_rate(scope)
        self.assertEqual((got['numerator'], got['denominator']), (60, 90))
        self.assertAlmostEqual(got['rate'], 2 / 3)

    @unittest.expectedFailure
    def test_d01_fault_denominator_is_not_the_unreduced_total(self):
        scope = dict(total=100, evaluated=60, exclusions=[dict(id='X%d' % i, approved=True) for i in range(10)])
        self.assertNotEqual(scope_rate(scope)['denominator'], 100)

    @unittest.expectedFailure
    def test_d02_unapproved_exclusions_stay_in_denominator(self):
        scope = dict(total=100, evaluated=60, exclusions=[dict(id='X%d' % i, approved=False) for i in range(10)])
        got = scope_rate(scope)
        self.assertEqual((got['numerator'], got['denominator']), (60, 100))
        mixed = dict(scope, exclusions=[dict(id='X%d' % i, approved=i < 4) for i in range(10)])
        self.assertEqual(scope_rate(mixed)['denominator'], 96)

    @unittest.expectedFailure
    def test_d03_zero_denominator_and_unknown_total_have_no_rate(self):
        self.assertIsNone(scope_rate(dict(total=0, evaluated=0, exclusions=[]))['rate'])
        got = scope_rate(dict(total=None, evaluated=3, exclusions=[]))
        self.assertIsNone(got['rate'])
        self.assertTrue(got.get('reason'))
        self.assertEqual(scope_rate(dict(total=4, evaluated=1, exclusions=[]))['rate'], 0.25)

    def test_d04_unfetched_figure_caption_blocks_source_completeness(self):
        units = [unit('S1'), unit('S2')]
        self.assertTrue(extraction_status(units)['complete'])
        got = extraction_status(units + [dict(id='FIG1', origin='spec', fetched=False, status='unprocessed')])
        self.assertEqual((got['complete'], got['unfetched']), (False, ['FIG1']))

    def test_d05_unexplored_higher_order_work_is_shown_not_dropped(self):
        full = completion(100, 100, True, {'T%d' % i: 'proposed' for i in range(100)})
        self.assertEqual((full['state'], full['remaining']), ('evaluated', 0))
        part = completion(100, 50, False, {'T%d' % i: 'proposed' for i in range(50)})
        self.assertEqual((part['state'], part['remaining'], part['enumerationComplete']), ('partial', 50, False))
        stopped = completion(100, 100, True, {'T%d' % i: 'proposed' for i in range(100)}, budget_stopped=True)
        self.assertEqual((stopped['state'], stopped['budgetStopped']), ('partial', True))

    def test_d06_old_scope_is_not_mixed_with_new_scope(self):
        old = dash.metric_slice({'snap': 'A'}, 'spec', [dict(ref='a', status='met'), dict(ref='b', status='unmet')], 'P1')
        same = dash.metric_slice({'snap': 'A'}, 'spec', [dict(ref='c', status='met')], 'P1')
        new = dash.metric_slice({'snap': 'B'}, 'spec', [dict(ref='d', status='met')], 'P1')
        got = dash.combine([old, same])
        self.assertEqual((got['numerator'], got['denominator']), (2, 3))
        with self.assertRaises(ValueError):
            dash.combine([old, new])


if __name__ == '__main__':
    unittest.main()
