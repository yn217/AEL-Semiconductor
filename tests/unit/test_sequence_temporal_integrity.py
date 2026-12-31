import unittest

import sequence_plan as plan
import sequence_workbench as workbench
from sequence_exploration import compare_cycles, perspective_ledger


class TemporalIntegrityTests(unittest.TestCase):
    def test_interval_without_clock_does_not_assign_local_cycle(self):
        p = plan.Plan({'a': {}, 'b': {}}, dict(mode='INTERVAL_BOUNDARY', events=['a', 'b'], low=1, high=2))
        result = p.at(0)
        self.assertTrue(result['details']['crossDomainUnknown'])
        self.assertEqual([e['cycle'] for e in result['events']], [None, None])

    def test_perspectives_preserve_unassessed_and_require_exclusion_evidence(self):
        declarations = [dict(id='SEQ-008', revision=1, applicability='APPLICABLE', reason='reset stage',
                             evidenceRefs=['E'], generationMode='EVENT_INSERTION')]
        rows = perspective_ledger(declarations, {'E'}, 'EVENT_INSERTION')
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows[7]['applicability'], 'APPLICABLE')
        self.assertEqual(rows[9]['applicability'], 'UNASSESSED')
        with self.assertRaises(ValueError):
            perspective_ledger([dict(id='SEQ-010', revision=1, applicability='NOT_APPLICABLE',
                                     reason='not used', evidenceRefs=[])], {'E'}, 'BASELINE')

    def test_insertion_is_time_ordered_and_keeps_stage_identity(self):
        events = {k: dict(clockDomain='A') for k in ('request', 'transfer', 'done', 'reset')}
        p = plan.Plan(events, dict(mode='EVENT_INSERTION', events=['request', 'transfer', 'done'],
                                   insertEvents=['reset'], stageIndices=[1]))
        before = p.at(0)['events']
        self.assertEqual([(e['kind'], e['cycle']) for e in before],
                         [('request', 0), ('reset', 0), ('transfer', 1), ('done', 2)])
        reset = next(e for e in before if e['kind'] == 'reset')
        transfer = next(e for e in before if e['kind'] == 'transfer')
        self.assertEqual(reset['relativeToEventId'], transfer['eventId'])
        self.assertEqual(len({e['eventId'] for e in before}), 4)
        self.assertEqual([e['kind'] for e in p.at(1)['events'] if e['cycle'] == 1], ['transfer', 'reset'])

    def test_transaction_context_is_preserved_without_claiming_cycle_order(self):
        events = {'start': dict(clockDomain='A'), 'end': dict(clockDomain='B')}
        p = plan.Plan(events, dict(mode='INTERLEAVING', transactions=[
            dict(id='T1', events=['start', 'end'], resource='R', address=4, bank=0),
            dict(id='T2', events=['start', 'end'], resource='R', address=8, bank=1)]))
        self.assertEqual(p.count, 6)
        trace = p.at(2)
        self.assertEqual(trace['details']['orderBasis'], 'LOGICAL_INTERLEAVING')
        for event in trace['events']:
            self.assertIsNone(event['cycle'])
            self.assertEqual(event['address'], 4 if event['transactionId'] == 'T1' else 8)
        self.assertEqual(compare_cycles(trace['events'][0], trace['events'][1]), 'unknown')

    def test_response_absence_and_inferred_order_are_not_proven(self):
        seq = dict(events=[dict(kind='request', clockDomain='A', cycle=0)])
        constraints = [dict(id='C', firstKind='request', secondKind='response', relation='BEFORE',
                            role='RESPONSE', origin='EXPLICIT', evidenceRefs=['E']),
                       dict(id='I', firstKind='request', secondKind='response', relation='BEFORE',
                            role='STIMULUS', origin='INFERRED', evidenceRefs=['E'])]
        checks = workbench.evaluate(seq, dict(observations={}, rules=[], orderingConstraints=constraints))['orderingChecks']
        self.assertEqual([c['status'] for c in checks], ['UNKNOWN', 'UNKNOWN'])
        self.assertTrue(checks[0]['missingResponseCandidate'])

    def test_explicit_response_and_stimulus_violations_are_separate(self):
        seq = dict(events=[dict(kind='A', clockDomain='clk', cycle=2), dict(kind='B', clockDomain='clk', cycle=1)])
        constraints = [dict(id=role, firstKind='A', secondKind='B', relation='BEFORE', role=role,
                            origin='EXPLICIT', evidenceRefs=['E']) for role in ('STIMULUS', 'RESPONSE')]
        checks = workbench.evaluate(seq, dict(observations={}, rules=[], orderingConstraints=constraints))['orderingChecks']
        self.assertEqual([c['violationKind'] for c in checks], ['STIMULUS_CONSTRAINT', 'RESPONSE_CONSTRAINT'])


if __name__ == '__main__':
    unittest.main()
