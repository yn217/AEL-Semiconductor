import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import extraction_eval as X


def G(n, **kw):
    return [dict({'id': f'G{i}', 'fields': ['condition', 'action']}, **kw) for i in range(n)]


def M(e, gs, ok=True, state='MATCHED'):
    return {'extracted': e, 'gold': gs, 'state': state,
            'fields': {g: {'condition': ok, 'action': True} for g in gs}}


class T(unittest.TestCase):
    def test_adjudicated_metrics_keep_unresolved_and_missing_units(self):
        result = X.evaluate([], [], [], metric_observations={
            'EVAL-009': dict(units=['u1', 'u2'], positive=['u1'], unresolved=['u2'])})
        self.assertEqual(len(result['metricDefinitions']), 30)
        self.assertEqual(result['metrics']['EVAL-009']['state'], 'UNRESOLVED')
        self.assertEqual(result['metrics']['EVAL-009']['upper'], 1)
        self.assertEqual(result['metrics']['EVAL-010']['state'], 'UNKNOWN')
        with self.assertRaises(X.EvalError):
            X.adjudicated_metric(dict(units=['u1'], positive=['u2']))

    def test_unassessed_evidence_is_not_removed_from_denominator(self):
        r = X.evaluate(G(2), [dict(id='E0', evidenceOk=True), dict(id='E1')],
                       [M('E0', ['G0']), M('E1', ['G1'])])
        evidence = r['metrics']['EVAL-020']
        self.assertEqual((evidence['denominator'], evidence['state']), (2, 'UNRESOLVED'))
        self.assertEqual((evidence['lower'], evidence['upper']), (.5, 1.0))

    def test_200_190_170(self):
        ext = [{'id': f'E{i}'} for i in range(190)]
        ms = [M(f'E{i}', [f'G{i}']) for i in range(170)]
        r = X.evaluate(G(200), ext, ms)
        m = r['metrics']
        self.assertEqual(r['counts'], {'tp': 170, 'fn': 30, 'fp': 20, 'unresolved': 0})
        self.assertAlmostEqual(m['EVAL-001']['value'], .85)
        self.assertAlmostEqual(m['EVAL-002']['value'], 170 / 190)
        self.assertAlmostEqual(m['EVAL-003']['value'], .8718, places=4)

    def test_zero_denominator_na(self):
        r = X.evaluate([], [], [])
        self.assertIsNone(r['metrics']['EVAL-001']['value'])
        self.assertEqual(r['metrics']['EVAL-003']['state'], 'NA')

    def test_unanswered_stays_in_denominator(self):
        r = X.evaluate(G(2), [{'id': 'E0'}], [M('E0', ['G0'])])
        self.assertEqual(r['metrics']['EVAL-001']['value'], .5)
        self.assertEqual(r['answeredOnlyRecall']['value'], 1.0)
        self.assertEqual(r['unanswered'], ['G1'])

    def test_partial_condition_not_full_tp_but_field_credit(self):
        r = X.evaluate(G(1), [{'id': 'E0'}], [M('E0', ['G0'], ok=False)])
        self.assertEqual(r['counts']['tp'], 0)
        self.assertEqual(r['metrics']['EVAL-006']['value'], 1.0)
        self.assertEqual(r['metrics']['EVAL-004']['value'], 0.0)
        self.assertEqual(r['metrics']['EVAL-002']['value'], 0.0)

    def test_duplicate_does_not_add_tp(self):
        r = X.evaluate(G(1), [{'id': 'E0'}, {'id': 'E1'}], [M('E0', ['G0']), M('E1', ['G0'])])
        self.assertEqual(r['counts']['tp'], 1)
        self.assertEqual(r['metrics']['EVAL-025']['value'], .5)
        self.assertEqual(r['metrics']['EVAL-002']['value'], .5)

    def test_one_to_n_and_n_to_m(self):
        r = X.evaluate(G(2), [{'id': 'E0'}], [M('E0', ['G0', 'G1'])])
        self.assertEqual(r['counts']['tp'], 2)
        r = X.evaluate(G(2), [{'id': 'E0'}, {'id': 'E1'}],
                       [M('E0', ['G0']), M('E1', ['G1']), M('E1', ['G0'])])
        self.assertEqual(r['counts']['tp'], 2)

    def test_unsupported_inference(self):
        r = X.evaluate(G(1), [{'id': 'E0'}, {'id': 'E1', 'unsupported': True}], [M('E0', ['G0'])])
        self.assertEqual(r['metrics']['EVAL-023']['value'], .5)
        self.assertEqual(r['metrics']['EVAL-002']['value'], .5)

    def test_ambiguous_bounds(self):
        r = X.evaluate(G(2), [{'id': 'E0'}], [M('E0', ['G0'], state='AMBIGUOUS')])
        m = r['metrics']['EVAL-001']
        self.assertEqual((m['lower'], m['upper'], m['state']), (0.0, 0.5, 'UNRESOLVED'))
        self.assertEqual(r['counts']['fn'], 1)

    def test_critical_blocker_not_offset(self):
        gold = G(10)
        gold[0]['severity'] = 'critical'
        ms = [M(f'E{i}', [f'G{i}']) for i in range(1, 10)]
        r = X.evaluate(gold, [{'id': f'E{i}'} for i in range(1, 10)], ms)
        self.assertEqual(r['blockers'], ['G0'])
        self.assertEqual(X.gate(r, min_f1=.5)['blocker'], 'FAIL')
        self.assertEqual(X.gate(r)['minimum'], 'UNDECIDED')

    def test_unknown_ids_rejected(self):
        with self.assertRaises(X.EvalError):
            X.evaluate(G(1), [{'id': 'E0'}], [M('E0', ['GX'])])

    def test_aggregate_failed_run_kept_and_micro_macro_differ(self):
        rs = [{'docId': 'a', 'ip': 'FIFO', 'numerator': 90, 'denominator': 100},
              {'docId': 'b', 'ip': 'DMA', 'numerator': 1, 'denominator': 2},
              {'docId': 'c', 'ip': 'DMA', 'status': 'FAILED', 'numerator': 0, 'denominator': 10}]
        a = X.aggregate(rs)
        self.assertEqual(a['failedRuns'], ['c'])
        self.assertAlmostEqual(a['micro']['value'], 91 / 112)
        self.assertAlmostEqual(a['macroByIp']['DMA'], .25)
        self.assertNotAlmostEqual(a['micro']['value'], a['macro'])

    def test_paired_and_stats(self):
        p = X.paired_diff({'a': .5, 'b': .6, 'x': 1}, {'a': .7, 'b': .6, 'y': 1})
        self.assertEqual(p['unpaired'], ['x', 'y'])
        self.assertAlmostEqual(p['mean'], .1)
        self.assertEqual(X.run_stats([1, 2, 3])['median'], 2)

    def test_holdout_isolation_and_gold_hidden(self):
        with self.assertRaises(X.EvalError):
            X.check_split_isolation({'dev': ['S1'], 'holdout': ['S1']})
        self.assertTrue(X.check_split_isolation({'dev': ['S1'], 'holdout': ['S2']}))
        v = X.target_view({'doc': 'x', 'gold': [1], 'items': [{'mutations': 1, 't': 2}]})
        self.assertEqual(v, {'doc': 'x', 'items': [{'t': 2}]})

    def test_manifest_reproducible_and_hash_sensitive(self):
        a = X.manifest('s', [1], {'c': 1}, {}, 'raw')
        self.assertEqual(a, X.manifest('s', [1], {'c': 1}, {}, 'raw'))
        self.assertNotEqual(a['goldHash'], X.manifest('s', [2], {'c': 1}, {}, 'raw')['goldHash'])
        self.assertEqual(a['resources'], 'UNKNOWN')


if __name__ == '__main__':
    unittest.main()
