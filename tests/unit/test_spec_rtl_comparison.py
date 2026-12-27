from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from spec_rtl_comparison import compare_acceptance

RTL = Path(__file__).resolve().parents[2].joinpath('examples/sync_fifo/rtl/sync_fifo.sv').read_text(encoding='utf8')
AC = dict(id='AC-T', condition='rst_n && rd_en && empty', expected='rd_accept=0', timing='sample[clk]')
W = dict(rst_n=1, rd_en=1, empty=1, rd_accept=1)


class SpecRtlComparisonTest(unittest.TestCase):
    def test_four_statuses_on_fixed_fifo(self):
        self.assertEqual(compare_acceptance(AC, RTL, signal_widths=W)['status'], 'scoped_match')
        bad = dict(AC, expected='rd_accept=1')
        r = compare_acceptance(bad, RTL, signal_widths=W)
        self.assertEqual(r['status'], 'diff_candidate')
        self.assertIn('inputs', r['twoState'])
        self.assertEqual(compare_acceptance(AC, RTL, signal_widths=dict(W, rd_en=4))['status'], 'unknown')
        self.assertEqual(compare_acceptance(dict(AC, expected='rd_data is valid'), RTL)['status'], 'not_applicable')

    def test_mapping_and_missing_target(self):
        spec = dict(AC, expected='read_ok=0')
        self.assertEqual(compare_acceptance(spec, RTL, signal_widths=W)['status'], 'unknown')
        unapproved = {'read_ok': dict(rtl='rd_accept', approved=False)}
        self.assertEqual(compare_acceptance(spec, RTL, unapproved, W)['status'], 'unknown')
        approved = {'read_ok': dict(rtl='rd_accept', approved=True)}
        self.assertEqual(compare_acceptance(spec, RTL, approved, W)['status'], 'scoped_match')
        self.assertEqual(compare_acceptance(spec, RTL, {'read_ok': dict(rtl='rd_accept', approved='false')}, W)['status'], 'unknown')
        self.assertEqual(compare_acceptance(spec, RTL, {'read_ok': dict(rtl='bad;name', approved=True)}, W)['status'], 'unknown')

    def test_missing_widths_do_not_produce_a_match(self):
        self.assertEqual(compare_acceptance(AC, RTL)['status'], 'unknown')
        partial = dict(W)
        del partial['empty']
        self.assertEqual(compare_acceptance(AC, RTL, signal_widths=partial)['status'], 'unknown')
        self.assertEqual(compare_acceptance(AC, RTL, signal_widths=dict(W, empty=True))['status'], 'unknown')

    def test_mutation_pair_and_multiple_drivers(self):
        mutant = RTL.replace('assign rd_accept = rst_n && rd_en && !empty;', 'assign rd_accept = rst_n && rd_en;')
        self.assertNotEqual(mutant, RTL)
        self.assertEqual(compare_acceptance(AC, mutant, signal_widths=W)['status'], 'diff_candidate')
        dup = RTL + "\nassign rd_accept = 1'b0;\n"
        self.assertEqual(compare_acceptance(AC, dup, signal_widths=W)['status'], 'unknown')

    def test_non_assigned_target_not_applicable(self):
        self.assertEqual(compare_acceptance(dict(AC, expected='occupancy=0'), RTL)['status'], 'not_applicable')

    def test_non_code_cannot_supply_or_duplicate_a_driver(self):
        source = 'module m; string note = "assign rd_accept = 1;"; endmodule'
        self.assertNotEqual(compare_acceptance(AC, source, signal_widths=W)['status'], 'scoped_match')
        annotated = RTL.replace('module sync_fifo', '// assign rd_accept = 0;\nmodule sync_fifo')
        annotated = annotated.replace('logic [WIDTH-1:0] mem',
                                      'string note = "assign rd_accept = 0;";\n  logic [WIDTH-1:0] mem')
        self.assertEqual(compare_acceptance(AC, annotated, signal_widths=W)['status'], 'scoped_match')

    def test_unelaborated_scopes_and_macros_are_unknown(self):
        for source in (RTL + '\nmodule other; endmodule',
                       RTL.replace('assign rd_accept', '`ifdef ENABLE\n  assign rd_accept')
                          .replace('rst_n && rd_en && !empty;', 'rst_n && rd_en && !empty;\n`endif'),
                       RTL.replace('assign rd_accept', 'generate assign rd_accept')
                          .replace('rst_n && rd_en && !empty;', 'rst_n && rd_en && !empty; endgenerate')):
            with self.subTest(source=source[:60]):
                self.assertEqual(compare_acceptance(AC, source, signal_widths=W)['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
