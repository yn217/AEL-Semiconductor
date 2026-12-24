from pathlib import Path
import copy
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_spec_authoring as a


def plan():
    return {'id': 'p1', 'revision': 1, 'snapshotId': 's', 'profileId': 'default', 'componentRef': 'c',
            'sourceManifestRef': 'm', 'chapterTemplateVersion': 'v1', 'terminologyDigest': 'd', 'taskRefs': ['t']}


def candidate(origin='source_extraction'):
    state = 'stated' if origin == 'source_extraction' else 'proposed'
    c = {'id': 'r1', 'origin': origin, 'sourceRefs': ['u1'] if origin == 'source_extraction' else []}
    for k in a.CANDIDATE_FIELDS:
        c[k] = {'state': state, 'value': 'x'}
    return c


def decision(status='open'):
    return {'id': 'd1', 'question': 'q', 'alternatives': ['a', 'b'], 'affectedRequirementRefs': [],
            'affectedCaseRefs': [], 'status': status}


def draft():
    return {'id': 'ch1', 'chapterKey': 'scope', 'sections': [], 'requirementCandidates': [candidate()],
            'decisions': [decision()], 'unresolvedRefs': [], 'sourceUnitRefs': ['u1'], 'reviewState': 'draft'}


class AuthoringModelTests(unittest.TestCase):
    def test_valid_objects(self):
        self.assertEqual(a.validate_plan(plan()), [])
        self.assertEqual(a.validate_chapter_draft(draft()), [])
        d = draft()
        d['requirementCandidates'] = [candidate('design_proposal')]
        self.assertEqual(a.validate_chapter_draft(d), [])

    def test_plan_errors_and_mismatch(self):
        p = plan()
        del p['profileId']
        p['revision'] = 0
        self.assertEqual(len(a.validate_plan(p)), 2)
        self.assertEqual(a.plan_mismatches(plan(), snapshot_id='s', profile_id='default'), [])
        self.assertEqual(len(a.plan_mismatches(plan(), snapshot_id='s2', profile_id='other')), 2)

    def test_extraction_needs_source(self):
        c = candidate()
        c['sourceRefs'] = []
        self.assertTrue(a.validate_requirement_candidate(c))

    def test_design_proposal_cannot_confirm(self):
        c = candidate('design_proposal')
        c['timing'] = {'state': 'stated', 'value': '1 cycle'}
        self.assertTrue(any('timing' in e for e in a.validate_requirement_candidate(c)))

    def test_unknown_carries_no_value_and_missing_field_rejected(self):
        c = candidate()
        c['trigger'] = {'state': 'unknown'}
        self.assertEqual(a.validate_requirement_candidate(c), [])
        c['trigger'] = {'state': 'unknown', 'value': 'guess'}
        self.assertTrue(a.validate_requirement_candidate(c))
        del c['trigger']
        self.assertTrue(a.validate_requirement_candidate(c))

    def test_draft_base_pair_and_review_state(self):
        d = draft()
        d['baseArtifactRef'] = 'x'
        self.assertTrue(a.validate_chapter_draft(d))
        d = draft()
        d['reviewState'] = 'done'
        self.assertTrue(a.validate_chapter_draft(d))

    def test_decided_requires_designer(self):
        d = decision()
        for actor in (None, {'kind': 'ai', 'id': 'm'}, {'kind': 'designer', 'id': ''}):
            with self.assertRaises(ValueError):
                a.transition_decision(d, 'decided', actor=actor)
        done = a.transition_decision(d, 'decided', actor={'kind': 'designer', 'id': 'yn217'}, rationale='r')
        self.assertEqual(done['status'], 'decided')
        self.assertEqual(a.validate_decision(done), [])
        self.assertEqual(d['status'], 'open')

    def test_decided_is_terminal_and_direct_decided_rejected_by_validation(self):
        done = decision('decided')
        done['decisionActor'] = {'kind': 'designer', 'id': 'u'}
        with self.assertRaises(ValueError):
            a.transition_decision(done, 'open')
        self.assertTrue(a.validate_decision(decision('decided')))
        self.assertEqual(a.transition_decision(decision(), 'proposed')['status'], 'proposed')
        with self.assertRaises(ValueError):
            a.transition_decision(decision(), 'bogus')

    def test_nested_errors_reported(self):
        d = draft()
        d['decisions'][0] = copy.deepcopy(decision('decided'))
        self.assertTrue(any('decisions[0]' in e for e in a.validate_chapter_draft(d)))


if __name__ == '__main__':
    unittest.main()
