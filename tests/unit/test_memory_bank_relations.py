from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import memory_contract as memory


class BankRelationTests(unittest.TestCase):
    def test_single_row_banks_have_no_distinct_same_bank_case(self):
        for mapping in ('low_interleave', 'high_partition'):
            model = dict(depth=4, width=8, bankCount=4, addressMapping=mapping,
                         ports=[dict(id='R', kind='r'), dict(id='W', kind='w')])
            relations = {r['addressRelation'] for r in memory.port_combinations(model)}
            self.assertEqual(relations, {memory.SAME, memory.OTHER_BANK})
            self.assertEqual(memory.address_relation(model, 0, 1), memory.OTHER_BANK)

    def test_multiple_rows_per_bank_keep_both_relations(self):
        model = dict(depth=8, width=8, bankCount=4, addressMapping='low_interleave',
                     ports=[dict(id='P', kind='rw')])
        relations = {r['addressRelation'] for r in memory.port_combinations(model)}
        self.assertEqual(relations, {memory.SAME, memory.SAME_BANK, memory.OTHER_BANK})
