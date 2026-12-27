import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.elaborated_design import connection_ir


class EndpointBudgetTest(unittest.TestCase):
    def test_large_replication_does_not_expand_endpoints(self):
        row = dict(port='p', direction='input', state='connected', actualText='{1000000000{sig}}',
                   formalWidth=1000000000)
        result = connection_ir(row, signal_widths={'sig': 1})
        self.assertEqual(result['certainty'], 'unknown')
        self.assertEqual(result['reason'], 'endpoint_expansion_limit')
        self.assertEqual(result['sourceEndpoints'], [])

    def test_small_replication_still_maps(self):
        row = dict(port='p', direction='input', state='connected', actualText='{2{sig}}', formalWidth=2)
        result = connection_ir(row, signal_widths={'sig': 1})
        self.assertEqual(len(result['sourceEndpoints']), 2)
