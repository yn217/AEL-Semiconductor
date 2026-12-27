"""Fixed pre-adoption EXT-114 controls against the existing mapping candidate."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import bit_mapping as bm


class FixedMappingCandidateTest(unittest.TestCase):
    def test_concat_reverse_extend_and_truncate(self):
        s = bm.segment
        cases = (
            ('concat', [s('lo', 'out', 0, 0, 4), s('hi', 'out', 0, 4, 4)],
             {'lo': 4, 'hi': 4, 'out': 8}, {'lo': '0011', 'hi': '1010'}, '10100011'),
            ('reverse', [s('a', 'out', 0, 0, 4, direction=bm.REVERSE)],
             {'a': 4, 'out': 4}, {'a': '1000'}, '0001'),
            ('sign extend', [s('a', 'out', 0, 0, 4)] +
             [s('a', 'out', 3, i, 1) for i in range(4, 8)],
             {'a': 4, 'out': 8}, {'a': '1010'}, '11111010'),
            ('zero extend', [s('a', 'out', 0, 0, 4), s(None, 'out', 0, 4, 4, constant=0)],
             {'a': 4, 'out': 8}, {'a': '1010'}, '00001010'),
            ('truncate', [s('a', 'out', 0, 0, 4)],
             {'a': 8, 'out': 4}, {'a': '10110010'}, '0010'),
        )
        for name, segments, widths, inputs, expected in cases:
            with self.subTest(name):
                findings = bm.check(segments, widths)
                self.assertEqual([f['kind'] for f in findings], ['source_unused'] if name == 'truncate' else [])
                self.assertEqual(bm.apply_bits(segments, 'out', widths['out'], inputs), expected)

    def test_declared_indices_and_reverse_composition(self):
        self.assertEqual([bm.declared_to_offset(0, 3, i) for i in range(4)], [3, 2, 1, 0])
        self.assertEqual([bm.declared_to_offset(3, 0, i) for i in range(4)], [0, 1, 2, 3])
        first = [bm.segment('a', 'm', 0, 0, 4, direction=bm.REVERSE)]
        second = [bm.segment('m', 'out', 1, 0, 2, direction=bm.REVERSE)]
        composed = bm.compose(first, second)
        self.assertEqual(bm.expand(composed), {('out', 0): ('a', 1), ('out', 1): ('a', 2)})

    def test_missing_width_holes_and_overlap_are_reported(self):
        seg = bm.segment('a', 'out', 0, 0, 4)
        unknown = bm.check([seg], {'a': None, 'out': 4})
        self.assertIn(('unknown_width', 'unknown'), [(f['kind'], f['certainty']) for f in unknown])
        self.assertIn('out_of_range', [f['kind'] for f in bm.check([seg], {'a': 2, 'out': 4})])
        self.assertIn('target_hole', [f['kind'] for f in bm.check([seg], {'a': 4, 'out': 5})])
        overlap = bm.segment('a', 'out', 0, 3, 1)
        self.assertIn('overlapping_target', [f['kind'] for f in bm.check([seg, overlap], {'a': 4, 'out': 4})])
        with self.assertRaises(ValueError):
            bm.apply_bits([seg], 'out', 5, {'a': '1010'})
