"""#319: docs/40 acceptance CRD-AT-01 and CRD-D01..D05 as normal/fault pairs. Expected values come from the spec text (docs/40 s2-s4, s6, s8.5), not from library output."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import domain_model as dm
import clock_reset_domain as crd

CLOCKS = {'A': dict(frequencyHz=100_000_000), 'B': dict(frequencyHz=100_000_000), 'C': dict(frequencyHz=100_000_000)}
ASYNC_AB = [dict(id='R1', anchorRef='ANC-R1', a='A', b='B', relation='asynchronous')]
SYNC_AB = [dict(id='R2', anchorRef='ANC-R2', a='A', b='B', relation='synchronous')]


def codes(findings):
    return [f['code'] for f in findings]


def cx(**kw):
    return dict(dict(id='CX1', anchorRef='ANC-CX1', sourceClock='A', destClock='B', transfer='level', syncStages=2, specifiedStages=2), **kw)


class ClockResetDomainAcceptance(unittest.TestCase):
    def test_conflicting_modes_and_missing_stage_evidence_never_prove_safety(self):
        clocks = [dict(clockRef=c, frequencyHz=100, modes=['func']) for c in ('A', 'B')]
        relations = [dict(a='A', b='B', mode='func', relation='sync'),
                     dict(a='B', b='A', mode='func', relation='async')]
        self.assertEqual(crd.check_domain_relations(clocks, relations)[0]['relation'], 'unknown')
        self.assertEqual(crd.check_synchronizer(dict(specStages=3, rtlStages=2))['structureMatch'], 'mismatch')
        self.assertEqual(crd.check_synchronizer(dict(specStages=2, rtlStages=2))['safety'], 'not_proven')
        self.assertEqual(crd.check_reset_deassert(dict(syncStages='unknown', targetClockRunning=True))['completion'], 'unknown')

    def test_at01_same_frequency_domains_are_distinguished_by_declaration(self):
        self.assertEqual(dm.relation(CLOCKS, ASYNC_AB, 'A', 'B')['relation'], 'asynchronous')
        self.assertEqual(dm.relation(CLOCKS, SYNC_AB, 'A', 'B')['relation'], 'synchronous')
        self.assertEqual(dm.relation(CLOCKS, [], 'A', 'B')['relation'], 'unknown')
        self.assertIn('RELATION_UNKNOWN', codes(dm.check_crossing(cx(), CLOCKS, [])))
        self.assertEqual(codes(dm.check_crossing(cx(), CLOCKS, SYNC_AB)), ['SYNCHRONOUS_DOMAINS'])

    def test_d01_declared_async_is_kept_and_its_absence_is_detected(self):
        self.assertEqual(dm.check_crossing(cx(), CLOCKS, ASYNC_AB), [])
        self.assertEqual(dm.relation(CLOCKS, ASYNC_AB, 'B', 'A')['anchorRef'], 'ANC-R1')
        self.assertEqual(dm.relation(CLOCKS, ASYNC_AB, 'A', 'C')['relation'], 'unknown')
        self.assertEqual(dm.relation(CLOCKS, ASYNC_AB, 'A', 'B', 'test')['relation'], 'asynchronous')

    def test_d02_stage_difference_is_diagnosed_only_when_stages_differ(self):
        self.assertEqual(dm.check_crossing(cx(syncStages=2, specifiedStages=2), CLOCKS, ASYNC_AB), [])
        self.assertEqual(dm.check_crossing(cx(syncStages=3, specifiedStages=3), CLOCKS, ASYNC_AB), [])
        for structural, specified in ((2, 3), (3, 2)):
            found = dm.check_crossing(cx(syncStages=structural, specifiedStages=specified), CLOCKS, ASYNC_AB)
            self.assertEqual(codes(found), ['STAGE_MISMATCH'])
            self.assertEqual((found[0]['structural'], found[0]['specified']), (structural, specified))

    def test_d03_pulse_without_width_is_unguaranteed(self):
        self.assertEqual(codes(dm.check_crossing(cx(transfer='pulse'), CLOCKS, ASYNC_AB)), ['PULSE_TRANSFER_UNGUARANTEED'])
        self.assertEqual(dm.check_crossing(cx(transfer='pulse', minPulseWidth=2), CLOCKS, ASYNC_AB), [])
        self.assertEqual(codes(dm.check_crossing(cx(transfer='pulse', minPulseWidth=None), CLOCKS, ASYNC_AB)), ['PULSE_TRANSFER_UNGUARANTEED'])

    def test_d04_release_with_stopped_clock_is_not_inferred_complete(self):
        reset = dict(id='RST1', anchorRef='ANC-RS', polarity='active_low', syncStages=2)
        running = dm.check_reset_release(reset, CLOCKS, destination_clock_running=True)
        self.assertEqual((codes(running), running[0]['edges']), (['RELEASE_AFTER_EDGES'], 2))
        stopped = dm.check_reset_release(reset, CLOCKS, destination_clock_running=False)
        self.assertEqual(codes(stopped), ['RELEASE_PENDING_CLOCK_STOPPED'])
        self.assertNotIn('edges', stopped[0])
        self.assertEqual(codes(dm.check_reset_release(reset, CLOCKS, destination_clock_running=None)), ['RELEASE_UNKNOWN'])

    def test_at04_release_order_declared_is_accepted_and_undeclared_is_unknown(self):
        declared = [dict(id='RST1', destClock='B', releaseOrder=1), dict(id='RST2', destClock='B', releaseOrder=2)]
        self.assertEqual(dm.check_release_order(declared), [])
        undeclared = [dict(id='RST1', destClock='B', releaseOrder=1), dict(id='RST2', destClock='B')]
        self.assertEqual(codes(dm.check_release_order(undeclared)), ['RELEASE_ORDER_UNKNOWN'])
        self.assertEqual(dm.check_release_order(undeclared)[0]['ids'], ['RST1', 'RST2'])

    def test_d05_waiver_valid_then_each_mismatch_is_reported(self):
        w = dict(id='W1', anchorRef='ANC-W', snapshotId='S1', mode='func', expires='2027-01-01')
        ok = dm.check_evidence(w, snapshot='S1', mode='func', today='2026-12-22')
        self.assertEqual((ok['valid'], ok['problems']), (True, []))
        cases = [(dict(snapshot='S2', mode='func', today='2026-12-22'), ['SNAPSHOT_MISMATCH']),
                 (dict(snapshot='S1', mode='test', today='2026-12-22'), ['MODE_MISMATCH']),
                 (dict(snapshot='S1', mode='func', today='2027-01-02'), ['EXPIRED']),
                 (dict(snapshot='S2', mode='test', today='2027-01-02'), ['SNAPSHOT_MISMATCH', 'MODE_MISMATCH', 'EXPIRED'])]
        for kw, problems in cases:
            with self.subTest(problems=problems):
                r = dm.check_evidence(w, **kw)
                self.assertEqual((r['valid'], r['problems']), (False, problems))


if __name__ == '__main__':
    unittest.main()
