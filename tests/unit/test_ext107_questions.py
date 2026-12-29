"""EXT-107 fixed source readings. No source or review state is written."""
from copy import deepcopy
import unittest

from sael.analysis import implicit_gap
from sael.analysis.gap_questions import classify
from sael.analysis.gap_questions_candidate import question_for_manual_gap
from gap_search_fixture import search_manifest


class Ext107QuestionsTest(unittest.TestCase):
    def setUp(self):
        self.probe = dict(targetKey='MSHR', scopeDigest='scope-1', caseRef='merge+refill',
            observableRef='respond_list', phase='same_edge', viewpoint='優先',
            requiredSourceRefs=['REQ-3'], assumptionRefs=[])
        self.rule = dict(id='R1', origin='requirement', approved=True, kind='direct',
            applies=True, observableRef='respond_list', phase='same_edge', expected='include',
            targetKey='MSHR', scopeDigest='scope-1', caseRef='merge+refill', viewpoint='優先', sourceRef='REQ-3',
            sourceAnchorRef='A1', interpretation='include', sourceText='Include the waiter.',
            assumptions=['space available'])

    def test_normal_and_ambiguous_readings_remain_separate(self):
        normal = implicit_gap.register([self.probe], [self.rule], search_manifest(['REQ-3'], [self.rule], 'scope-1'), 'v1')
        self.assertEqual(normal['questions'], [])
        other = dict(self.rule, id='R2', sourceAnchorRef='A2', interpretation='exclude',
            expected='exclude', sourceText='Only existing waiters respond.', assumptions=[])
        before = deepcopy([self.rule, other])
        rules = [self.rule, other]
        result = implicit_gap.register([self.probe], rules, search_manifest(['REQ-3'], rules, 'scope-1'), 'v1')
        question = result['questions'][0]
        self.assertEqual((question['kind'], question['resolved'], question['expected']),
                         ('ambiguity', False, None))
        readings = question['evidence']['interpretationCandidates']
        self.assertEqual([r['sourceAnchorRefs'] for r in readings], [['A1'], ['A2']])
        self.assertEqual(readings[1]['sources'][0]['sourceText'], other['sourceText'])
        readings[0]['assumptions'].append('changed')
        self.assertEqual([self.rule, other], before)

    def test_unknown_target_and_missing_sources_are_not_missing_spec(self):
        unknown = dict(self.probe, targetKey='')
        result = implicit_gap.register([unknown], [], ['REQ-3'], 'v1')
        self.assertEqual(result['findings'][0]['classification'], 'incomplete_search')
        self.assertEqual(result['questions'][0]['kind'], 'target_unknown')
        missing = implicit_gap.register([self.probe], [], [], 'v1')['questions'][0]
        self.assertEqual(missing['kind'], 'scope')
        self.assertEqual(missing['evidence']['missingUnits'], ['REQ-3'])
        self.assertIsNone(missing['answer'])

    def test_incomplete_reading_keeps_source_evidence_without_expectation(self):
        rule = dict(id='R1', origin='direct', approved=True, applicable=None,
                    phase='same_edge', expected='include', sourceRefs=['A1'])
        reading = dict(id='A', expected='include', sourceRefs=['A1'], scopeDigest=self.probe['scopeDigest'])
        finding = classify(self.probe, [rule], search_complete=False, missing_units=['D2'],
                           interpretations=[reading])
        self.assertIsNone(finding['expected'])
        self.assertEqual(finding['question']['evidence']['sourceRefs'], ['A1'])
        self.assertEqual(finding['question']['evidence']['alternativeInterpretations'], [reading])
        self.assertEqual(finding['question']['evidence']['missingUnits'], ['D2', 'R1'])

    def test_manual_gap_question_does_not_set_answer(self):
        gap = dict(id='G', code='conflicting_literals', caseRefs=['C'], expectationRefs=['E1', 'E2'],
            sourceAnchorRefs=['A1', 'A2'], expectations=[dict(id='E1', value='1')],
            snapshotId='v1', profileId='p')
        question = question_for_manual_gap(gap)
        self.assertEqual((question['kind'], question['resolved'], question['expected']),
                         ('conflict', False, None))
        question['evidence']['expectations'][0]['value'] = '2'
        self.assertEqual(gap['expectations'][0]['value'], '1')
