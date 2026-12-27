import copy
import json
import unittest

from sael.core.gui_obligation_review import compile_review
from sael.project.resources import RESOURCE_ROOT


class GuiObligationReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def read(name):
            return json.loads((RESOURCE_ROOT / 'tests/contracts' / name).read_text(encoding='utf-8-sig'))
        cls.inventory = read('gui-issue-review-candidates.json')
        cls.sources = read('gui-issue-sources.json')

    def decision(self):
        c = self.inventory['candidates'][0]
        obligation = dict(obligationId='test-1', specIssueId=c['specIssueId'], specRevision=c['revisionDigest'],
                          sourceAnchor=c['candidateId'], ruleId='r1', workflowId='WF01', microStepId='m1',
                          componentId='editor', precondition='open', expected='draft visible', severity='major',
                          testMethod='AT06', fixtureId='fifo', applicability='applicable', reviewState='PROPOSED')
        return dict(candidateId=c['candidateId'], revisionDigest=c['revisionDigest'], provenance='human_approval',
                    reviewerType='human', reviewerId='reviewer', result='approved', reason='split reviewed',
                    disposition='split', obligations=[obligation])

    def test_review_preserves_pending_and_does_not_claim_execution(self):
        d = self.decision()
        second = dict(d['obligations'][0], obligationId='test-2', expected='cancel preserves source')
        d['obligations'].append(second)
        result = compile_review(self.inventory, self.sources, [d])
        self.assertEqual(len(result['obligations']), 2)
        self.assertEqual(len(result['pendingCandidateIds']), len(self.inventory['candidates']) - 1)
        self.assertTrue(result['provisional'])
        self.assertFalse(result['executed'])

    def test_rejects_stale_unapproved_and_duplicate_decisions(self):
        for change in ({'revisionDigest': 'old'}, {'reviewerType': 'model'}, {'reason': ''}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                compile_review(self.inventory, self.sources, [dict(self.decision(), **change)])
        with self.assertRaises(ValueError):
            compile_review(self.inventory, self.sources, [self.decision(), self.decision()])

    def test_rejects_changed_source_and_unbound_obligation(self):
        sources = copy.deepcopy(self.sources)
        sources[0]['body'] += 'changed'
        with self.assertRaises(ValueError):
            compile_review(self.inventory, sources, [])
        d = self.decision()
        d['obligations'][0]['sourceAnchor'] = 'other'
        with self.assertRaises(ValueError):
            compile_review(self.inventory, self.sources, [d])
