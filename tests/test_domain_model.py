"""#182 / L10: CDC/RDC domain and crossing classification on small fixtures (docs/40 CRD-D01..D05). Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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


if __name__ == '__main__':
    unittest.main()
