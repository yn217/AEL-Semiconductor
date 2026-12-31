"""EXT-135 scoped synthetic lifecycle and termination controls."""
import unittest

from sael.review.transaction_drain_audit import audit_drain

CONTRACT = dict(scopeDigest='S', instanceRef='I', channel='C', epoch=0,
    sourceAnchorRefs=['REQ'], requiredAtTermination=True, releaseRequired=True,
    requiredTargets=['outstanding', 'transaction_release'], compareExpectedAccepts=False)
WINDOW = dict(initiallyEmpty=True, observationComplete=True, admissionStopped=True,
              stopOrder=10, terminationObserved=True)


def event(kind, ordinal=1, order=1, origin='observed', disposition=None):
    item = dict(id=f'{kind}-{ordinal}', kind=kind, origin=origin, order=order,
                key=dict(instanceRef='I', channel='C', identityScope='7', epoch=0, acceptOrdinal=ordinal))
    if kind in ('complete', 'abort'):
        item['terminalKind'] = 'aborted' if kind == 'abort' else 'success'
    if disposition:
        item['terminationDisposition'] = disposition
    return item


class DrainAuditTest(unittest.TestCase):
    def audit(self, events, **kw):
        return audit_drain(events, contract=kw.get('contract', CONTRACT),
            window=kw.get('window', WINDOW), test_status='success')

    def test_complete_and_release(self):
        result = self.audit([event('accept'), event('complete', order=2), event('release', order=3)])
        self.assertEqual(result['status'], 'quiescent_scoped')
        self.assertEqual(result['observedCounts']['success'], 1)

    def test_unaccepted_completion_cannot_be_hidden_by_drained_transaction(self):
        result = self.audit([event('accept'), event('complete', order=2),
                             event('release', order=3), event('complete', ordinal=2, order=4)])
        self.assertEqual(result['status'], 'fail')
        self.assertIn('event_without_accept', [f.get('obligationRef') for f in result['violations']])

    def test_successful_test_cannot_hide_pending_or_cancelled(self):
        pending = self.audit([event('accept')])
        self.assertEqual(pending['status'], 'fail')
        self.assertEqual(len(pending['pending']), 1)
        cancelled = self.audit([event('accept'), event('abort', order=2, disposition='cancelled'),
                                event('release', order=3)])
        self.assertEqual((cancelled['status'], len(cancelled['cancelled']), len(cancelled['pending'])),
                         ('aborted', 1, 0))
        self.assertEqual(cancelled['aborted'], [])

    def test_unreleased_and_unbounded_wait_are_distinct(self):
        events = [event('accept'), event('complete', order=2)]
        self.assertEqual(self.audit(events)['status'], 'fail')
        contract = dict(CONTRACT, requiredAtTermination=False)
        self.assertEqual(self.audit(events, contract=contract)['status'], 'pending')
        contract['deadlineRef'] = 'D'
        window = dict(WINDOW, deadlineReached=True)
        self.assertEqual(self.audit(events, contract=contract, window=window)['status'], 'fail')

    def test_missing_observations_and_expected_events_do_not_pass(self):
        result = self.audit([event('accept', origin='expected')],
            contract=dict(CONTRACT, compareExpectedAccepts=True),
            window=dict(WINDOW, observationComplete=False))
        self.assertEqual(result['status'], 'unknown')
        self.assertEqual(result['observedCounts']['accepted'], 0)
        self.assertEqual(result['expectedCounts']['accepted'], 1)
        result = self.audit([event('accept')], window=dict(WINDOW, observationComplete=False))
        self.assertEqual(result['status'], 'unknown')

    def test_unsupported_targets_and_late_accept(self):
        self.assertEqual(self.audit([], contract=dict(CONTRACT, requiredTargets=['credit_debt']))['status'], 'unknown')
        result = self.audit([event('accept', order=11)])
        self.assertIn('admission_after_stop', [f.get('kind') for f in result['violations']])
        self.assertEqual(result['status'], 'fail')
