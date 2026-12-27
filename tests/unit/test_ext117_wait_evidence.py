"""EXT-117 synthetic structural evidence, independent of RTL and simulation."""
from copy import deepcopy
import unittest

from sael.analysis.wait_cycles import analyze


class WaitEvidenceTest(unittest.TestCase):
    def model(self):
        return dict(scopeRef='scope', scopeDigest='v1', assumptionRefs=['A1'],
            nodes=[dict(id=n, kind='transaction') for n in ('A', 'B', 'C', 'R')],
            clauses=[
                dict(id='W1', waiterRef='A', alternatives=[['C', 'R'], ['B']],
                     sourceRefs=['S1'], guardRef='G1', eventRef='E1', certainty='candidate'),
                dict(id='W2', waiterRef='C', alternatives=[['B']], sourceRefs=['S2']),
                dict(id='W3', waiterRef='B', alternatives=[['A']], sourceRefs=['S3'])])

    def test_witness_is_real_directed_path_with_source_and_guard(self):
        model = self.model()
        before = deepcopy(model)
        result = analyze(model)
        finding = result['findings'][0]
        witness = finding['cycleWitness']
        self.assertEqual(witness['nodeRefs'][0], witness['nodeRefs'][-1])
        for edge, a, b in zip(witness['edges'], witness['nodeRefs'], witness['nodeRefs'][1:]):
            self.assertEqual((edge['waiterRef'], edge['targetRef']), (a, b))
            for ref in edge['waitClauseRefs']:
                clause = next(c for c in model['clauses'] if c['id'] == ref)
                self.assertEqual(clause['waiterRef'], a)
                self.assertTrue(any(b in choice for choice in clause['alternatives']))
        self.assertEqual(finding['sourceRefs'], ['S1', 'S2', 'S3'])
        clause = next(c for c in finding['waitClauses'] if c['id'] == 'W1')
        self.assertEqual((clause['guardRef'], clause['eventRef']), ('G1', 'E1'))
        self.assertEqual(clause['alternatives'], [['C', 'R'], ['B']])
        clause['alternatives'][0].append('changed')
        self.assertEqual(model, before)
        self.assertEqual((result['deadlockStatus'], finding['deadlockStatus']), ('unknown', 'unknown'))

    def test_incomplete_scope_never_claims_absence_or_closed_cycle(self):
        model = self.model()
        model['premisesComplete'] = False
        result = analyze(model)
        self.assertEqual(result['classification'], 'cycle_candidate')
        self.assertIsNone(result['findings'][0]['closed'])
        model['clauses'] = []
        result = analyze(model)
        self.assertEqual(result['classification'], 'insufficient_premise')
        self.assertFalse(result['premisesComplete'])
        model['premisesComplete'] = True
        self.assertEqual(analyze(model)['classification'], 'no_cycle_in_model')

    def test_self_loop_and_duplicate_clause_ids(self):
        model = self.model()
        model['clauses'] = [dict(id='W', waiterRef='A', alternatives=[['A']], sourceRefs=['S'])]
        self.assertEqual(analyze(model)['findings'][0]['cycleWitness']['nodeRefs'], ['A', 'A'])
        model['clauses'].append(dict(model['clauses'][0]))
        with self.assertRaises(ValueError):
            analyze(model)
