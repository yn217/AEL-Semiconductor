from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import csr_model as csr


def reg(name, offset, count=1, stride=None, **extra):
    return dict(name=name, offsetBytes=offset, widthBits=32, count=count, strideBytes=stride, **extra)


class ArrayRulesTests(unittest.TestCase):
    def test_expanded_array_detects_collision_with_scalar(self):
        out = csr.check_register_arrays(0x1000, [reg('A', 0x10, 3, 8), reg('B', 0x20)])
        self.assertEqual(out['status'], 'invalid')
        self.assertEqual([e['offsetBytes'] for e in out['elements']], [0x1010, 0x1018, 0x1020, 0x1020])
        self.assertIn('OVERLAP', [f['code'] for f in out['findings']])

    def test_unknown_stride_and_budget_never_claim_complete(self):
        out = csr.check_register_arrays(0, [reg('A', 0, 3)])
        self.assertFalse(out['complete'])
        self.assertEqual(out['status'], 'partial')
        self.assertIsNone(out['remaining'])
        limited = csr.check_register_arrays(0, [reg('A', 0, 1000000, 4)], element_budget=2)
        self.assertEqual((limited['status'], limited['remaining']), ('partial', 999998))
        self.assertEqual(len(limited['elements']), 2)

    def test_profiles_are_resolved_independently_and_alias_is_explicit(self):
        regs = [reg('A', 0), reg('ALIAS', 0, aliasRef='A')]
        for base in (0, 0x10000):
            out = csr.check_register_arrays(base, regs)
            self.assertEqual(out['status'], 'resolved')
            self.assertEqual(out['elements'][0]['offsetBytes'], base)
            self.assertIn('DECLARED_ALIAS', [f['code'] for f in out['findings']])
        self.assertEqual(csr.check_register_arrays(None, regs)['status'], 'unknown')

    def test_zero_stride_detects_overlap(self):
        out = csr.check_register_arrays(0, [reg('A', 0, 2, 0)])
        self.assertEqual(out['status'], 'invalid')
