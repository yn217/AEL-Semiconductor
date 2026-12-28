import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.combination.canonical_combination_read import table


class DecisionOutputBasisTests(unittest.TestCase):
    def test_unresolved_output_does_not_hide_separately_grounded_output(self):
        record = dict(id='DT', profileId='p', lifecycle='approved',
                      axes=[dict(id='a', partitions=[dict(id='0')])],
                      outputs=[dict(id='good'), dict(id='bad')], rules=[dict(
                          id='R', selector={}, sourceAnchorRefs=['SPEC'], priorityAnchorRefs=[],
                          expectations={key: dict(kind='hold', sourceAnchorRefs=[ref])
                                        for key, ref in [('good', 'SPEC'), ('bad', 'RTL')]})])
        model = SimpleNamespace(profile='p', by_kind={'DecisionTable': [record]},
            reviews={'DT': {'decision': 'approved'}}, resolved={'SPEC', 'RTL'}, records={
                'SPEC': dict(kind='Anchor', artifact='DOC'), 'RTL': dict(kind='Anchor', artifact='CODE'),
                'DOC': dict(artifactKind='spec'), 'CODE': dict(artifactKind='rtl')})
        _, preview, _ = table(model, 'DT')
        cells = preview.page(0, 1)['rows'][0]['cells']
        self.assertEqual([c['specificationState'] for c in cells], ['defined', 'needs_review'])
        self.assertEqual([c['unverifiedRuleIds'] for c in cells], [[], ['R']])
