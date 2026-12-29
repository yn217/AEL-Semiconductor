import unittest
from types import SimpleNamespace

from sael.cli.main import contract


class ContractPatternTests(unittest.TestCase):
    def test_declared_pattern_is_visible_without_approved_trace(self):
        req = dict(id='R', kind='Requirement', acceptance=[])
        pattern = dict(id='P', kind='VerificationPattern', requirements=['R'], profiles=['default'])
        other = dict(id='Q', kind='VerificationPattern', requirements=['R'], profiles=['other'])
        trace = dict(id='T', relation='verified_by', scope=['default'],
                     **{'from': {'id': 'R'}, 'to': {'id': 'P'}})
        model = SimpleNamespace(profile='default', records={r['id']: r for r in (req, pattern, other)},
                                by_kind={'VerificationPattern': [pattern, other], 'Trace': [trace]},
                                valid_traces=set(), reviews={})
        result = contract(model, dict(entityIds=['R']))
        self.assertEqual([p['id'] for p in result['patterns']], ['P'])
        self.assertEqual(result['patternRelations'], [dict(patternId='P', declaredRequirementIds=['R'],
                         traces=[dict(id='T', requirementId='R', resolved=False, reviewState='proposed')])])
        model.by_kind['Trace'] = []
        self.assertEqual(contract(model, dict(entityIds=['R']))['patternRelations'][0]['traces'], [])


if __name__ == '__main__':
    unittest.main()
