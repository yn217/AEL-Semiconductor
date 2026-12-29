"""GREV-AT-05/06: a resolved specification still has per-obligation work."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.gap_impact import obligation_work


class GapImpactTest(unittest.TestCase):
    def test_scoped_links_do_not_clear_other_obligations(self):
        records = {
            'O1': dict(kind='VerificationObligation', requirementId='R', acceptanceId='A1', applicability='applicable'),
            'O2': dict(kind='VerificationObligation', requirementId='R', acceptanceId='A2', applicability='applicable'),
            'P': dict(kind='VerificationPattern', profiles=['p'], expected=[
                dict(id='C1', obligationRefs=['O1']), dict(id='C2', obligationRefs=['O2'])]),
            'Q': dict(kind='VerificationPattern', profiles=['p'], expected=[
                dict(id='C3', obligationRefs=['O1'])]),
            'RTL': dict(kind='Artifact', artifactKind='rtl'),
            'T1': dict(kind='Trace', scope=['p'], relation='verified_by',
                       **{'from': dict(id='R', fieldId='A1'), 'to': dict(id='P', fieldId='C1')}),
            'T2': dict(kind='Trace', scope=['p'], relation='verified_by',
                       **{'from': dict(id='R', fieldId='A2'), 'to': dict(id='P', fieldId='C2')}),
            'T3': dict(kind='Trace', scope=['p'], relation='implemented_by',
                       **{'from': dict(id='R', fieldId='A1'), 'to': dict(id='RTL')}),
        }
        model = SimpleNamespace(records=records, profile='p', valid_traces={'T1', 'T2', 'T3'},
            reviews={key: dict(decision=value) for key, value in
                     [('T1', 'approved'), ('T2', 'proposed'), ('T3', 'approved')]})
        result = obligation_work(model, dict(obligations=['O1', 'O2']))
        self.assertEqual(result['O1']['patternIds'], ['P', 'Q'])
        self.assertEqual((result['O1']['rtl'], result['O1']['verification']), ('approved', 'partial'))
        self.assertEqual((result['O2']['rtl'], result['O2']['verification']), ('no_link', 'candidate_only'))
        self.assertEqual({r['execution'] for r in result.values()}, {'not_assessed'})
        model.valid_traces.remove('T1')
        self.assertEqual(obligation_work(model, dict(obligations=['O1']))['O1']['verification'], 'no_link')

    def test_applicability_is_not_inferred_from_approved_links(self):
        records = {
            'O': dict(kind='VerificationObligation', requirementId='R', acceptanceId='A',
                      applicability='undecided', reviewId='RV'),
            'P': dict(kind='VerificationPattern', requirements=['R'], expected=[dict(id='C', obligationRefs=['O'])]),
            'T': dict(kind='Trace', relation='verified_by', **{'from': dict(id='R', fieldId='A'), 'to': dict(id='P', fieldId='C')})}
        model = SimpleNamespace(records=records, profile='p', valid_traces={'T'},
                                reviews={'T': dict(decision='approved')})
        work = lambda: obligation_work(model, dict(obligations=['O']))['O']
        self.assertEqual((work()['verification'], work()['verificationLinks']), ('undetermined', 'approved'))
        records['T']['from'].pop('fieldId')
        self.assertEqual(work()['verificationLinks'], 'no_link')
        records['T']['from']['fieldId'] = 'A'
        records['T']['to'].pop('fieldId')
        self.assertEqual(work()['verificationLinks'], 'no_link')
        records['T']['to']['fieldId'] = 'C'
        records['O']['applicability'] = 'NA'
        model.reviews['O'] = dict(id='OLD', decision='approved')
        self.assertEqual(work()['verification'], 'undetermined')
        model.reviews['O']['id'] = 'RV'
        self.assertEqual((work()['verification'], work()['execution']), ('not_applicable', 'not_assessed'))


if __name__ == '__main__':
    unittest.main()
