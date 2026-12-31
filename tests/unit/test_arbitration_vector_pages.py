import unittest

from arbitration_exploration import decision_vector_page


class ArbitrationVectorTests(unittest.TestCase):
    def test_page_covers_masks_without_choosing_priority(self):
        page = decision_vector_page('S', 'P', 3, [0, 2], start=60, size=10)
        self.assertEqual((page['total'], page['nextOrdinal']), ('64', None))
        self.assertEqual([(r['requestMask'], r['pointer'], r['lock'], r['ready']) for r in page['rows']],
                         [(7, 2, False, False), (7, 2, False, True),
                          (7, 2, True, False), (7, 2, True, True)])
        self.assertTrue(all(r['expectedGrant'] is None and not r['verified'] for r in page['rows']))

    def test_large_mask_space_and_invalid_pointer_values(self):
        page = decision_vector_page('S', 'P', 128, [0], start=(1 << 130) - 1, size=1)
        self.assertEqual(page['rows'][0]['requestMask'], str((1 << 128) - 1))
        self.assertEqual(page['rows'][0]['requestMaskDecimal'], str((1 << 128) - 1))
        for pointers in ([], [0, 0], [3], [True]):
            with self.assertRaises(ValueError):
                decision_vector_page('S', 'P', 3, pointers)

    def test_instance_and_requester_order_are_part_of_vector_identity(self):
        a = decision_vector_page('S', 'P', 2, [0], instance_id='top.a', requester_ids=['cpu', 'dma'])
        b = decision_vector_page('S', 'P', 2, [0], instance_id='top.a', requester_ids=['dma', 'cpu'])
        c = decision_vector_page('S', 'P', 2, [0], instance_id='top.b', requester_ids=['cpu', 'dma'])
        self.assertEqual(len({p['rows'][0]['id'] for p in (a, b, c)}), 3)
        with self.assertRaises(ValueError):
            decision_vector_page('S', 'P', 2, [0], instance_id='top.a', requester_ids=['cpu', 'cpu'])
