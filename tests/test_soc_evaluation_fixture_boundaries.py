import tests  # checkout bootstrap
import copy
import unittest

from sael.verification import soc_evaluation_fixture as fixture


def queue_oracle():
    return dict(id='Q', targetRefs=['u_cdc'], initialState=dict(model='queue', depth=1),
                stimuli=[dict(op='push', item='a'), dict(op='push', item='b'), dict(op='pop'), dict(op='pop')],
                expectedObservations=['ok', 'overflow', 'ok:a', 'underflow'],
                allowedOutcomes=['ok', 'overflow', 'underflow'],
                sourceAnchors=[dict(file='spec.md', anchor='queue')], reviewRefs=[])


class OracleBoundaryTests(unittest.TestCase):
    def test_queue_observations_are_independent_of_rtl(self):
        result = fixture.run_oracle(queue_oracle())
        self.assertEqual(result['status'], 'match')
        self.assertEqual(result['observations'], ['ok', 'overflow', 'ok:a', 'underflow'])
        self.assertEqual(fixture.run_oracle(queue_oracle(), kind='trace_span')['status'], 'unknown')

    def test_bad_initial_state_and_stimuli_are_unknown(self):
        for patch in (dict(initialState=None), dict(initialState=dict(model='queue', depth=0)),
                      dict(initialState=dict(model='queue', depth=1, items=['hidden'])),
                      dict(stimuli=[dict(op='push', repeat=-1)]), dict(stimuli=[None]),
                      dict(stimuli=[dict(op='push')]),
                      dict(allowedOutcomes=[{}]), dict(expectedObservations=[None])):
            with self.subTest(patch=patch):
                self.assertEqual(fixture.run_oracle(dict(queue_oracle(), **patch))['status'], 'unknown')

    def test_credit_cannot_be_created_by_negative_counts(self):
        ledger = fixture.CreditLedger(2)
        ledger.consume()
        for op in (ledger.consume, ledger.release):
            for n in (-1, 0, True, 1.5):
                with self.subTest(op=op, n=n), self.assertRaises(ValueError):
                    op(n)
        self.assertEqual(ledger.leaked(), 1)
        self.assertEqual(ledger.release(2), 'over_release')

    def test_waiter_capacity_is_explicit_and_invalid_capacity_is_unknown(self):
        with self.assertRaises(ValueError):
            fixture.MshrWaiterTable(1, max_waiters=0)
        table = fixture.MshrWaiterTable(1, max_waiters=1)
        self.assertEqual(table.miss('A', 'r1'), 'allocated')
        self.assertEqual(table.miss('A', 'r2'), 'stall')
        self.assertEqual(table.miss('B', 'r3'), 'full')
        self.assertEqual(table.fill('A'), ['r1'])
        oracle = copy.deepcopy(queue_oracle())
        oracle['initialState'] = dict(model='mshr', entries=1, maxWaiters=0)
        self.assertEqual(fixture.run_oracle(oracle)['reason'], 'invalid_initial_state')

    def test_transaction_ids_have_independent_order(self):
        table = fixture.TransactionTable()
        table.request('a', '1'); table.request('a', '2'); table.request('b', '3')
        self.assertEqual(table.respond('a', '2'), 'order_violation')
        self.assertEqual(table.respond('b', '3'), 'ok')
        self.assertEqual(table.respond('a', '1'), 'ok')
        self.assertEqual(table.outstanding(), 1)


if __name__ == '__main__':
    unittest.main()
