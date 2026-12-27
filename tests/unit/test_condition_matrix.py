from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import condition_matrix as cm

BOOL30 = [dict(name=f'S{i}', values=[0, 1]) for i in range(30)]
FIFO = [dict(name='Full', values=[0, 1]), dict(name='RD_REQ', values=[0, 1]), dict(name='WR_REQ', values=[0, 1])]


class MatrixTests(unittest.TestCase):
    def test_t29_two_to_30_is_lazy_and_exact(self):
        p = cm.page(BOOL30, 0, 3)
        self.assertEqual(p['totalAll'], '1073741824')
        self.assertEqual(len(p['rows']), 3)
        self.assertEqual(p['rows'][1]['conditions']['S29'], 1)
        last = cm.page(BOOL30, 2 ** 30 - 1, 5)
        self.assertEqual((len(last['rows']), last['next']), (1, None))

    def test_t30_filter_keeps_denominator(self):
        p = cm.page(FIFO, 0, 100, fixed=dict(Full=1))
        self.assertEqual((p['totalAll'], p['totalFiltered'], len(p['rows'])), ('8', '4', 4))
        self.assertTrue(all(r['conditions']['Full'] == 1 for r in p['rows']))
        self.assertEqual(cm.totals(FIFO, dict(Full=1)), dict(all='8', filtered='4'))
        with self.assertRaises(ValueError):
            cm.page(FIFO, 0, 1, fixed=dict(Full=7))

    def test_unknown_is_not_run_never_complete(self):
        rows = cm.page(FIFO, 0, 100)['rows']
        self.assertEqual({r['state'] for r in rows}, {'NOT_RUN'})
        self.assertEqual(len(rows), 8)

    def test_t32_axis_reorder_keeps_meaning(self):
        a = cm.page(FIFO, 0, 100)['rows']
        b = cm.page(FIFO, 0, 100, order=['WR_REQ', 'Full', 'RD_REQ'])['rows']
        self.assertNotEqual([r['conditions'] for r in a], [r['conditions'] for r in b])
        self.assertEqual(sorted(cm.key(r['conditions']) for r in a), sorted(cm.key(r['conditions']) for r in b))
        with self.assertRaises(ValueError):
            cm.page(FIFO, 0, 1, order=['Full'])

    def test_t31_aggregate_breakdown(self):
        s = {cm.key(dict(Full=1, RD_REQ=1, WR_REQ=1)): 'PARTIAL', cm.key(dict(Full=0, RD_REQ=0, WR_REQ=0)): 'STALE'}
        g = {x['value']: x for x in cm.aggregate(FIFO, 'Full', s)}
        self.assertEqual(g[1]['breakdown']['PARTIAL'], '1')
        self.assertEqual(g[1]['breakdown']['NOT_RUN'], '3')
        self.assertEqual(g[0]['breakdown']['STALE'], '1')
        self.assertEqual(sum(int(v) for v in g[0]['breakdown'].values()), int(g[0]['total']))
        self.assertEqual(len(cm.aggregate(FIFO, 'Full', s, fixed=dict(Full=1))), 1)

    def test_invalid_inputs(self):
        for bad in ((-1, 1), (0, 0), (0, 101), (9, 1)):
            with self.assertRaises(ValueError, msg=bad):
                cm.page(FIFO, *bad)
        with self.assertRaises(ValueError):
            cm.page([], 0, 1)
        with self.assertRaises(ValueError):
            cm.page(FIFO, 0, 1, states={cm.key(dict(Full=0, RD_REQ=0, WR_REQ=0)): 'PASS'})


if __name__ == '__main__':
    unittest.main()
