from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interpretation_compare import compare_lanes


def rec(i, key='T1', **kw):
    base = dict(id=i, targetKey=key, attemptRef='a', scopeDigest='D', classification='defined_direct',
                observableRefs=['wr_ok'], phase='post', expected=['rejected'], conditionRef='full',
                sourceAnchorRefs=['REQ-FIFO-003'])
    base.update(kw)
    return base


PLAN = {'scopeDigest': 'D', 'targetKeys': ['T1', 'T2']}


def rels(res):
    return {d['targetKey']: d['relation'] for d in res['diffs']}


class CompareTest(unittest.TestCase):
    def test_all_axes_and_swapped_evidence_bindings_are_visible(self):
        left = [rec('L1', conditionRef='full', sourceAnchorRefs=['A']),
                rec('L2', conditionRef='empty', sourceAnchorRefs=['B'])]
        right = [rec('R1', conditionRef='full', sourceAnchorRefs=['B']),
                 rec('R2', conditionRef='empty', sourceAnchorRefs=['A'])]
        diff = compare_lanes(PLAN, left, right)['diffs'][0]
        self.assertEqual(len(diff['evidenceBindingDifferences']), 2)
        self.assertEqual(diff['evidenceComparison']['leftOnly'], [])
        changed = rec('R3', observableRefs=['rd_ok'], phase='pre', expected=['accepted'], conditionRef='empty')
        diff = compare_lanes(PLAN, left[:1], [changed])['diffs'][0]
        self.assertEqual({d['axis'] for d in diff['axisDifferences']},
                         {'observableRefs', 'phase', 'conditionRef', 'expected'})

    def test_swapped_condition_bindings_are_not_agreement(self):
        left = [rec('L1', conditionRef='full', expected=['reject']),
                rec('L2', conditionRef='empty', expected=['accept'])]
        right = [rec('R1', conditionRef='full', expected=['accept']),
                 rec('R2', conditionRef='empty', expected=['reject'])]
        diff = compare_lanes(PLAN, left, right)['diffs'][0]
        self.assertEqual(diff['relation'], 'finding_difference')
        self.assertEqual(diff['leftEvidence'], left)
        self.assertEqual(diff['rightEvidence'], right)

    def test_matching_ambiguous_records_remain_incomplete(self):
        diff = compare_lanes(PLAN, [rec('L', classification='ambiguous')],
                             [rec('R', classification='ambiguous')])['diffs'][0]
        self.assertEqual(diff['relation'], 'incomplete')

    def test_agreement_is_candidate_only_and_unprocessed_kept(self):
        res = compare_lanes(PLAN, [rec('L1')], [rec('R1')])
        self.assertEqual(rels(res), {'T1': 'agreement_candidate'})
        self.assertEqual(res['unprocessedTargets'], ['T2'])
        self.assertFalse(res['approved'])
        self.assertIn('independence_unverified', res['diffs'][0]['limitations'])

    def test_expectation_conflict_not_resolved_by_majority(self):
        res = compare_lanes(PLAN, [rec('L1')], [rec('R1', expected=['accepted'])])
        self.assertEqual(rels(res)['T1'], 'expectation_difference')
        self.assertEqual(res['union'], ['L1', 'R1'])

    def test_condition_time_observable_differences(self):
        for kw, rel in ((dict(conditionRef='empty'), 'condition_difference'),
                        (dict(phase='pre'), 'time_difference'),
                        (dict(observableRefs=['rd_ok']), 'observable_difference')):
            self.assertEqual(rels(compare_lanes(PLAN, [rec('L1')], [rec('R1', **kw)]))['T1'], rel)

    def test_same_conclusion_different_evidence_flagged(self):
        res = compare_lanes(PLAN, [rec('L1')], [rec('R1', sourceAnchorRefs=['REQ-FIFO-007'])],
                            independence_verified=True)
        self.assertIn('evidence_differs', res['diffs'][0]['limitations'])
        self.assertNotIn('independence_unverified', res['diffs'][0]['limitations'])

    def test_one_sided_not_filled_and_invalid_rejected(self):
        res = compare_lanes(PLAN, [rec('L1')], [rec('R1', sourceAnchorRefs=[]), rec('R2', scopeDigest='OLD')])
        self.assertEqual(rels(res)['T1'], 'one_sided_finding')
        self.assertEqual(res['matrix']['T1']['right'], 'unprocessed')
        self.assertEqual(len(res['rejected']['right']), 2)
        self.assertEqual(res['union'], ['L1'])

    def test_empty_lane_and_unknown_target(self):
        res = compare_lanes(PLAN, [], [rec('R9', key='TX')])
        self.assertEqual(res['unprocessedTargets'], ['T1', 'T2'])
        self.assertEqual(res['unknownTargets'], ['TX'])


if __name__ == '__main__':
    unittest.main()

class EvidenceComparisonTest(unittest.TestCase):
    def test_shared_and_distinct_anchors_remain_visible(self):
        left = rec("L", sourceAnchorRefs=["shared", "left"])
        right = rec("R", sourceAnchorRefs=["shared", "right"])
        result = compare_lanes(PLAN, [left], [right])
        diff = result["diffs"][0]
        self.assertEqual(diff["evidenceComparison"], dict(common=["shared"], leftOnly=["left"], rightOnly=["right"]))
        self.assertIn("agreement_is_not_correctness", diff["limitations"])
        self.assertFalse(result["approved"])
