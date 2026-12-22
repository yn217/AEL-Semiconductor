from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_spec_review import CLASSIFICATIONS, normalize_finding

CE = dict(precondition='full', action='write+read', timing='same cycle',
          expectedDifference='no update vs update', basis='spec#12')


def raw(**changes):
    return dict(dict(targetKey='U1|R1|p|c', ruleId='SR-01', classification='missing_candidate',
                     affectedRefs=['U1'], sourceAnchorRefs=['A1'], searchScope={'units': ['U1']},
                     missingUnits=[], rationale='why', alternativeInterpretations=[],
                     proposedDisposition='review'), **changes)


class FindingCandidateTest(unittest.TestCase):
    def run_one(self, **changes):
        return normalize_finding(raw(**changes), known_anchors={'A1'})

    def test_all_classifications_accepted(self):
        for name in CLASSIFICATIONS:
            extra = {'counterexample': CE} if name == 'conflict_candidate' else {}
            result = self.run_one(classification=name, **extra)
            self.assertTrue(result['ok'], name)
            self.assertEqual(result['finding']['classification'], name)
            self.assertIs(result['finding']['confirmed'], False)

    def test_missing_units_prefer_incomplete_search(self):
        for name in ('missing_candidate', 'no_finding_candidate', 'not_applicable_candidate'):
            finding = self.run_one(classification=name, missingUnits=['U9'])['finding']
            self.assertEqual(finding['classification'], 'incomplete_search')
            self.assertEqual(finding['requestedClassification'], name)

    def test_unknown_scope_not_asserted(self):
        finding = self.run_one(classification='no_finding_candidate', searchScope=None)['finding']
        self.assertEqual(finding['classification'], 'incomplete_search')
        self.assertIsNone(finding['searchScope'])

    def test_conflict_needs_counterexample(self):
        self.assertEqual(self.run_one(classification='conflict_candidate')['finding']['classification'],
                         'ambiguous')

    def test_counterexample_fields_required(self):
        bad = dict(CE, timing=' ')
        result = self.run_one(classification='conflict_candidate', counterexample=bad)
        self.assertFalse(result['ok'])
        self.assertIn('counterexample.timing is required', result['errors'])

    def test_counterexample_preserved(self):
        finding = self.run_one(classification='conflict_candidate', counterexample=CE)['finding']
        self.assertEqual(finding['counterexample'], CE)

    def test_missing_without_anchor_not_asserted(self):
        finding = self.run_one(sourceAnchorRefs=[])['finding']
        self.assertEqual(finding['classification'], 'incomplete_search')

    def test_rejections(self):
        self.assertFalse(self.run_one(classification='bogus')['ok'])
        self.assertFalse(self.run_one(sourceAnchorRefs=['ghost'])['ok'])
        self.assertFalse(self.run_one(targetKey='')['ok'])
        self.assertFalse(self.run_one(missingUnits=None)['ok'])
        self.assertFalse(normalize_finding([])['ok'])

    def test_input_cannot_confirm(self):
        self.assertIs(self.run_one(confirmed=True)['finding']['confirmed'], False)

import ai_spec_review as r


def finding(cls='missing_candidate', refs=('U1',), **kw):
    return dict(dict(targetKey='T1', ruleId='SR-01', classification=cls, affectedRefs=list(refs),
                     sourceAnchorRefs=['S#1'], searchScope=['U1'], missingUnits=[], rationale='x'), **kw)


class TwoStageTest(unittest.TestCase):
    def test_b_input_excludes_a_conclusion(self):
        pa, ma = r.reviewer_input('A', 'T1', 'SR-01', ['U1'], ['spec'])
        pb, mb = r.reviewer_input('B', 'T1', 'SR-01', ['U1'], ['spec'])
        self.assertEqual(ma['inputKeys'], mb['inputKeys'])
        self.assertFalse(mb['peerConclusionIncluded'])
        for key in ('aResult', 'selfAssessment', 'peerFindings'):
            with self.assertRaises(r.ReviewError):
                r.reviewer_input('B', 'T1', 'SR-01', ['U1'], ['spec'], extra={key: 1})
        with self.assertRaises(r.ReviewError):
            r.reviewer_input('C', 'T1', 'SR-01', ['U1'], ['spec'])

    def test_union_bundles_same_and_keeps_one_sided(self):
        out = r.integrate([finding(), finding(refs=('U2',))], [finding(refs=('U1',)), finding(refs=('U3',))])
        by = {tuple(b['affectedRefs']): b for b in out['bundles']}
        self.assertEqual(len(by), 3)
        self.assertEqual(by[('U1',)]['agreement'], 'both')
        self.assertEqual(by[('U2',)]['reportedBy'], ['A'])
        self.assertEqual(by[('U3',)]['reportedBy'], ['B'])
        self.assertTrue(all(not b['autoApproved'] and b['proposedDisposition'] == 'human_review'
                            for b in out['bundles']))

    def test_classification_disagreement_kept(self):
        out = r.integrate([finding('missing_candidate')], [finding('conflict_candidate')])
        self.assertEqual(len(out['bundles']), 1)
        self.assertTrue(out['bundles'][0]['classificationDisagreement'])

    def test_incomplete_search_not_no_finding(self):
        f = r.normalize_reviewer_finding(finding('no_finding_candidate', missingUnits=['U9']))
        self.assertEqual(f['classification'], 'incomplete_search')
        f = r.normalize_reviewer_finding(finding('no_finding_candidate', searchScope=[]))
        self.assertEqual(f['classification'], 'incomplete_search')
        f = r.normalize_reviewer_finding(finding('missing_candidate', sourceAnchorRefs=[]))
        self.assertEqual(f['classification'], 'incomplete_search')

    def test_invalid_finding_rejected(self):
        with self.assertRaises(r.ReviewError):
            r.normalize_reviewer_finding(finding('bogus'))
        bad = finding()
        del bad['rationale']
        with self.assertRaises(r.ReviewError):
            r.normalize_reviewer_finding(bad)

    def test_mechanical_evidence_separate(self):
        out = r.integrate([], [], [{'kind': 'sat', 'result': 'unsat'}])
        self.assertEqual(out['bundles'], [])
        self.assertTrue(out['mechanicalEvidence'][0]['independentEvidence'])

    def test_failed_falsification_goes_to_human(self):
        b = r.falsification_outcome(r.integrate([finding()], [])['bundles'][0], False)
        self.assertEqual(b['proposedDisposition'], 'human_review')
        self.assertFalse(b['autoRejected'])

    def test_ai_revision_cannot_pass(self):
        self.assertEqual(r.review_verdict('d1', 'd1'), 'unknown')
        self.assertEqual(r.review_verdict('d1', 'd1', human_approved=True), 'passed')
        self.assertEqual(r.review_verdict('d1', 'd1', human_approved=True, revised_by_ai=True), 'stale')
        self.assertEqual(r.review_verdict('d1', 'd2', human_approved=True), 'stale')
        self.assertEqual(r.review_verdict('d1', 'd2'), 'unknown')


if __name__ == '__main__':
    unittest.main()
