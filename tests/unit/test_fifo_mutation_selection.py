import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_fifo_decisions import DATA_CONTROLS, MUTATIONS, RTL, input_digests, mutation_cases, run


class MutationSelectionTest(unittest.TestCase):
    def test_data_controls_are_opt_in_and_change_only_the_selected_source(self):
        raw = RTL.read_text(encoding='utf8')
        for name, (mode, before, after, failure, cycle) in DATA_CONTROLS.items():
            with self.subTest(name=name):
                self.assertEqual(raw.count(before), 1)
                cases = mutation_cases(raw, selected=[name])
                self.assertEqual(cases[1], (mode, raw.replace(before, after), failure))
                self.assertIn(cycle, (0, 7))

    def test_sva_defaults_to_baseline_without_behavioral_mutations(self):
        with patch('run_fifo_sim.prepare_sva'), \
                patch('run_fifo_decisions.mutation_cases', side_effect=AssertionError('mutation selected')), \
                patch('run_fifo_decisions.subprocess.run', side_effect=RuntimeError('version probe')):
            with self.assertRaisesRegex(RuntimeError, 'version probe'):
                run('verilator', 'make', sva=True)
        with self.assertRaises(ValueError):
            run('verilator', 'make', sva=True, mutation_ids=['DATA-ORDER'])
        with self.assertRaises(ValueError):
            run('verilator', 'make', sva_control=True, mutations=True)

    def test_input_fingerprints_include_both_scoreboards_and_optional_sva(self):
        inputs = input_digests()
        self.assertIn('tests/rtl/fifo_decision.cpp', inputs)
        self.assertIn('tests/rtl/fifo_verilator.cpp', inputs)
        self.assertIn('tests/contracts/fifo-decision-oracle.json', inputs)
        self.assertNotIn('examples/sync_fifo/verif/fifo_sva.sv', inputs)
        with_sva = input_digests(True)
        self.assertTrue(inputs.items() <= with_sva.items())
        self.assertIn('examples/sync_fifo/verif/fifo_sva.sv', with_sva)

    def test_selected_mutations_are_independent_and_deduplicated(self):
        raw = RTL.read_text(encoding='utf8')
        cases = mutation_cases(raw, selected=['MUT-02', 'MUT-02', 'MUT-06'])
        self.assertEqual([case[0] for case in cases], ['baseline', 'MUT-02', 'MUT-06'])
        self.assertEqual(cases[0][1], raw)
        for _, source, _ in cases[1:]:
            self.assertNotEqual(source, raw)

    def test_comment_shift_is_a_pass_control_with_only_comment_lines_added(self):
        raw = RTL.read_text(encoding='utf8')
        (mode, source, expected), = mutation_cases(raw, selected=['MUT-10'])[1:]
        self.assertEqual((mode, expected), ('MUT-10', None))
        self.assertEqual(source.count('// MUT-10 comment shift'), 10)
        self.assertEqual(source.split('\n', 10)[10], raw)

    def test_comment_shift_rejects_a_non_comment_change(self):
        raw = RTL.read_text(encoding='utf8')
        (_, source, _), = mutation_cases(raw, selected=['MUT-10'])[1:]
        changed = source.replace('wr_en && !full', 'wr_en && full', 1)
        self.assertNotEqual(changed, source)
        self.assertNotEqual('\n'.join(l for l in changed.split('\n') if not l.startswith('// MUT-10')),
                            raw)

    def test_catalog_and_invalid_selection(self):
        raw = RTL.read_text(encoding='utf8')
        self.assertEqual(len(mutation_cases(raw, all_mutations=True)), len(MUTATIONS) + 3)
        with self.assertRaises(ValueError):
            mutation_cases(raw, selected=['UNKNOWN'])
        with self.assertRaises(ValueError):
            mutation_cases(raw, selected=['MUT-01'], all_mutations=True)
        with self.assertRaises(ValueError):
            mutation_cases(raw + raw, selected=['MUT-01'])


if __name__ == '__main__':
    unittest.main()
