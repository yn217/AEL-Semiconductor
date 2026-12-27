from copy import deepcopy
import unittest

from sael.core import elaborated_design as design
from sael.core.connectivity_contract_review import review_connectivity

SOURCE = ('module top(input clk, input rst_n, input en, input d, output reg q, output w);\n'
          'assign w = d;\n'
          'always_ff @(posedge clk or negedge rst_n) if (!rst_n) q <= 1\'b0; else if (en) q <= d;\n'
          'endmodule\n')


def connection(text='a', **changes):
    row = dict(port='p', direction='input', state='connected', actualText=text, formalWidth=4)
    row.update(changes)
    return design.connection_ir(row, {'a': (3, 0), 'b': (7, 0)}, {'a': 4, 'b': 8})


class ConnectivityContractReviewTests(unittest.TestCase):
    def test_connections_and_structural_process_roles(self):
        conn = connection('{a, b[3:0]}', formalWidth=8)
        result = review_connectivity([conn], design.extract_processes(SOURCE), SOURCE, ('s', 'p'), ('s', 'p'))
        self.assertEqual(result['status'], 'unknown')  # Reset literal/load extraction remains conservative.
        self.assertEqual(result['diagnostics'], [])
        self.assertEqual(result['propagation'], 'structural_only')
        kinds = {p['statementKind'] for p in result['processes']}
        self.assertIn('continuous_assign', kinds)
        self.assertIn('nonblocking_assign', kinds)
        self.assertTrue(any('reset' in p['spans'] for p in result['processes']))
        self.assertEqual(result['dependencies']['ordering'], 'unspecified')
        simple = 'module t(input a, output w); assign w = a; endmodule\n'
        checked = review_connectivity([conn], design.extract_processes(simple), simple, 1, 1)
        self.assertEqual(checked['status'], 'reviewed')

    def test_unknown_direction_dynamic_and_invalid_mapping(self):
        dynamic = connection('b[i]')
        unsupported = connection(direction='inout')
        self.assertNotEqual(dynamic['certainty'], 'exact')
        self.assertNotEqual(unsupported['certainty'], 'exact')
        review = review_connectivity([dynamic, unsupported], [], SOURCE, 1, 1)
        self.assertEqual(review['status'], 'unknown')
        bad = deepcopy(connection()); bad['bitMapping'][0]['sourceEndpointId'] = 'missing'
        review = review_connectivity([bad], [], SOURCE, 1, 1)
        self.assertIn('INVALID_BIT_MAPPING', [d['code'] for d in review['diagnostics']])

    def test_span_and_scope_mismatch(self):
        processes = design.extract_processes(SOURCE)
        processes[0]['lhs']['text'] = 'other'
        result = review_connectivity([], processes, SOURCE, 1, 1)
        self.assertIn('SOURCE_SPAN_MISMATCH', [d['code'] for d in result['diagnostics']])
        self.assertEqual(review_connectivity([], [], SOURCE, ('s', 'p'), ('s', 'q'))['status'], 'unknown')
