import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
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

    def test_downgrade_returns_unknown_not_input_disposition(self):
        finding = self.run_one(missingUnits=['U9'], proposedDisposition='add requirement')['finding']
        self.assertEqual(finding['proposedDisposition'], 'unknown')
        self.assertEqual(finding['requestedDisposition'], 'add requirement')
        self.assertEqual(finding['determination'], 'unknown')

    def test_determination_for_plain_candidate(self):
        finding = self.run_one()['finding']
        self.assertEqual(finding['determination'], 'candidate')
        self.assertEqual(finding['proposedDisposition'], 'review')

    def test_boundary_blank_and_wrong_types(self):
        self.assertFalse(self.run_one(searchScope='all')['ok'])
        self.assertFalse(self.run_one(counterexample='x')['ok'])
        self.assertFalse(self.run_one(rationale='  ')['ok'])
        self.assertFalse(self.run_one(alternativeInterpretations=None)['ok'])
        self.assertFalse(self.run_one(proposedDisposition=None)['ok'])
        self.assertTrue(self.run_one(searchScope={})['ok'])
        self.assertEqual(self.run_one(searchScope={})['finding']['classification'], 'incomplete_search')

    def test_incomplete_search_wins_over_conflict_with_counterexample(self):
        finding = self.run_one(classification='conflict_candidate', counterexample=CE,
                               missingUnits=['U2'])['finding']
        self.assertEqual(finding['classification'], 'incomplete_search')
        self.assertEqual(finding['counterexample'], CE)


import ai_spec_review as r


class IssuedKeyFindingTest(unittest.TestCase):
    def setUp(self):
        self.plan = r.build_plan('S1', 'P1', ['U1'], [])
        self.keys = r.issue_target_keys(self.plan, applicability={('U1', 'SR-01'): 'applicable',
                                                                  ('U1', 'SR-02'): 'not_applicable'})

    def key(self, rule):
        return next(k for k in self.keys if k['ruleId'] == rule)

    def run_one(self, rule='SR-01', **changes):
        changes.setdefault('targetKey', self.key(rule)['keyId'])
        changes.setdefault('ruleId', rule)
        return r.normalize_finding(raw(**changes), known_anchors={'A1'},
                                   issued_keys=self.keys, plan=self.plan)

    def test_applicable_key_accepted(self):
        result = self.run_one()
        self.assertTrue(result['ok'])
        self.assertEqual(result['finding']['classification'], 'missing_candidate')

    def test_unknown_applicability_not_asserted(self):
        for name in ('missing_candidate', 'no_finding_candidate', 'not_applicable_candidate'):
            finding = self.run_one('SR-03', classification=name)['finding']
            self.assertEqual(finding['classification'], 'incomplete_search')
            self.assertEqual(finding['proposedDisposition'], 'unknown')

    def test_applicability_contradiction_unconfirmed(self):
        self.assertEqual(self.run_one('SR-02')['finding']['classification'], 'ambiguous')
        self.assertEqual(self.run_one(classification='not_applicable_candidate')['finding']
                         ['classification'], 'ambiguous')
        self.assertEqual(self.run_one('SR-02', classification='not_applicable_candidate')['finding']
                         ['classification'], 'not_applicable_candidate')

    def test_key_not_issued_or_rule_mismatch_rejected(self):
        self.assertFalse(self.run_one(targetKey='forged')['ok'])
        self.assertFalse(self.run_one(ruleId='SR-02')['ok'])

    def test_other_profile_or_version_rejected(self):
        other = r.build_plan('S1', 'P2', ['U1'], [])
        result = r.normalize_finding(raw(targetKey=self.key('SR-01')['keyId']), issued_keys=self.keys,
                                     plan=other)
        self.assertFalse(result['ok'])
        self.assertIn('target key belongs to another plan or profile', result['errors'])
        stale = dict(self.plan, ruleSetVersion='0' * 64)
        result = r.normalize_finding(raw(targetKey=self.key('SR-01')['keyId']), issued_keys=self.keys,
                                     plan=stale)
        self.assertFalse(result['ok'])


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

    def test_falsification_record_is_kept_and_blank_refused(self):
        bundle = r.integrate([finding()], [])['bundles'][0]
        record = {'method': 'Full時に同時read/writeを与える', 'result': '反例を再現できず'}
        kept = r.falsification_outcome(bundle, False, record)
        self.assertEqual(kept['falsificationRecord'], record)
        self.assertEqual(kept['proposedDisposition'], 'human_review')
        with self.assertRaises(r.ReviewError):
            r.falsification_outcome(bundle, False, {'method': 'Full時', 'result': ' '})

    def test_ai_revision_cannot_pass(self):
        self.assertEqual(r.review_verdict('d1', 'd1'), 'unknown')
        self.assertEqual(r.review_verdict('d1', 'd1', human_approved=True), 'passed')
        self.assertEqual(r.review_verdict('d1', 'd1', human_approved=True, revised_by_ai=True), 'stale')
        self.assertEqual(r.review_verdict('d1', 'd2', human_approved=True), 'stale')
        self.assertEqual(r.review_verdict('d1', 'd2'), 'unknown')

    def test_manifest_drops_peer_and_rejects_unknown_input(self):
        m = r.reviewer_manifest('B', 'T1', 'SR-01', ['U1'], ['spec'], a_result={'x': 1}, selfAssessment='ok')
        self.assertFalse(m['peerConclusionIncluded'])
        self.assertEqual(m['droppedPeerInputs'], ['a_result', 'selfAssessment'])
        self.assertEqual(m['sourceUnits'], ['U1'])
        with self.assertRaises(r.ReviewError):
            r.reviewer_manifest('B', 'T1', note='free text')
        with self.assertRaises(r.ReviewError):
            r.reviewer_manifest('C', 'T1')

    def test_classify_search_result(self):
        self.assertEqual(r.classify_search_result(['U2'])['classification'], 'incomplete_search')
        self.assertEqual(r.classify_search_result()['classification'], 'no_finding_candidate')

    def test_merge_reviewer_findings_keeps_one_sided_and_bundles_same(self):
        f = finding()
        self.assertEqual(r.merge_reviewer_findings([f], [])[0]['reportedBy'], ['A'])
        self.assertEqual(r.merge_reviewer_findings([], [f])[0]['reportedBy'], ['B'])
        both = r.merge_reviewer_findings([f], [f])
        self.assertEqual(len(both), 1)
        self.assertEqual(both[0]['reportedBy'], ['A', 'B'])
        self.assertEqual(len(r.merge_reviewer_findings([f], [finding(refs=('U2',))])), 2)

    def test_integrate_refuses_keys_from_other_plan_or_profile(self):
        p1 = r.build_plan('S1', 'P1', ['U1'], ['REQ-1'])
        p2 = r.build_plan('S1', 'P2', ['U1'], ['REQ-1'])
        k1 = r.issue_target_keys(p1)
        k2 = r.issue_target_keys(p2)
        ok = finding(targetKey=k1[0]['keyId'], ruleId=k1[0]['ruleId'])
        self.assertEqual(len(r.integrate([ok], [], issued_keys=k1)['bundles']), 1)
        with self.assertRaises(r.ReviewError):
            r.integrate([ok], [], issued_keys=k2)
        with self.assertRaises(r.ReviewError):
            r.integrate([ok], [finding(targetKey='nope')], issued_keys=k1)

    def test_integrate_refuses_keys_from_other_rule_set_version(self):
        revised = copy.deepcopy(r.RULES)
        revised[0]['title'] = '改版'
        p1 = r.build_plan('S1', 'P1', ['U1'], ['REQ-1'])
        p2 = r.build_plan('S1', 'P1', ['U1'], ['REQ-1'], rules=revised)
        k1 = r.issue_target_keys(p1)
        k2 = r.issue_target_keys(p2, rules=revised)
        ok = finding(targetKey=k1[0]['keyId'], ruleId=k1[0]['ruleId'])
        self.assertEqual(len(r.integrate([ok], [], issued_keys=k1)['bundles']), 1)
        with self.assertRaises(r.ReviewError):
            r.integrate([ok], [], issued_keys=k2)

    def test_integrate_unknown_applicability_not_asserted(self):
        keys = r.issue_target_keys(r.build_plan('S1', 'P1', ['U1'], ['REQ-1']))
        key = next(k for k in keys if k['ruleId'] == 'SR-01' and k['targetId'] == 'U1')
        out = r.integrate([finding(targetKey=key['keyId'])], [], issued_keys=keys)
        self.assertEqual(out['bundles'][0]['classifications'], ['incomplete_search'])
        self.assertEqual(out['bundles'][0]['proposedDisposition'], 'unknown')

    def test_integrate_applicable_keeps_missing_candidate(self):
        plan = r.build_plan('S1', 'P1', ['U1'], ['REQ-1'])
        keys = r.issue_target_keys(plan, applicability={('U1', 'SR-01'): 'applicable'})
        key = next(k for k in keys if k['ruleId'] == 'SR-01' and k['targetId'] == 'U1')
        out = r.integrate([finding(targetKey=key['keyId'])], [], issued_keys=keys)
        self.assertEqual(out['bundles'][0]['classifications'], ['missing_candidate'])
        self.assertEqual(out['bundles'][0]['proposedDisposition'], 'human_review')


class UnspecifiedRuleAndVersionTest(unittest.TestCase):
    def test_side_effect_viewpoint_has_no_invented_completion(self):
        rule = next(x for x in r.RULES if x['id'] == 'AUX-SIDEEFFECT')
        self.assertEqual(rule['completion'], 'unknown')
        self.assertEqual(r.validate_library(), [])

    def test_auxiliary_rule_without_completion_criteria_not_asserted(self):
        finding = normalize_finding(raw(ruleId='AUX-TOTALITY'), known_anchors={'A1'})['finding']
        self.assertEqual(finding['classification'], 'incomplete_search')
        self.assertEqual(finding['requestedClassification'], 'missing_candidate')
        self.assertEqual(finding['determination'], 'unknown')
        self.assertEqual(finding['proposedDisposition'], 'unknown')

    def test_auxiliary_rule_non_definitive_class_kept(self):
        result = normalize_finding(raw(ruleId='AUX-TOTALITY', classification='ambiguous'),
                                   known_anchors={'A1'})
        self.assertTrue(result['ok'])
        self.assertEqual(result['finding']['classification'], 'ambiguous')

    def test_plan_under_revised_rule_library_rejected(self):
        revised = copy.deepcopy(r.RULES)
        revised[0]['title'] = '改版'
        plan = r.build_plan('S1', 'P1', ['U1'], [])
        self.assertTrue(normalize_finding(raw(), plan=plan)['ok'])
        result = normalize_finding(raw(), plan=plan, rules=revised)
        self.assertFalse(result['ok'])
        self.assertIn('ruleSetVersion does not match the rule library', result['errors'])


class ReviewerCounterexampleTest(unittest.TestCase):
    def test_conflict_keeps_full_counterexample(self):
        f = r.normalize_reviewer_finding(finding('conflict_candidate', counterexample=CE))
        self.assertEqual(f['classification'], 'conflict_candidate')
        self.assertEqual(f['counterexample'], CE)

    def test_conflict_without_or_partial_counterexample(self):
        self.assertEqual(r.normalize_reviewer_finding(finding('conflict_candidate'))['classification'],
                         'ambiguous')
        with self.assertRaises(r.ReviewError):
            r.normalize_reviewer_finding(finding('conflict_candidate', counterexample=dict(CE, basis=' ')))

    def test_rule_without_completion_criteria_is_not_asserted(self):
        f = r.normalize_reviewer_finding(finding('no_finding_candidate', ruleId='AUX-TOTALITY'))
        self.assertEqual(f['classification'], 'incomplete_search')
        self.assertEqual(f['requestedClassification'], 'no_finding_candidate')
        self.assertEqual(r.normalize_reviewer_finding(finding('no_finding_candidate'))['classification'],
                         'no_finding_candidate')

    def test_integrate_applies_same_rule_under_given_library(self):
        out = r.integrate([finding('no_finding_candidate', ruleId='AUX-TOTALITY')], [])
        self.assertEqual(out['bundles'][0]['classifications'], ['incomplete_search'])


class SpecTextRuleVersionTest(unittest.TestCase):
    CONFLICT = 'FIFO full時、同時のread/writeではread優先。\nFIFO full時、同時のread/writeではwrite優先。'

    def test_explicit_single_priority_yields_no_candidate(self):
        self.assertEqual(r.review_spec_text('FIFO full時、同時のread/writeではread優先。'), [])

    def test_text_outside_fifo_is_unknown_not_no_finding(self):
        out = r.review_spec_text('UART parity behaviour is not decided.')
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['classification'], 'incomplete_search')
        self.assertEqual(out[0]['determination'], 'unknown')

    def test_simultaneous_priority_uses_documented_sr04(self):
        conflict = r.review_spec_text(self.CONFLICT)[0]
        self.assertEqual(conflict['ruleId'], 'SR-04')
        self.assertEqual(conflict['classification'], 'conflict_candidate')
        missing = r.review_spec_text('FIFO full時、同時のread/writeの扱いは未定。')[0]
        self.assertEqual(missing['classification'], 'missing_candidate')
        rules = copy.deepcopy(r.RULES)
        next(rule for rule in rules if rule['id'] == 'SR-04')['completion'] = 'unknown'
        uncertain = r.review_spec_text(self.CONFLICT, rules=rules)[0]
        self.assertEqual(uncertain['classification'], 'incomplete_search')
        self.assertEqual(uncertain['requestedClassification'], 'conflict_candidate')
        self.assertEqual(uncertain['determination'], 'unknown')

    def test_conflict_kept_when_precedence_rule_has_completion_criteria(self):
        rules = copy.deepcopy(r.RULES)
        for rule in rules:
            if rule['id'] == 'SR-04':
                rule['completion'] = 'docs/80 の完了条件'
        self.assertEqual(r.review_spec_text(self.CONFLICT, rules=rules)[0]['classification'],
                         'conflict_candidate')


class TwoStageRunTest(unittest.TestCase):
    RUN = dict(inputDigest='d' * 64, modelVersion='m1', promptVersion='p1', attempt=1,
               outputRef='out/1', diagnostics=[])

    def setUp(self):
        self.plan = r.build_plan('S1', 'P1', ['U1'], ['REQ-1'])
        self.keys = r.issue_target_keys(self.plan, applicability={('U1', 'SR-01'): 'applicable'})
        self.key = next(k for k in self.keys if k['ruleId'] == 'SR-01' and k['targetId'] == 'U1')

    def test_unretrieved_plan_unit_downgrades_finding(self):
        plan = r.build_plan('S1', 'P1', ['U1', 'U2'], ['REQ-1'])
        keys = r.issue_target_keys(plan, applicability={('U1', 'SR-01'): 'applicable'})
        key = next(k for k in keys if k['ruleId'] == 'SR-01' and k['targetId'] == 'U1')
        out = r.run_two_stage(plan, keys,
            lambda p: [finding(targetKey=key['keyId'])], lambda p: [],
            key['keyId'], 'SR-01', ['U1'], ['spec'])
        self.assertEqual(out['integration']['bundles'][0]['classifications'], ['incomplete_search'])

    def run_pair(self, keys, plan, seen):
        def a(payload):
            seen.append(('A', payload))
            return [finding(targetKey=self.key['keyId'], ruleId='SR-01', refs=('U1',))]

        def b(payload):
            seen.append(('B', payload))
            return [finding(targetKey=self.key['keyId'], ruleId='SR-01', refs=('U1',)),
                    finding(targetKey=self.key['keyId'], ruleId='SR-01', refs=('U2',))]

        return r.run_two_stage(plan, keys, a, b, self.key['keyId'], 'SR-01', ['U1'], ['spec'])

    def test_b_runs_on_same_input_and_union_keeps_one_sided(self):
        seen = []
        out = self.run_pair(self.keys, self.plan, seen)
        self.assertEqual([who for who, _ in seen], ['A', 'B'])
        self.assertEqual(seen[0][1], seen[1][1])
        self.assertNotIn('a_result', seen[1][1])
        by = {tuple(b['affectedRefs']): b['reportedBy'] for b in out['integration']['bundles']}
        self.assertEqual(by, {('U1',): ['A', 'B'], ('U2',): ['B']})
        self.assertEqual(out['manifests'][0]['inputDigest'], out['manifests'][1]['inputDigest'])

    def test_key_from_other_profile_or_rule_library_refused(self):
        other = r.build_plan('S1', 'P2', ['U1'], ['REQ-1'])
        with self.assertRaises(r.ReviewError):
            self.run_pair(r.issue_target_keys(other), self.plan, [])
        revised = copy.deepcopy(r.RULES)
        revised[0]['title'] = '改版'
        stale = r.build_plan('S1', 'P1', ['U1'], ['REQ-1'], rules=revised)
        with self.assertRaises(r.ReviewError):
            self.run_pair(self.keys, stale, [])

    def test_queue_persists_findings_and_run_metadata(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'q.json'
            found = [{'targetKey': self.key['keyId'], 'span': [{'line': 1}], 'counterexample': CE}]
            r.save_review_queue(path, self.plan, self.keys, findings=found, run=self.RUN)
            out = r.resume_review_queue(path, self.plan, self.keys)
            self.assertEqual(out['findings'], found)
            self.assertEqual(out['run'], self.RUN)
            with self.assertRaises(r.ReviewError):
                r.save_review_queue(path, self.plan, self.keys, run={'modelVersion': 'm1'})


if __name__ == '__main__':
    unittest.main()
