import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import _task_slice_position_lookup, order_rtl_proposals
from task_router import ContextSlice, TaskRequest


class CheckpointSlicePositions(unittest.TestCase):
    def test_dense_shuffled_ranges_and_forgery(self):
        refs = tuple(ContextSlice('ART-RTL', f'RTL-{i:08d}', i, i + 1, 'a' * 64)
                     for i in reversed(range(4096)))
        task = TaskRequest('TASK', 'propose_rtl_links', 'IP', 'snapshot', 'default', refs)
        lookup = _task_slice_position_lookup(task)
        self.assertEqual(lookup(refs[0]), 0)
        self.assertEqual(lookup(refs[-1]), 4095)
        with self.assertRaises(KeyError):
            lookup(replace(refs[0], digest='b' * 64))
        with self.assertRaises(KeyError):
            lookup(replace(refs[0], range_id='RTL-99999999'))
        def proposal(range_id):
            return {'to': {'id': 'ART-RTL'}, 'extensions': {'rangeId': range_id}}
        proposals = [proposal(refs[-1].range_id), proposal('UNKNOWN'), proposal(refs[0].range_id)]
        order_rtl_proposals(proposals, refs, task=task)
        self.assertEqual([p['extensions']['rangeId'] for p in proposals],
                         [refs[0].range_id, refs[-1].range_id, 'UNKNOWN'])

    def test_sparse_fallback(self):
        ref = ContextSlice('ART-RTL', 'CUSTOM', 0, 1, 'a' * 64)
        task = TaskRequest('TASK', 'propose_rtl_links', 'IP', 'snapshot', 'default', (ref,))
        self.assertEqual(_task_slice_position_lookup(task)(ref), 0)


if __name__ == '__main__':
    unittest.main()
