from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ras_contract as ras


class GuaranteeScopeTests(unittest.TestCase):
    def setUp(self):
        self.protection = dict(id='P', dataBits=8, checkBits=4, protectedRefs=['data'], codeKind='SECDED',
                               guaranteedCorrection=1, guaranteedDetection=2)
        self.injection = dict(targetRef='P', point='after_store', bitPositions=[1])

    def test_outside_guarantee_cannot_fail_on_mismatched_observation(self):
        out = ras.evaluate_case(self.protection, dict(self.injection, bitPositions=[1, 2, 3]),
                                expectations=dict(correction='yes'), observed=dict(correction='no'))
        self.assertEqual(out['verdict'], 'unknown')
        self.assertEqual(out['aspects']['correction']['status'], 'unknown')

    def test_invalid_injection_does_not_compare_as_valid(self):
        out = ras.evaluate_case(self.protection, dict(self.injection, bitPositions=[1, 1]),
                                expectations=dict(irq=1), observed=dict(irq=0))
        self.assertEqual(out['verdict'], 'unknown')
        self.assertEqual(out['aspects']['irq']['status'], 'unknown')

    def test_current_in_guarantee_mismatch_still_fails(self):
        out = ras.evaluate_case(self.protection, self.injection, expectations=dict(irq=1), observed=dict(irq=0))
        self.assertEqual(out['verdict'], 'fail')
