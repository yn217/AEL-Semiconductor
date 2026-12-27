"""#349: scoped acceptance using the independent extended-Hamming fixture oracle."""
import itertools
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/acceptance'))
from test_ras_contract_acceptance import PROT, inj, oracle
from sael.core import ras_contract as ras


class RasScopedAcceptance(unittest.TestCase):
    def test_46_AT_01(self):
        for data in range(16):
            self.assertEqual(oracle(data, []), ('no_error', data))
            for bit in range(8):
                self.assertEqual(oracle(data, [bit]), ('corrected', data))
                self.assertEqual(ras.evaluate_case(PROT, inj([bit]))['guarantee'], 'corrected')
            for bits in itertools.combinations(range(8), 2):
                self.assertEqual(oracle(data, bits)[0], 'detected_uncorrectable')
                self.assertEqual(ras.evaluate_case(PROT, inj(list(bits)))['guarantee'], 'detected_uncorrectable')

    def test_46_AT_02(self):
        bad = dict(inj([1]), targetRef='OTHER', anchorRef='ANC-1', span={'start': 3, 'end': 9})
        hit = next(f for f in ras.evaluate_case(PROT, bad)['findings'] if f['code'] == 'TARGET_NOT_PROTECTED')
        self.assertEqual((hit['anchorRef'], hit['span']), ('ANC-1', {'start': 3, 'end': 9}))
        overstated = ras.evaluate_case(dict(PROT, guaranteedCorrection=2), inj([0, 5]))['guarantee']
        self.assertNotEqual(overstated, oracle(10, [0, 5])[0])

    def test_46_AT_03(self):
        result = ras.evaluate_case(dict(PROT, guaranteedCorrection=None, guaranteedDetection=None), inj([1]))
        self.assertEqual(result['guarantee'], 'unknown')
        self.assertEqual(ras.scrub_write_priority(None)['status'], 'undefined')
        self.assertNotEqual(result['verdict'], 'pass')

    def test_46_AT_04(self):
        subprocess.run(['node', str(ROOT / 'tests/fixtures/ras_navigation_349.mjs')], check=True, cwd=ROOT)

    def test_46_AT_05(self):
        injection = dict(inj([1]), snapshotId='S1', profileId='P1')
        for snapshot, profile in (('S2', 'P1'), ('S1', 'P2')):
            result = ras.evaluate_case(PROT, injection, expectations={'correction': 'corrected'},
                                       observed={'correction': 'corrected', 'snapshotId': 'S1', 'profileId': 'P1'},
                                       snapshot=snapshot, profile=profile)
            self.assertEqual(result['verdict'], 'unknown')
            self.assertIn('EVIDENCE_STALE', [f['code'] for f in result['findings']])

    def test_RAS_D01(self):
        self.assertEqual(oracle(6, [2]), ('corrected', 6))
        self.assertEqual(ras.evaluate_case(PROT, inj([2]))['guarantee'], 'corrected')
        self.assertNotEqual(ras.evaluate_case(dict(PROT, guaranteedCorrection=0), inj([2]))['guarantee'], 'corrected')

    def test_RAS_D02(self):
        self.assertEqual(oracle(6, [1, 6])[0], 'detected_uncorrectable')
        self.assertEqual(ras.evaluate_case(PROT, inj([1, 6]))['guarantee'], 'detected_uncorrectable')
        self.assertNotEqual(ras.evaluate_case(dict(PROT, guaranteedDetection=1), inj([1, 6]))['guarantee'],
                            'detected_uncorrectable')

    def test_RAS_D03(self):
        triples = list(itertools.combinations(range(8), 3))
        self.assertTrue(any(oracle(6, bits)[1] not in (None, 6) for bits in triples))
        for bits in triples:
            result = ras.evaluate_case(PROT, inj(list(bits)))
            self.assertEqual((result['guarantee'], result['verdict']), ('outside_guarantee', 'unknown'))

    def test_RAS_D04(self):
        self.assertEqual(ras.scrub_write_priority(None), dict(status='undefined', winner=None))
        self.assertEqual(ras.scrub_write_priority('write'), dict(status='defined', winner='write'))
        with self.assertRaises(ValueError):
            ras.scrub_write_priority('either')

    def test_RAS_D05(self):
        good = ras.evaluate_case(PROT, inj([1]), observe_point='after_store')
        bad = ras.evaluate_case(PROT, inj([1]), observe_point='before_store')
        self.assertNotIn('INJECTION_OBSERVATION_MISMATCH', [f['code'] for f in good['findings']])
        self.assertIn('INJECTION_OBSERVATION_MISMATCH', [f['code'] for f in bad['findings']])


if __name__ == '__main__':
    unittest.main()
