import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from sael.combination import interaction_record_drafts as drafts


class InteractionRebaseTests(unittest.TestCase):
    def test_draft_rejects_invalid_resource_and_obligation_references(self):
        model = SimpleNamespace(profile='P', snapshot_id='S', resolved=set(), records={
            'D': dict(kind='DomainDefinition', profileId='P'),
            'R': dict(kind='ResourceDefinition', profileId='P', domainRef='D',
                      identityAxes=[dict(id='bank', values=['0', '1'])]),
            'C': dict(kind='Component', profiles=['P']),
            'O': dict(kind='VerificationObligation', profileId='P')})
        case = dict(id='I', kind='InteractionCase', profileId='P', baseSnapshotId='S', lifecycle='draft', domainRef='D',
                    resourceBindings=[dict(label='r', resourceRef='R', coordinates=dict(bank='0'))],
                    occurrences=[dict(operationId='OP', resourceLabels=['r'])], initialConditions=[], steps=[],
                    expectations=[dict(observable=dict(componentRef='C'), obligationRefs=['O'])])
        operations = {'OP': dict(resourceRefs=['R'])}
        with patch.object(drafts.model_loader, 'validate'), patch.object(drafts, 'validate_interaction'):
            drafts.validate(model, case, {'I': case}, operations)
            case['resourceBindings'][0]['coordinates']['bank'] = '9'
            with self.assertRaisesRegex(ValueError, 'coordinates'):
                drafts.validate(model, case, {'I': case}, operations)
            case['resourceBindings'][0]['coordinates']['bank'] = '0'
            operations['OP']['resourceRefs'] = []
            with self.assertRaisesRegex(ValueError, 'not declared'):
                drafts.validate(model, case, {'I': case}, operations)
            operations['OP']['resourceRefs'] = ['R']
            case['expectations'][0]['obligationRefs'] = ['missing']
            with self.assertRaisesRegex(ValueError, 'obligation'):
                drafts.validate(model, case, {'I': case}, operations)

    def test_rebase_requires_review_of_every_retained_override(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'draft.sqlite3'
            model = SimpleNamespace(root=Path(directory), profile='P', snapshot_id='S1')
            originals = {'A': {'id': 'A'}, 'B': {'id': 'B'}}
            with patch.object(drafts, '_path', return_value=path), \
                 patch.object(drafts, 'source', return_value=({}, originals, 'D')), \
                 patch.object(drafts, 'validate'):
                def save(case, revision, rebase=False, reviewed=None):
                    return drafts.save(model, snapshot=model.snapshot_id, base_digest='D',
                                       revision=revision, case={'id': case}, reason='edit',
                                       rebase=rebase, reviewed=reviewed)
                first = save('A', 0)
                self.assertEqual(save('A', 0), first)
                with self.assertRaises(drafts.DecisionDraftConflict):
                    save('B', 0)
                saved = save('B', 1)
                self.assertEqual(set(saved['sourceBases']), {'A', 'B'})
                model.snapshot_id = 'S2'
                with self.assertRaises(drafts.DecisionDraftConflict):
                    save('A', 2, True, ['A'])
                rebased = save('A', 2, True, ['A', 'B'])
                self.assertEqual(rebased['records']['B']['baseSnapshotId'], 'S2')


if __name__ == '__main__':
    unittest.main()
