from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import semiconductor_ir as ir


class ConnectionOwnershipTest(unittest.TestCase):
    def connect(self, **kw):
        return ir.connect('source', 'target', 8, 8, snapshot_id='s1', profile_id='p1', reason='generated', **kw)['connection']

    def test_declared_orientation_order_and_provenance_affect_identity(self):
        asc, desc = ir.declared_range(0, 7), ir.declared_range(7, 0)
        forward = self.connect(source_range=asc, target_range=desc)
        reverse = self.connect(source_range=asc, target_range=desc, order='reverse')
        other = self.connect(source_range=desc, target_range=desc)
        self.assertEqual(len({forward['id'], reverse['id'], other['id']}), 3)
        seg = reverse['bitMapping'][0]
        self.assertEqual(seg['sourceDeclaredRange'], dict(left=0, right=7))
        self.assertEqual(ir.segment_bit_pairs(seg)[0], (7, 0))
        self.assertNotEqual(forward['id'], self.connect(source_range=asc, target_range=desc,
                                                       source_spans=[dict(artifactId='A', start=0, end=1)])['id'])

    def test_unknown_and_invalid_widths_remain_distinct(self):
        for bad in (0, -1, False, '8'):
            with self.subTest(width=bad), self.assertRaises(ir.IRError):
                ir.connect('a', 'b', bad, 8, reason='generated', diagnostic_refs=['d'])
        out = ir.connect('a', 'b', None, 8, reason='generated', diagnostic_refs=['d'])
        self.assertEqual(out['connection']['bitMapping'], [])
        self.assertIsNone(out['connection']['conversion']['sourceWidth'])

    def test_unknown_dynamic_range_is_preserved_without_claiming_certainty(self):
        result = ir.dynamic_select('a', 2, 5, certainty='unknown', width=8)
        self.assertEqual(result['candidateRange'], dict(lsbOffset=2, msbOffset=5))
        self.assertEqual(result['certainty'], 'unknown')
        with self.assertRaises(ir.IRError):
            ir.dynamic_select('a', 2, None, certainty='unknown')

    def test_large_segments_and_invalid_declared_ranges(self):
        seg = ir.bit_segment('a', 'b', 0, 0, 10**12)
        overlap = ir.bit_segment('c', 'b', 0, 10**12 - 1, 1)
        self.assertEqual(ir.validate_bit_mapping([seg, overlap])[0]['rule'], 'overlap')
        self.assertEqual(ir.validate_bit_mapping([dict(seg, sourceDeclaredRange=dict(left=3, right=0))])[0]['rule'], 'segment')

    def test_mapping_sweep_handles_unsorted_intervals(self):
        segments = [ir.bit_segment('a', 'b', 0, i * 2, 2) for i in reversed(range(2000))]
        self.assertEqual(ir.validate_bit_mapping(segments), [])
        segments.append(ir.bit_segment('c', 'b', 0, 1999, 2))
        self.assertEqual(ir.validate_bit_mapping(segments)[-1]['index'], 2000)
