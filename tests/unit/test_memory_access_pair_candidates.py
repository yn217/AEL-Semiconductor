import unittest

from memory_exploration import access_pair_candidate


class MemoryAccessPairTests(unittest.TestCase):
    def setUp(self):
        self.memory = dict(depth=4, width=8, bankCount=2, addressMapping=[0, 1, 0, 1],
                           snapshot='S', profile='P', ports=[dict(id='a', kind='rw', domainRef='A'),
                                                            dict(id='b', kind='rw', domainRef='B')])

    def test_bank_and_mask_relations_do_not_imply_common_edge(self):
        first = dict(portRef='a', op='write', address=0, mask=0x0f)
        second = dict(portRef='b', op='write', address=2, mask=0xf0)
        case = access_pair_candidate(self.memory, first, second)
        self.assertEqual(case['relation'], dict(address='same_bank_different_address', mask='disjoint'))
        self.assertEqual(case['timing'], 'unknown')
        self.assertEqual(case['expectedDefinition'], 'unknown')
        self.assertTrue(case['obligationRefs'])
        second.update(address=1, mask=0x03)
        case = access_pair_candidate(self.memory, first, second)
        self.assertEqual(case['relation'], dict(address='different_bank', mask='overlap'))

    def test_missing_mapping_and_invalid_port(self):
        memory = {k: v for k, v in self.memory.items() if k != 'addressMapping'}
        first = dict(portRef='a', op='read', address=0)
        second = dict(portRef='b', op='write', address=1)
        self.assertEqual(access_pair_candidate(memory, first, second)['relation']['address'], 'unknown_bank')
        with self.assertRaises(ValueError):
            access_pair_candidate(memory, first, dict(second, portRef='a'))
