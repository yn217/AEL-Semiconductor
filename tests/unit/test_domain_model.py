"""#182 / L10: CDC/RDC domain and crossing classification on small fixtures (docs/40 CRD-D01..D05). Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import domain_model as dm

CLOCKS = {'A': dict(frequencyHz=100_000_000), 'B': dict(frequencyHz=100_000_000), 'C': dict(frequencyHz=50_000_000)}


def codes(findings):
    return [f['code'] for f in findings]


def crossing(**kw):
    base = dict(id='CX1', anchorRef='ANC-1', sourceClock='A', destClock='B', transfer='level', syncStages=2, specifiedStages=2)
    return dict(base, **kw)


class Domains(unittest.TestCase):
    def test_d01_same_frequency_is_not_synchronous_and_a_declared_async_is_kept(self):
        self.assertEqual(dm.relation(CLOCKS, [], 'A', 'B')['basis'], 'same_frequency_not_evidence')
        self.assertEqual(dm.relation(CLOCKS, [], 'A', 'B')['relation'], 'unknown')
        declared = [dict(id='REL1', anchorRef='ANC-R', a='B', b='A', relation='asynchronous')]       # order of a/b is irrelevant
        self.assertEqual(dm.relation(CLOCKS, declared, 'A', 'B'), dict(relation='asynchronous', basis='declared', id='REL1', anchorRef='ANC-R'))
        self.assertEqual(dm.relation(CLOCKS, [], 'A', 'A')['relation'], 'synchronous')
        self.assertEqual(dm.relation(CLOCKS, [], 'A', 'C')['basis'], 'undeclared')
        bogus = [dict(a='A', b='B', relation='phase_locked')]
        self.assertEqual(dm.relation(CLOCKS, bogus, 'A', 'B')['basis'], 'unrecognised_relation')

    def test_relation_is_per_mode(self):
        declared = [dict(a='A', b='B', relation='synchronous', mode='func'), dict(a='A', b='B', relation='asynchronous', mode='test')]
        self.assertEqual(dm.relation(CLOCKS, declared, 'A', 'B', 'func')['relation'], 'synchronous')
        self.assertEqual(dm.relation(CLOCKS, declared, 'A', 'B', 'test')['relation'], 'asynchronous')
        self.assertEqual(dm.relation(CLOCKS, declared, 'A', 'B', 'other')['relation'], 'unknown')

    def test_d02_two_versus_three_stage_difference_is_a_finding_not_a_verdict(self):
        asyn = [dict(a='A', b='B', relation='asynchronous')]
        found = dm.check_crossing(crossing(syncStages=2, specifiedStages=3), CLOCKS, asyn)
        self.assertEqual(codes(found), ['STAGE_MISMATCH'])
        self.assertEqual((found[0]['specified'], found[0]['structural'], found[0]['anchorRef']), (3, 2, 'ANC-1'))
        self.assertEqual(dm.check_crossing(crossing(), CLOCKS, asyn), [])               # matching stages: no finding, and no 'safe' claim
        self.assertIn('STAGES_UNKNOWN', codes(dm.check_crossing(crossing(syncStages=None), CLOCKS, asyn)))

    def test_d03_pulse_without_a_minimum_width_is_unguaranteed_and_multibit_is_not_coherent(self):
        asyn = [dict(a='A', b='B', relation='asynchronous')]
        self.assertIn('PULSE_TRANSFER_UNGUARANTEED', codes(dm.check_crossing(crossing(transfer='pulse'), CLOCKS, asyn)))
        self.assertNotIn('PULSE_TRANSFER_UNGUARANTEED', codes(dm.check_crossing(crossing(transfer='pulse', minPulseWidth=3), CLOCKS, asyn)))
        self.assertIn('MULTIBIT_INDEPENDENT_SYNC', codes(dm.check_crossing(crossing(transfer='multibit'), CLOCKS, asyn)))
        self.assertNotIn('MULTIBIT_INDEPENDENT_SYNC', codes(dm.check_crossing(crossing(transfer='multibit', coherent=True), CLOCKS, asyn)))
        self.assertIn('TRANSFER_KIND_UNKNOWN', codes(dm.check_crossing(crossing(transfer=None), CLOCKS, asyn)))
        self.assertIn('RECONVERGENCE_CANDIDATE', codes(dm.check_crossing(crossing(reconvergent=True), CLOCKS, asyn)))

    def test_unknown_relation_is_reported_and_synchronous_domains_need_no_sync_findings(self):
        self.assertIn('RELATION_UNKNOWN', codes(dm.check_crossing(crossing(), CLOCKS, [])))
        sync = [dict(a='A', b='B', relation='synchronous')]
        self.assertEqual(codes(dm.check_crossing(crossing(transfer='pulse', syncStages=None), CLOCKS, sync)), ['SYNCHRONOUS_DOMAINS'])

    def test_d04_reset_release_is_never_complete_while_the_destination_clock_is_stopped(self):
        reset = dict(id='RST1', anchorRef='ANC-RS', polarity='active_low', syncStages=2)
        self.assertEqual(codes(dm.check_reset_release(reset, CLOCKS, destination_clock_running=False)), ['RELEASE_PENDING_CLOCK_STOPPED'])
        self.assertEqual(codes(dm.check_reset_release(reset, CLOCKS, destination_clock_running=None)), ['RELEASE_UNKNOWN'])
        done = dm.check_reset_release(reset, CLOCKS, destination_clock_running=True)
        self.assertEqual((codes(done), done[0]['edges']), (['RELEASE_AFTER_EDGES'], 2))
        self.assertEqual(codes(dm.check_reset_release(dict(reset, polarity=None), CLOCKS, destination_clock_running=True)), ['POLARITY_UNKNOWN'])
        for stages in (None, 0, True, '2'):
            with self.subTest(stages=stages):
                self.assertEqual(codes(dm.check_reset_release(dict(reset, syncStages=stages), CLOCKS, destination_clock_running=True)),
                                 ['RELEASE_STAGES_UNKNOWN'])

    def test_d05_waiver_is_valid_only_for_this_snapshot_mode_and_before_its_expiry(self):
        waiver = dict(id='W1', anchorRef='ANC-W', snapshotId='S1', mode='func', expires='2027-01-01')
        self.assertEqual(dm.check_evidence(waiver, snapshot='S1', mode='func', today='2026-12-21')['valid'], True)
        self.assertEqual(dm.check_evidence(waiver, snapshot='S2', mode='func', today='2026-12-21')['problems'], ['SNAPSHOT_MISMATCH'])
        self.assertEqual(dm.check_evidence(waiver, snapshot='S1', mode='test', today='2026-12-21')['problems'], ['MODE_MISMATCH'])
        self.assertEqual(dm.check_evidence(waiver, snapshot='S1', mode='func', today='2027-01-02')['problems'], ['EXPIRED'])
        self.assertEqual(dm.check_evidence(waiver, snapshot='S1', mode='func', today='2027-01-01')['valid'], True)   # the expiry day itself
        self.assertEqual(dm.check_evidence(dict(waiver, expires=None), snapshot='S1', mode='func', today='2026-12-21')['problems'], ['EXPIRY_UNKNOWN'])

    def test_importing_a_report_is_not_the_analysis_succeeding_and_never_a_safety_claim(self):
        status = dm.import_status(True, None, [dict(ruleId='CDC-1')])
        self.assertEqual((status['imported'], status['analysisSucceeded'], status['safetyClaim']), (True, None, 'none'))
        self.assertIs(dm.import_status(True, False, [])['analysisSucceeded'], False)
        self.assertIs(dm.import_status(True, 'yes', [])['analysisSucceeded'], None)       # only a real boolean counts
        self.assertEqual(dm.import_status(False, True, [])['imported'], False)


    def test_review_missing_names_conflicts_and_mode_specificity_are_unknown_not_guessed(self):
        self.assertEqual(dm.relation(CLOCKS, [], None, None)['basis'], 'clock_missing')
        self.assertEqual(codes(dm.check_crossing(dict(id='x'), CLOCKS, []))[:1], ['RELATION_UNKNOWN'])
        self.assertIn('RELATION_UNKNOWN', codes(dm.check_crossing(dict(id='x', sourceClockk='A', destClock='A'), CLOCKS, [])))
        both = [dict(id='G', a='A', b='B', relation='synchronous'), dict(id='F', a='A', b='B', relation='asynchronous', mode='func')]
        self.assertEqual(dm.relation(CLOCKS, both, 'A', 'B', 'func')['relation'], 'asynchronous')   # specific mode beats generic
        self.assertEqual(dm.relation(CLOCKS, list(reversed(both)), 'A', 'B', 'func')['relation'], 'asynchronous')
        self.assertEqual(dm.relation(CLOCKS, both, 'A', 'B', 'other')['relation'], 'synchronous')    # falls back to the generic one
        clash = [dict(id='1', a='A', b='B', relation='asynchronous'), dict(id='2', a='A', b='B', relation='synchronous')]
        for order in (clash, list(reversed(clash))):
            result = dm.relation(CLOCKS, order, 'A', 'B')
            self.assertEqual((result['relation'], result['basis'], result['ids']), ('unknown', 'conflicting_declarations', ['1', '2']))
        self.assertEqual(dm.relation(CLOCKS, [dict(a=None, b='A', relation='synchronous')], 'A', None)['basis'], 'clock_missing')
        self.assertEqual(dm.relation(CLOCKS, [dict(a=None, b='A', relation='synchronous')], 'A', 'C')['basis'], 'undeclared')
        self.assertEqual(dm.relation(CLOCKS, [dict(a='A', b='B', relation='asynchronous', mode='func')], 'A', 'B', None)['relation'], 'unknown')
        self.assertEqual(dm.relation(CLOCKS, [dict(a='A', b='B', relation='asynchronous')], 'A', 'B', 'func')['relation'], 'asynchronous')

    def test_malformed_input_is_unknown_and_never_raises(self):
        self.assertEqual(dm.relation(None, ['x', 5], 'A', 'B')['relation'], 'unknown')
        self.assertEqual(dm.relation(CLOCKS, [], ['A'], 'B')['basis'], 'clock_missing')
        self.assertEqual(dm.relation({'A': 5, 'B': None}, [], 'A', 'B')['basis'], 'undeclared')
        self.assertEqual(dm.relation({'A': dict(frequencyHz=0), 'B': dict(frequencyHz=0)}, [], 'A', 'B')['basis'], 'undeclared')
        self.assertEqual(dm.relation({'A': dict(frequencyHz=True), 'B': dict(frequencyHz=True)}, [], 'A', 'B')['basis'], 'undeclared')
        self.assertEqual(dm.import_status(True, True, None)['diagnosticCount'], 0)
        for bad in (None, 5, 'x'):
            self.assertIn('RELATION_UNKNOWN', codes(dm.check_crossing(bad, CLOCKS, [])))
            self.assertEqual(codes(dm.check_reset_release(bad, CLOCKS, destination_clock_running=True)), ['POLARITY_UNKNOWN'])
            self.assertFalse(dm.check_evidence(bad, snapshot='S', mode='m', today='2026-12-21')['valid'])

    def test_waiver_dates_must_be_strict_iso_and_a_missing_snapshot_or_mode_never_matches(self):
        w = dict(snapshotId='S1', mode='func')
        for expires in ('2027-1-1', '2026-12-9', 'zzz', '2027-01-01T00:00:00', '', None, 20270101, '2027-13-01'):
            with self.subTest(expires=expires):
                self.assertEqual(dm.check_evidence(dict(w, expires=expires), snapshot='S1', mode='func', today='2026-12-21')['problems'],
                                 ['EXPIRY_UNKNOWN'])
        self.assertEqual(dm.check_evidence(dict(w, expires='2027-01-01'), snapshot='S1', mode='func', today='2027-1-2')['problems'], ['EXPIRY_UNKNOWN'])
        missing = dm.check_evidence(dict(expires='2099-01-01'), snapshot=None, mode=None, today='2026-12-21')
        self.assertEqual((missing['valid'], missing['problems']), (False, ['SNAPSHOT_MISMATCH', 'MODE_MISMATCH']))

    def test_clock_running_must_be_a_real_boolean_and_stage_values_are_type_checked(self):
        reset = dict(id='R', polarity='active_low', syncStages=2)
        for value in ('false', 'true', 0, 1, None):
            with self.subTest(value=value):
                self.assertEqual(codes(dm.check_reset_release(reset, CLOCKS, destination_clock_running=value)), ['RELEASE_UNKNOWN'])
        asyn = [dict(a='A', b='B', relation='asynchronous')]
        self.assertIn('STAGES_UNKNOWN', codes(dm.check_crossing(crossing(syncStages='2', specifiedStages=2), CLOCKS, asyn)))
        self.assertIn('STAGES_UNKNOWN', codes(dm.check_crossing(crossing(syncStages=0, specifiedStages=0), CLOCKS, asyn)))
        self.assertNotIn('STAGE_MISMATCH', codes(dm.check_crossing(crossing(syncStages=2, specifiedStages='3'), CLOCKS, asyn)))
        self.assertIn('PULSE_TRANSFER_UNGUARANTEED', codes(dm.check_crossing(crossing(transfer='pulse', minPulseWidth=0), CLOCKS, asyn)))

    def test_reconvergence_is_reported_even_for_a_declared_synchronous_pair(self):
        sync = [dict(a='A', b='B', relation='synchronous')]
        self.assertEqual(codes(dm.check_crossing(crossing(reconvergent=True), CLOCKS, sync)), ['SYNCHRONOUS_DOMAINS', 'RECONVERGENCE_CANDIDATE'])


if __name__ == '__main__':
    unittest.main()
