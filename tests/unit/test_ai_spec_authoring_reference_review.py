import unittest

from sael.ai.ai_spec_authoring import evaluate_harness


class ReferenceReviewTest(unittest.TestCase):
    def test_reference_errors_are_reported_before_independent_review(self):
        result = evaluate_harness(
            {}, [], [], snapshot_id='s', profile_id='p',
            references={'scope': ['normal'], 'normal': ['scope', 'missing']},
        )
        self.assertIn('unknown chapter reference: missing', result['diagnostics'])
        self.assertIn('scope: cyclic chapter reference awaits approval', result['diagnostics'])
        self.assertEqual(result['state'], 'blocked')
