"""EXT-113 lifecycle ledger on a fixed synthetic fixture (synthetic, not real RTL)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import transaction_lifecycle as tl


def ev(i, kind, n=1, order=None, epoch=0, **kw):
    key = dict(instanceRef='I1', channel='aw', identityScope='ID7', epoch=epoch, acceptOrdinal=n)
    e = dict(id=i, kind=kind, origin='observed', key=key, **kw)
    if order is not None:
        e['order'] = order
    return e


def codes(result, n=0):
    return [(f['obligationRef'], f['status']) for f in result['transactions'][n]['findings']]


class Normal(unittest.TestCase):
    def test_accept_terminal_release_are_separate_events(self):
        r = tl.evaluate([ev('a', 'accept', order=1), ev('c', 'complete', order=2, terminalKind='success'),
                         ev('r', 'release', order=3)])
        t = r['transactions'][0]
        self.assertEqual((t['state'], t['released'], t['findings']), ('success', True, []))
        self.assertEqual(t['events'], ['a', 'c', 'r'])

    def test_request_is_not_accept(self):
        q = ev('q', 'request', order=1)
        q['key']['acceptOrdinal'] = None
        r = tl.evaluate([q])
        self.assertEqual(r['transactions'][0]['state'], 'pre_accept')
        self.assertEqual(r['counts']['accepted'], 0)

    def test_cancel_is_aborted_terminal_not_release(self):
        r = tl.evaluate([ev('a', 'accept', order=1), ev('x', 'abort', order=2, terminalKind='aborted')])
        self.assertEqual(r['transactions'][0]['state'], 'aborted')
        self.assertEqual(codes(r), [('release', 'pending')])

    def test_same_external_id_different_transactions_not_merged(self):
        r = tl.evaluate([ev('a1', 'accept', 1, 1), ev('c1', 'complete', 1, 2, terminalKind='success'),
                         ev('a2', 'accept', 2, 3), ev('x2', 'abort', 2, 4, terminalKind='aborted'),
                         ev('a3', 'accept', 1, 1, epoch=1)])
        self.assertEqual([t['state'] for t in r['transactions']], ['success', 'aborted', 'accepted'])
        self.assertEqual(r['counts'], dict(pending=1, success=1, aborted=1, error=0, accepted=3, invariant=True))


class Abnormal(unittest.TestCase):
    def test_release_before_terminal_by_order(self):
        r = tl.evaluate([ev('a', 'accept', order=1), ev('r', 'release', order=2),
                         ev('c', 'complete', order=3, terminalKind='success')])
        self.assertIn(('release_before_terminal', 'fail'), codes(r))

    def test_release_without_terminal(self):
        r = tl.evaluate([ev('a', 'accept', order=1), ev('r', 'release', order=2)])
        self.assertIn(('release_before_terminal', 'fail'), codes(r))

    def test_missing_order_is_unknown_not_input_order(self):
        r = tl.evaluate([ev('a', 'accept'), ev('c', 'complete', terminalKind='success'), ev('r', 'release')])
        self.assertIn(('release_before_terminal', 'unknown'), codes(r))
        self.assertIn(('event_before_accept', 'unknown'), codes(r))

    def test_response_without_accept(self):
        r = tl.evaluate([ev('p', 'response', order=1)])
        self.assertIn(('event_without_accept', 'fail'), codes(r))
        self.assertEqual(r['counts']['accepted'], 0)

    def test_duplicates(self):
        r = tl.evaluate([ev('a', 'accept', order=1), ev('a2', 'accept', order=2),
                         ev('c', 'complete', order=3, terminalKind='success'),
                         ev('x', 'abort', order=4, terminalKind='aborted'),
                         ev('r', 'release', order=5), ev('r2', 'release', order=6)])
        for item in [('duplicate_accept', 'fail'), ('duplicate_terminal', 'fail'), ('duplicate_release', 'fail')]:
            self.assertIn(item, codes(r))

    def test_pending_when_trace_ends(self):
        r = tl.evaluate([ev('a', 'accept', order=1)])
        self.assertEqual(codes(r), [('termination', 'pending')])

    def test_invalid_events_reported_and_excluded(self):
        r = tl.evaluate([ev('b', 'grant'), ev('c', 'complete', order=1), 'x', ev('e', 'accept', order=True)])
        self.assertEqual(r['transactions'], [])
        self.assertEqual(r['invalidEvents'][0]['codes'], ['kind_unknown'])
        self.assertIn('terminalKind_invalid', r['invalidEvents'][1]['codes'])
        self.assertEqual(r['invalidEvents'][2]['codes'], ['event_not_object'])
        self.assertIn('order_not_nonnegative_integer', r['invalidEvents'][3]['codes'])

    def test_event_ordered_before_accept(self):
        r = tl.evaluate([ev('p', 'start', order=1), ev('a', 'accept', order=2)])
        self.assertIn(('event_before_accept', 'fail'), codes(r))

    def test_same_event_id_in_two_transactions_is_rejected_not_mixed(self):
        r = tl.evaluate([ev('x', 'accept', n=1, order=1), ev('x', 'complete', n=2, order=2, terminalKind='success')])
        self.assertEqual(r['transactions'], [])
        self.assertEqual([i['codes'] for i in r['invalidEvents']], [['duplicate_event_id'], ['duplicate_event_id']])

    def test_unaccepted_requests_with_same_key_are_not_merged(self):
        q1, q2 = ev('q1', 'request', order=1), ev('q2', 'request', order=2)
        q1['key']['acceptOrdinal'] = q2['key']['acceptOrdinal'] = None
        r = tl.evaluate([q1, q2])
        self.assertEqual([t['events'] for t in r['transactions']], [['q1'], ['q2']])
        for t in r['transactions']:
            self.assertEqual(t['state'], 'pre_accept')
            self.assertIn(('request_identity', 'unknown'), codes(r, r['transactions'].index(t)))

    def test_tied_order_is_unknown_not_fail(self):
        r = tl.evaluate([ev('a', 'accept', order=1), ev('c', 'complete', order=2, terminalKind='success'),
                         ev('r', 'release', order=2)])
        self.assertIn(('release_before_terminal', 'unknown'), codes(r))
        self.assertNotIn(('release_before_terminal', 'fail'), codes(r))


if __name__ == '__main__':
    unittest.main()
