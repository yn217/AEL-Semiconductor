from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from formal_report import normalize_report

CX = dict(steps=[dict(step=0, domain='clk', signals=[dict(symbol='a', value=1)]),
                 dict(step=1, signals=[dict(symbol='b', value=0)]), 'bad', dict(step=-1, signals=[])],
          initialState='reset', violatedProperty='P1')


def one(entry):
    return normalize_report(dict(kind='formal', snapshotId='S', profileId='d', results=[entry]), 'S', 'd')['results'][0]


class CounterexampleTests(unittest.TestCase):
    def base(self, **kw):
        return dict(dict(taskRef='T', propertyRef='P1', toolStatus='fail', provenance='tool',
                         assumptions=[dict(id='A1', satisfiable=True)]), **kw)

    def test_fields_are_kept_and_origin_is_formal(self):
        cx = one(self.base(counterexample=CX))['counterexample']
        self.assertEqual(cx['origin'], 'formal')
        self.assertEqual(cx['steps'][0], dict(step=0, domain='clk', signals=[dict(symbol='a', value=1)]))
        self.assertEqual((cx['initialState'], cx['assumptionRefs'], cx['violatedProperty']), ('reset', ['A1'], 'P1'))
        self.assertEqual((cx['rejectedSteps'], cx['domains'], cx['domainMissing']), (2, ['clk'], True))
        self.assertEqual(cx['unknown'], [])

    def test_missing_parts_are_unknown_not_guessed(self):
        cx = one(self.base(counterexample={}, assumptions=None))['counterexample']
        self.assertEqual(sorted(cx['unknown']), ['assumptionRefs', 'initialState', 'steps'])
        self.assertEqual(cx['violatedProperty'], 'P1')

    def test_zero_value_is_kept(self):
        cx = one(self.base(counterexample=CX))['counterexample']
        self.assertEqual(cx['steps'][1]['signals'][0]['value'], 0)

    def test_conflicting_trace_is_visible_and_not_counted(self):
        trace = dict(violatedProperty='OTHER', steps=[
            dict(step=1, domain='clk', signals=[dict(symbol='a', value=0), dict(symbol='a', value=1)]),
            dict(step=1, domain='clk', signals=[dict(symbol='b', value=0)])])
        result = one(self.base(counterexample=trace))
        self.assertFalse(result['countable'])
        self.assertEqual(result['counterexample']['integrityIssues'],
                         ['duplicate_signal', 'duplicate_step_domain', 'violated_property_mismatch'])
        self.assertIn('counterexample_integrity_unconfirmed', result['diagnostics'])

    def test_out_of_scope_listed(self):
        got = one(dict(self.base(), toolStatus='bounded_pass', depth=8, blackboxes=['u_mem'], coverReached=False))
        self.assertEqual([i['kind'] for i in got['outOfScope']], ['blackbox', 'beyond_depth', 'antecedent_not_reached'])
        self.assertEqual(one(dict(self.base(), toolStatus='timeout'))['outOfScope'], [dict(kind='undecided', ref='timeout')])
        self.assertEqual(one(dict(self.base(), toolStatus='proven', coverReached=True))['outOfScope'], [])

    def test_other_snapshot_refused(self):
        with self.assertRaises(ValueError):
            normalize_report(dict(kind='formal', snapshotId='X', profileId='d', results=[]), 'S', 'd')


if __name__ == '__main__':
    unittest.main()
