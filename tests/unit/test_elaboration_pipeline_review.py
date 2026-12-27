import unittest

from sael.core.elaboration_pipeline_review import review_pipeline
from sael.core.elaborated_design import publishable


class ElaborationPipelineReviewTests(unittest.TestCase):
    def setUp(self):
        self.previous = dict(snapshotId='old')
        self.result = dict(status='elaborated', includeEdges={}, items=[
            dict(path='top', parent=None, artifactId='a', line=1)])

    def test_nominal_result_does_not_prove_all_stages(self):
        self.assertTrue(publishable(self.result))
        current, review = review_pipeline(self.previous, self.result, {})
        self.assertIs(current, self.previous)
        self.assertFalse(review['eligibleForReview'])
        self.assertFalse(review['published'])
        self.assertIn('STAGE_EVIDENCE_MISSING', [b['code'] for b in review['blockers']])
        self.assertIn('STAGE_NOT_COMPLETE', [b['code'] for b in review['blockers']])

    def test_cycle_and_unresolved_scopes_protect_previous(self):
        self.result.update(includeEdges={'a': ['b'], 'b': ['a']},
                           unresolved=[dict(kind='parameter', name='P', file='a', line=1)])
        evidence = {i: dict(state='done', evidenceRef='e' + str(i)) for i in range(1, 9)}
        current, review = review_pipeline(self.previous, self.result, evidence)
        self.assertIs(current, self.previous)
        self.assertFalse(review['eligibleForReview'])
        self.assertIn('PUBLICATION_QUALITY_FAILED', [b['code'] for b in review['blockers']])
        self.assertTrue(any(s['kind'] == 'include_cycle' for s in review['failedScopes']))
        self.assertTrue(any(s['kind'] == 'parameter' for s in review['failedScopes']))

    def test_limit_does_not_publish(self):
        self.result.update(status='limit', truncated=True)
        current, review = review_pipeline(self.previous, self.result, {})
        self.assertIs(current, self.previous)
        self.assertFalse(review['eligibleForReview'])
        self.assertTrue(any(s.get('status') == 'limit' for s in review['failedScopes']))
