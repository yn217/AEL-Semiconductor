"""EXT-113 lifecycle markers in interaction_cases (synthetic fixture, candidate only)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interaction_cases import lifecycle_markers


def ev(i, kind, n=1, order=None, ident='ID7', **kw):
    key = dict(instanceRef='I1', channel='aw', identityScope=ident, epoch=0, acceptOrdinal=n)
    e = dict(id=i, kind=kind, origin='observed', key=key, **kw)
    if order is not None:
        e['order'] = order
    return e


class Markers(unittest.TestCase):
    def test_four_kinds_are_separate_markers(self):
        q = ev('q', 'request', n=None, order=1)
        r = lifecycle_markers([q, ev('a', 'accept', order=2), ev('c', 'complete', order=3, terminalKind='success'),
                               ev('r', 'release', order=4)])
        by_kind = {m['kind']: m['eventId'] for t in r['transactions'] for m in t['markers']}
        self.assertEqual(by_kind, {'request': 'q', 'accept': 'a', 'release': 'r'})
        self.assertEqual(len(r['transactions']), 2)  # un-accepted request is its own transaction
        self.assertTrue(r['candidate'] and not r['behaviorVerified'])

    def test_abort_marker_is_not_release(self):
        r = lifecycle_markers([ev('a', 'accept', order=1), ev('x', 'abort', order=2, terminalKind='aborted')])
        t = r['transactions'][0]
        self.assertEqual([m['kind'] for m in t['markers']], ['accept', 'abort'])
        self.assertEqual(t['state'], 'aborted')

    def test_same_external_id_different_transactions_not_merged(self):
        r = lifecycle_markers([ev('a1', 'accept', n=1, order=1), ev('a2', 'accept', n=2, order=1)])
        self.assertEqual(len(r['transactions']), 2)
        self.assertTrue(all(len(t['markers']) == 1 for t in r['transactions']))

    def test_missing_order_is_unknown_and_other_kinds_not_markers(self):
        r = lifecycle_markers([ev('a', 'accept'), ev('s', 'start')])
        t = r['transactions'][0]
        self.assertEqual(t['markers'][0]['orderKnown'], False)
        self.assertEqual(t['otherEventIds'], ['s'])

    def test_invalid_event_reported_not_shown(self):
        bad = ev('b', 'bogus', order=1)
        r = lifecycle_markers([bad, ev('a', 'accept', order=1)])
        self.assertEqual(r['invalidEvents'][0]['eventRef'], 'b')
        self.assertEqual([m['eventId'] for t in r['transactions'] for m in t['markers']], ['a'])

    def test_release_without_terminal_surfaces_finding(self):
        r = lifecycle_markers([ev('a', 'accept', order=1), ev('r', 'release', order=2)])
        self.assertIn('release_before_terminal', [f['obligationRef'] for f in r['transactions'][0]['findings']])

    def test_empty(self):
        self.assertEqual(lifecycle_markers([])['transactions'], [])


if __name__ == '__main__':
    unittest.main()
