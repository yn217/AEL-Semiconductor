import unittest
from ai_answer_review import compare_answers, freshness


def ans(model, verdict, **kw):
    base = dict(snapshotId='s1', profileId='p', requirementId='R1', targetRefs=['T1'], modelId=model,
                verdict=verdict, findings=[], limitations=['x'])
    base.update(kw)
    return base


class FreshnessTest(unittest.TestCase):
    def test_fresh(self):
        self.assertEqual(freshness({'dependencies': {'a': '1'}}, {'a': '1', 'b': '2'})['state'], 'fresh')

    def test_stale_lists_changed(self):
        r = freshness({'dependencies': {'a': '1', 'b': '2'}}, {'a': '9', 'b': '2'})
        self.assertEqual((r['state'], r['changed']), ('stale', ['a']))

    def test_stale_wins_over_missing(self):
        self.assertEqual(freshness({'dependencies': {'a': '1', 'b': '2'}}, {'a': '9'})['state'], 'stale')

    def test_unknown_when_unrecorded_or_missing(self):
        self.assertEqual(freshness({}, {'a': '1'})['state'], 'unknown')
        self.assertEqual(freshness({'dependencies': {}}, {})['state'], 'unknown')
        self.assertEqual(freshness({'dependencies': {'a': '1'}}, {})['state'], 'unknown')

    def test_layout_fields_do_not_matter(self):
        rec = {'dependencies': {'a': '1'}, 'dock': 'right'}
        self.assertEqual(freshness(rec, {'a': '1'}), freshness(dict(rec, dock='bottom'), {'a': '1'}))


class CompareTest(unittest.TestCase):
    def test_blind_requires_merge(self):
        with self.assertRaises(ValueError):
            compare_answers([ans('A', 'supported'), ans('B', 'supported')])

    def test_needs_two(self):
        with self.assertRaises(ValueError):
            compare_answers([ans('A', 'supported')], merged=True)

    def test_disagreement_no_majority_approval(self):
        r = compare_answers([ans('A', 'supported'), ans('B', 'supported'), ans('C', 'contradicted')], merged=True)
        self.assertEqual(r['agreement'], 'disagree')
        self.assertFalse(r['approvalEligible'])
        self.assertEqual(r['modelIdentity'], 'self-declared')

    def test_condition_difference_blocks_agreement(self):
        r = compare_answers([ans('A', 'supported'), ans('B', 'supported', snapshotId='s2', targetRefs=['T2'])],
                            merged=True)
        self.assertEqual(r['agreement'], 'not_comparable')
        self.assertEqual(r['conditionDifferences'], ['snapshotId', 'targetRefs'])

    def test_findings_grouped_by_anchor(self):
        f = dict(anchorId='a1', category='c', severity='low', issue='i', impact='m')
        r = compare_answers([ans('A', 'insufficient', findings=[f]), ans('B', 'insufficient')], merged=True)
        self.assertEqual(list(r['findingsByAnchor']['a1']), ['A'])
        self.assertEqual(r['agreement'], 'agree')


if __name__ == '__main__':
    unittest.main()
