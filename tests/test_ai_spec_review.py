from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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
        f = r.normalize_finding(finding('no_finding_candidate', missingUnits=['U9']))
        self.assertEqual(f['classification'], 'incomplete_search')
        f = r.normalize_finding(finding('no_finding_candidate', searchScope=[]))
        self.assertEqual(f['classification'], 'incomplete_search')
        f = r.normalize_finding(finding('missing_candidate', sourceAnchorRefs=[]))
        self.assertEqual(f['classification'], 'incomplete_search')

    def test_invalid_finding_rejected(self):
        with self.assertRaises(r.ReviewError):
            r.normalize_finding(finding('bogus'))
        bad = finding()
        del bad['rationale']
        with self.assertRaises(r.ReviewError):
            r.normalize_finding(bad)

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
