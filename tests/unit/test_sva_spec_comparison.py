import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.parsers.sva_assertion import compare_spec_syntax
from sael.verification.sva_adapter import inspect_bytes
from sael.verification.sva_project_view import attach


class SvaSpecComparisonTest(unittest.TestCase):
    def setUp(self):
        self.page = inspect_bytes(b'module m(input logic clk, rst, a, b); '
            b'A: assert property (@(posedge clk) disable iff (rst) a |=> b); endmodule')
        self.row = self.page['items'][0]
        self.spec = dict(kind='assert', operator='|=>', antecedent='a', consequent='b', clock='@ (posedge clk)', disable_iff='disable iff(rst)',
            sample_phase='preponed_sampled_values', sourceAnchorRefs=['SPEC-A'], checkpointRef='CP-A')

    def test_syntax_match_mismatch_and_unknown_are_independent_of_pass(self):
        result = compare_spec_syntax(self.row, self.spec)
        self.assertEqual(result['status'], 'match')
        self.assertFalse(result['autoPass'])
        result = compare_spec_syntax(self.row, dict(self.spec, operator='|->', clock='@(negedge clk)'))
        self.assertEqual([c['field'] for c in result['checks'] if c['status'] == 'mismatch'], ['operator', 'clock'])
        result = compare_spec_syntax(self.row, dict(self.spec, consequent='other'))
        self.assertEqual(result['status'], 'mismatch')
        self.assertEqual(next(c for c in result['checks'] if c['field'] == 'consequent')['status'], 'mismatch')
        self.assertEqual(compare_spec_syntax(self.row, dict(self.spec, sourceAnchorRefs=[]))['status'], 'unknown')
        self.assertEqual(compare_spec_syntax(self.row, self.spec, syntax_complete=False)['status'], 'unknown')

    def test_missing_fields_and_named_reference_are_unknown(self):
        spec = dict(self.spec)
        del spec['disable_iff']
        self.assertEqual(compare_spec_syntax(self.row, spec)['status'], 'unknown')
        page = inspect_bytes(b'module m(input logic clk); A: assert property (@(posedge clk) named_p); endmodule')
        result = compare_spec_syntax(page['items'][0], self.spec)
        self.assertEqual(next(c for c in result['checks'] if c['field'] == 'operator')['status'], 'unknown')

    def test_project_attachment_uses_exact_source_span_and_keeps_run_separate(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'analysis' / 'sva-attempts.json'
            path.parent.mkdir()
            entry = dict(artifactId='SV', span=self.row['span'], instance=dict(instanceRef='I', kind='assert'),
                         specContract=self.spec)
            path.write_text(json.dumps(dict(snapshotId='S', profileId='P', instances=[entry])), encoding='utf8')
            row = attach(self.page, d, 'SV', 'S', 'P')['items'][0]
            self.assertEqual(row['semanticComparisons'][0]['status'], 'match')
            self.assertEqual(row['assertionResults'][0]['status'], 'not_run')
            self.assertNotIn('semanticComparisons', attach(self.page, d, 'SV', 'OLD', 'P')['items'][0])


if __name__ == '__main__':
    unittest.main()
