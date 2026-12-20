import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_fifo_decisions import MUTATIONS, RTL, mutation_cases


class MutationSelectionTest(unittest.TestCase):
    def test_selected_mutations_are_independent_and_deduplicated(self):
        raw = RTL.read_text(encoding='utf8')
        cases = mutation_cases(raw, selected=['MUT-02', 'MUT-02', 'MUT-06'])
        self.assertEqual([case[0] for case in cases], ['baseline', 'MUT-02', 'MUT-06'])
        self.assertEqual(cases[0][1], raw)
        for _, source, _ in cases[1:]:
            self.assertNotEqual(source, raw)

    def test_catalog_and_invalid_selection(self):
        raw = RTL.read_text(encoding='utf8')
        self.assertEqual(len(mutation_cases(raw, all_mutations=True)), len(MUTATIONS) + 2)
        with self.assertRaises(ValueError):
            mutation_cases(raw, selected=['UNKNOWN'])
        with self.assertRaises(ValueError):
            mutation_cases(raw, selected=['MUT-01'], all_mutations=True)
        with self.assertRaises(ValueError):
            mutation_cases(raw + raw, selected=['MUT-01'])


if __name__ == '__main__':
    unittest.main()
