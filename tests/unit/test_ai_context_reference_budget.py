import unittest

from sael.ai.ai_context_management import collect_context


class ReferenceBudget(unittest.TestCase):
    def test_optional_reference_does_not_block_required_source(self):
        units = [dict(unitId='source', artifactId='A', sourceLayer='target_source',
                      tokens=10, required=True, refs=['reference', 'missing']),
                 dict(unitId='reference', artifactId='B', sourceLayer='references', tokens=10)]
        result = collect_context(['T'], units, token_budget=10)
        self.assertEqual(result['status'], 'ready')
        manifest = result['manifests'][0]
        self.assertEqual([u['unitId'] for u in manifest['providedUnits']], ['source'])
        self.assertEqual({(u['unitId'], u['reason'], u['required']) for u in manifest['omittedUnits']},
                         {('reference', 'budget', False), ('missing', 'missing', False)})
        units[1]['required'] = True
        self.assertEqual(collect_context(['T'], units, token_budget=10)['status'], 'blocked')
