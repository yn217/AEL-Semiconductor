from types import SimpleNamespace
import unittest

from sael.analysis.register_map_exploration import explore, candidate_page, AXES
from sael.analysis.register_exploration_review import review_register_exploration

REG = dict(width=16, offsetBytes=16, fields=[dict(name='A', lsb=0, msb=7, access='RW', reset=0),
                                           dict(name='F', lsb=8, msb=8, access='W1C', reset=0)])
MODEL = SimpleNamespace(profile='p', by_kind={'VerificationObligation': [dict(id='OB1', profileId='p')]})


class RegisterExplorationReviewTests(unittest.TestCase):
    def test_draft_mapping_and_unexplored_are_distinct(self):
        result = explore(REG, dict(hit_miss=dict(status='explored', cases=[dict(address=16)]),
                         alignment=dict(status='not_applicable', reason='explicit byte bus', anchorRefs=['A'])),
                         dict(hit_miss=['OB1', 'missing']), 'p', 'v1')
        review = review_register_exploration(result, MODEL, 'p', 'v1')
        self.assertFalse(review['behaviorVerified'])
        self.assertEqual(review['missingSides']['hit_miss'], ['miss'])
        self.assertIn('alignment', review['notApplicable'])
        self.assertIn('permission', review['unexplored'])
        self.assertEqual(review['mapping']['mapped']['CSR-hit_miss-1'], ['OB1'])
        self.assertEqual(review['mapping']['danglingRefs']['CSR-hit_miss-1'], ['missing'])
        self.assertEqual(review['unknownExpectations']['CSR-hit_miss-1'], ['fieldUpdate', 'nonTargetBits', 'response'])
        self.assertTrue(all(r['reviewState'] == 'candidate' for r in review['registered']))

    def test_profile_and_version_rejected(self):
        result = explore(REG, {}, profile_id='p', spec_version='v1')
        for profile, version in [('q', 'v1'), ('p', 'v2')]:
            review = review_register_exploration(result, MODEL, profile, version)
            self.assertEqual(review['registered'], [])
            self.assertEqual(review['status'], 'unknown')

    def test_axes_and_paged_inputs_do_not_imply_verification(self):
        self.assertEqual(len(AXES), 9)
        args = dict(profile_id='p', spec_version='v1', snapshot_id='s', size=1)
        page = candidate_page(REG, 'hit_miss', dict(address=[16, 100]), **args)
        self.assertEqual(page['status'], 'partial')
        self.assertFalse(page['behaviorVerified'])
        with self.assertRaises(ValueError):
            candidate_page(REG, 'hit_miss', dict(address=[16, 100]), cursor=page['cursor'], **dict(args, snapshot_id='s2'))
