from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import extraction_review as er

SRC = 'Fullでない場合はWrite要求を受理する。Reset中は受理しない。Write受理時はPointerを更新する。最終アドレスでは先頭に戻る。'
POLICY = {'policyVersion': 'p1', 'modes': ['REVERSE_REVIEW', 'BLIND_REVIEW'],
          'perspectives': list(er.PERSPECTIVES)}


class ExtractionReviewTest(unittest.TestCase):
    def obligations(self, occs=('OCC-1', 'OCC-2'), policy=POLICY):
        return er.generate_obligations([{'occurrenceId': o} for o in occs], policy, 'reqdigest')

    def test_expected_set_includes_empty_extraction(self):
        obs = self.obligations()
        self.assertEqual(len(obs), 2 * 2 * 30)
        self.assertEqual({o['occurrenceId'] for o in obs}, {'OCC-1', 'OCC-2'})
        self.assertEqual(len({o['reviewObligationId'] for o in obs}), len(obs))

    def test_exemption_needs_reason(self):
        pol = dict(POLICY, exemptions=[{'occurrenceId': 'OCC-1', 'mode': 'BLIND_REVIEW',
                                         'perspectiveId': 'REV-001', 'reason': ''}])
        with self.assertRaises(er.ReviewError):
            self.obligations(policy=pol)
        pol['exemptions'][0]['reason'] = 'non-normative'
        obs = self.obligations(policy=pol)
        self.assertEqual(er.tally(obs, [], {})['exempt'], 1)

    def test_blind_input_isolation(self):
        ob = next(o for o in self.obligations() if o['mode'] == 'BLIND_REVIEW')
        pkg = er.build_input(ob, SRC, requirements=['REQ-DRAFT-001 受理条件'], prior=[{'x': 1}])
        self.assertTrue(er.check_blind_isolation(pkg, ['REQ-DRAFT-001']))
        self.assertNotIn('requirements', pkg)
        self.assertNotIn('priorFindings', pkg)
        pkg['requirements'] = ['leak']
        self.assertFalse(er.check_blind_isolation(pkg))
        rev = next(o for o in self.obligations() if o['mode'] == 'REVERSE_REVIEW')
        self.assertIn('requirements', er.build_input(rev, SRC, requirements=['R']))

    def setup_result(self, **changes):
        ob = next(o for o in self.obligations() if o['mode'] == 'REVERSE_REVIEW')
        pkg = er.build_input(ob, SRC, requirements=['REQ-DRAFT-001'])
        res = {'reviewObligationId': ob['reviewObligationId'], 'mode': ob['mode'],
               'occurrenceId': ob['occurrenceId'], 'reviewPerspectiveId': ob['reviewPerspectiveId'],
               'inputDigest': pkg['inputDigest'], 'result': 'FINDING',
               'findings': [{'localFindingId': 'F-001', 'kind': 'MISSING_EXCEPTION',
                             'evidenceRefs': ['EVID-002']}]}
        res.update(changes)
        return ob, res, {ob['reviewObligationId']: pkg['inputDigest']}

    def test_negative_review_separates_blind_and_compare_inputs(self):
        ob = dict(reviewObligationId='NEG-1', mode='NEGATIVE_REVIEW')
        blind = er.build_input(ob, SRC, requirements=['R1'], prior=['decision'])
        self.assertNotIn('requirements', blind)
        self.assertNotIn('priorFindings', blind)
        self.assertTrue(er.check_blind_isolation(blind))
        blind['priorFindings'] = ['decision']
        self.assertFalse(er.check_blind_isolation(blind))
        compare = er.build_input(ob, SRC, requirements=['R1'], prior=['decision'], stage='COMPARE')
        self.assertEqual(compare['requirements'], ['R1'])
        self.assertNotEqual(blind['inputDigest'], compare['inputDigest'])

    def check(self, res, ob, digests):
        return er.validate_result(res, {ob['reviewObligationId']: ob}, digests, {'EVID-002'})

    def test_reset_exception_finding_accepted(self):
        ob, res, d = self.setup_result()
        self.assertEqual(self.check(res, ob, d), [])
        self.assertEqual(er.classify_finding(res['findings'][0]), 'EXTRACTION_MISS')

    def test_undefined_candidate_distinct(self):
        self.assertEqual(er.classify_finding({'kind': 'UNDEFINED_CANDIDATE'}), 'SOURCE_UNDEFINED')

    def test_empty_findings_not_success(self):
        ob, res, d = self.setup_result(findings=[])
        self.assertIn('FINDING without findings', self.check(res, ob, d))
        ob, res, d = self.setup_result(result='NO_FINDING', findings=[])
        self.assertTrue(any('NO_FINDING lacks' in e for e in self.check(res, ob, d)))
        res.update(checkedTargets=['reset'], method='reverse', evidenceRefs=['EVID-002'], limitations='scope only')
        self.assertEqual(self.check(res, ob, d), [])

    def test_stale_digest_and_missing_evidence(self):
        ob, res, d = self.setup_result(inputDigest='old')
        self.assertIn('stale or unknown inputDigest', self.check(res, ob, d))
        ob, res, d = self.setup_result()
        res['findings'][0]['evidenceRefs'] = ['NOPE']
        self.assertIn('finding without resolvable evidence', self.check(res, ob, d))

    def test_tally_counts_obligation_once(self):
        obs = self.obligations(occs=('OCC-1',))
        ob, res, d = self.setup_result()
        res['findings'].append({'localFindingId': 'F-002', 'kind': 'MISSING_EFFECT', 'evidenceRefs': ['EVID-002']})
        t = er.tally(obs, [res], {})
        self.assertEqual((t['finding'], t['findingCount'], t['unprocessed'], t['expected']), (1, 2, 59, 60))

    def test_ledger_lifecycle(self):
        led = er.Ledger()
        led.add('F1', {'kind': 'MISSING_EXCEPTION'})
        with self.assertRaises(er.ReviewError):
            led.move('F1', 'RESOLVED', 'bob', 'skip')
        led.move('F1', 'TRIAGED', 'alice', 'ok')
        led.move('F1', 'FIX_PROPOSED', 'alice', 'fix')
        led.move('F1', 'RECHECK_PENDING', 'alice', 'ready')
        with self.assertRaises(er.ReviewError):
            led.move('F1', 'RESOLVED', 'alice', 'self')
        led.move('F1', 'RESOLVED', 'bob', 'rechecked')
        self.assertEqual(led.unresolved(), [])
        led.move('F1', 'REOPENED', 'bob', 'regression')
        self.assertEqual(led.unresolved(), ['F1'])
        led.add('F2', {}, duplicate_of='F1')
        led.move('F2', 'DEFERRED', 'a', 'later')
        self.assertIn('F2', led.unresolved())
        self.assertEqual(len(led.history), 8)


if __name__ == '__main__':
    unittest.main()
