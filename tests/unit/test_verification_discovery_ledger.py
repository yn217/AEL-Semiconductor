import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from verification_discovery_ledger import (DiscoveryQueue, LedgerError, VIEWPOINTS, completion_gate, denominators,
                                           rate, review_union, split_range, target_key, viewpoint_assessment)


def key(i, vp='FUNC'):
    return target_key('R1', 'A1', 'P1', vp, f'part{i}', 'rv1')


def q(n=3, **kw):
    d = DiscoveryQueue('scope1', **kw)
    ks = [key(i) for i in range(n)]
    d.register(ks, 'c1')
    return d, ks


class Ledger(unittest.TestCase):
    def test_17_viewpoints_and_key(self):
        self.assertEqual(len(set(VIEWPOINTS)), 17)
        self.assertIn('CDC', VIEWPOINTS)
        self.assertIn('RDC', VIEWPOINTS)
        with self.assertRaises(LedgerError):
            key(0, 'CDC/RDC')
        with self.assertRaises(LedgerError):
            target_key('R1', 'A1', 'P1', 'FUNC', '', 'rv1')

    def test_assessment(self):
        self.assertEqual(viewpoint_assessment(None), 'not_assessed')
        self.assertEqual(viewpoint_assessment('not_applicable', 'no clock'), 'undecided')
        self.assertEqual(viewpoint_assessment('not_applicable', 'no clock', True), 'not_applicable')
        with self.assertRaises(LedgerError):
            viewpoint_assessment('maybe')

    def test_split_range_dedup(self):
        self.assertEqual(split_range(0, 1), [0, 1])
        self.assertEqual(split_range(0, 8), [0, 1, 7, 8])
        self.assertIsNone(split_range(5, 4))

    def test_register_idempotent_with_cursor(self):
        d, ks = q()
        d.register(ks + [key(9)], 'c2')
        self.assertEqual((len(d.targets), d.cursor), (4, 'c2'))
        with self.assertRaises(ValueError):
            d.register(['not json'], 'c3')
        self.assertEqual(d.cursor, 'c2')

    def test_lease_commit_and_stale_lease_quarantined(self):
        d, ks = q(1)
        (k, tok), = d.claim(0, 10, {ks[0]: 'D1'})
        self.assertFalse(d.commit(k, 'wrong', 'D1', ['r'], now=1))
        self.assertFalse(d.commit(k, tok, 'D2', ['r'], now=1))
        self.assertEqual(len(d.quarantine), 2)
        self.assertEqual(d.targets[k]['state'], 'running')
        self.assertTrue(d.commit(k, tok, 'D1', ['r'], now=1))
        self.assertEqual(d.counts()['unprocessed'], 0)

    def test_expired_lease_reclaimed_and_old_response_isolated(self):
        d, ks = q(1)
        (k, tok), = d.claim(0, 5, {ks[0]: 'D'})
        (k, tok2), = d.claim(6, 5, {ks[0]: 'D'})
        self.assertNotEqual(tok, tok2)
        self.assertFalse(d.commit(k, tok, 'D', ['r'], now=7))
        self.assertTrue(d.commit(k, tok2, 'D', ['r'], now=7))

    def test_partial_batch_requeues_unanswered(self):
        d, ks = q(5)
        leased = d.claim(0, 10, {k: 'D' for k in ks})
        self.assertEqual(len(leased), 5)
        for k, t in leased[:3]:
            d.commit(k, t, 'D', ['r'], now=1)
        d.release_unanswered(ks, {k for k, _ in leased[:3]})
        self.assertEqual(d.counts()['byState']['queued'], 2)

    def test_empty_response_keeps_target_and_attempt_limit(self):
        d, ks = q(1)
        for _ in range(3):
            (k, tok), = d.claim(0, 10, {ks[0]: 'D'})
            self.assertFalse(d.commit(k, tok, 'D', [], now=1))
        self.assertEqual(d.targets[k]['state'], 'failed')
        d.resume(k)
        self.assertEqual(d.targets[k]['state'], 'queued')
        self.assertIn('manual resume', d.targets[k]['history'])

    def test_stale_scope_not_carried(self):
        d, ks = q(2)
        d.mark_stale('scope2')
        self.assertEqual(d.claim(0, 5, {k: 'D' for k in ks}), [])

    def test_review_union(self):
        r = review_union({'x': 'no_finding', 'y': 'no_finding'}, {'x': 'finding'})
        self.assertEqual(r['x'], {'status': 'finding', 'needsHumanReview': True})
        self.assertEqual(r['y']['status'], 'not_run')

    def test_denominators_and_rates(self):
        d = denominators(10, 1, 4, 2, None)
        self.assertEqual(d['viewpoint'], 4 * 2 * 17)
        self.assertIsNone(d['target'])
        self.assertIsNone(denominators(1, 0, None, 2, [])['viewpoint'])
        self.assertIsNone(rate(0, 0))
        self.assertEqual(rate(40, 120), 1 / 3)

    def test_completion_gate(self):
        d, ks = q(1)
        kw = dict(assessments=['applicable'], unreviewed_targets=0, source_blocked=0, source_unclassified=0,
                  scope_fixed=True)
        g = completion_gate(queue_counts=d.counts(), **kw)
        self.assertFalse(g['complete'])
        (k, tok), = d.claim(0, 5, {ks[0]: 'D'})
        d.commit(k, tok, 'D', ['r'], now=1)
        self.assertTrue(completion_gate(queue_counts=d.counts(), **kw)['complete'])
        self.assertFalse(completion_gate(queue_counts=d.counts(), **{**kw, 'assessments': ['undecided']})['complete'])
        self.assertFalse(completion_gate(queue_counts=d.counts(), **{**kw, 'source_blocked': 1})['complete'])
        d.stop_for_budget()
        self.assertFalse(completion_gate(queue_counts=d.counts(), **kw)['complete'])


if __name__ == '__main__':
    unittest.main()
