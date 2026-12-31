import unittest

from sael.analysis import high_order_exploration as high, high_order_expansion as expansion


class HighOrderExpansionTests(unittest.TestCase):
    def test_registered_axes_page_and_unknown_clock(self):
        record = high.build_record('S', ['a', 'b'], 'simultaneous_k', 4, 5)
        keys = [str(i) for i in range(4)]
        resources = {k: ['R'] for k in keys}
        times = {k: [dict(domain='clk', edge=0)] for k in keys}
        phases = {k: ['sample'] for k in keys}
        result = expansion.page(record, 0, resources=resources, times=times, phases=phases, limit=2)
        self.assertEqual((result['total'], result['next']), ('15', '2'))
        self.assertEqual(result['rows'][0]['transactionIdentity'], '0000')
        self.assertTrue(all(r['kind'] == 'same' for r in result['rows'][0]['resources']['relations']))
        times['1'] = [dict(domain='other', edge=0)]
        self.assertEqual(expansion.page(record, 0, resources=resources, times=times, phases=phases)['status'], 'unknown')
