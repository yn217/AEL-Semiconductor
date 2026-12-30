import unittest
from types import SimpleNamespace

from sael.verification.plan_handoff import handoff


class PlanHandoffTests(unittest.TestCase):
    def model(self):
        pattern = dict(kind='VerificationPattern', id='VP', revision='r1', lifecycle='approved', profiles=['P'],
                       requirements=['REQ'], viewpoints=['FUNC'],
                       stimulus=[dict(id='S', event='edge', action='read', repeat=1)],
                       expected=[dict(id='C', stimulusRef='S', timing='edge', expected='hold',
                                      observables=['ptr'], obligationRefs=['O'])])
        records = dict(VP=pattern, REQ=dict(kind='Requirement', applicability=dict(profiles=['P']),
                                            lifecycle='approved', acceptance=[dict(id='AC')]),
                       O=dict(kind='VerificationObligation', requirementId='REQ', acceptanceId='AC',
                              profileId='P', viewpoint='FUNC', lifecycle='approved', applicability='applicable'))
        return SimpleNamespace(records=records, profile='P', snapshot_id='S',
                               reviews={key: dict(decision='approved') for key in ('VP', 'O')})

    def test_invalid_stimulus_cannot_borrow_another_checkpoint_link(self):
        model = self.model()
        self.assertTrue(handoff(model, 'VP')['ready'])
        pattern = model.records['VP']
        pattern['stimulus'].append(dict(id='BAD', event='edge', action='read', repeat=0))
        pattern['expected'].append(dict(pattern['expected'][0], id='C2', stimulusRef='BAD'))
        result = handoff(model, 'VP')
        self.assertFalse(result['ready'])
        self.assertIsNone(result['package'])

    def test_draft_and_duplicate_ids_block_handoff(self):
        model = self.model()
        model.records['VP']['lifecycle'] = 'draft'
        model.records['VP']['stimulus'].append(dict(model.records['VP']['stimulus'][0]))
        result = handoff(model, 'VP')
        self.assertFalse(result['ready'])
        self.assertGreaterEqual(len(result['issues']), 2)
