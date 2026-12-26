import unittest

import ai_spec_review as review


class ReviewHardeningTests(unittest.TestCase):
    def test_forged_fields_with_valid_key_id_are_refused(self):
        plan = review.build_plan('S', 'P', ['U'], ['R'])
        keys = review.issue_target_keys(plan)
        self.assertFalse(review.accept_model_key(dict(keys[0], targetId='other'), keys))
        self.assertFalse(review.accept_model_key(dict(keys[0], applicability='applicable'), keys))

    def test_reviewer_inputs_are_identical_and_closed(self):
        a, ma = review.reviewer_input('A', 'K', 'SR-01', iter(['U']), ['spec'])
        b, mb = review.reviewer_input('B', 'K', 'SR-01', iter(['U']), ['spec'])
        self.assertEqual(a, b)
        self.assertEqual(ma['inputDigest'], mb['inputDigest'])
        for extra in ({'a_result': 'finding'}, {'notes': 'untrusted'}):
            with self.assertRaises(review.ReviewError):
                review.reviewer_input('B', 'K', 'SR-01', ['U'], ['spec'], extra=extra)

    def test_missing_material_takes_precedence(self):
        finding = dict(targetKey='K', ruleId='SR-01', classification='ambiguous',
                       affectedRefs=['U'], sourceAnchorRefs=['A'], searchScope={'all': True},
                       missingUnits=['U2'], rationale='uncertain')
        self.assertEqual(review.normalize_reviewer_finding(finding)['classification'], 'incomplete_search')

    def test_integration_checks_rule_and_deduplicates(self):
        plan = review.build_plan('S', 'P', ['U'], [])
        keys = review.issue_target_keys(plan)
        key = keys[0]
        f = dict(targetKey=key['keyId'], ruleId=key['ruleId'], classification='missing_candidate',
                 affectedRefs=['U'], sourceAnchorRefs=['A'], searchScope={'all': True},
                 missingUnits=[], rationale='reason')
        bundles = review.integrate(iter([f, f]), [], issued_keys=keys)['bundles']
        self.assertEqual(len(bundles[0]['findings']['A']), 1)
        with self.assertRaises(review.ReviewError):
            review.integrate([dict(f, ruleId='SR-99')], [], issued_keys=keys)

    def test_unretrieved_text_and_changed_anchor(self):
        self.assertEqual(review.review_spec_text('FIFO specification', complete=False)[0]['classification'],
                         'incomplete_search')
        self.assertTrue(review.validate_finding_evidence(
            {'snapshotId': 'S', 'sourceAnchorRefs': [{'line': 1, 'text': 'changed'}]},
            {'snapshotId': 'S', 'text': 'original'}))

    def test_text_review_anchors_survive_integration(self):
        findings = review.review_spec_text('# FIFO\nEmpty時のreadは無視する。')
        result = review.integrate(findings, [])
        self.assertEqual(result['bundles'][0]['sourceAnchorRefs'], findings[0]['sourceAnchorRefs'])
