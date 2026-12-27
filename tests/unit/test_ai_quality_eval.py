from pathlib import Path
import json, sys, unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ai_quality_eval as q


class QualityEvalTests(unittest.TestCase):
    def test_contract_cases_qa_d01_d02(self):
        d = json.loads((ROOT / 'tests/contracts/ai-harness-cases.json').read_text(encoding='utf8'))
        n = 0
        for c in d['cases']:
            if c['id'] in ('QA-D01', 'QA-D02'):
                n += 1
                r = q.role_recall(c['input']['requiredRoles'], c['input']['detectedRoles'])
                self.assertEqual((r['numerator'], r['denominator']), (c['expected']['numerator'], c['expected']['denominator']))
        self.assertEqual(n, 2)

    def test_recall_unchanged_by_duplicates(self):
        self.assertEqual(q.role_recall(['a', 'b'], ['a']), q.role_recall(['a', 'b'], ['a', 'a', 'a']))
        self.assertEqual(q.duplicates(['a', 'a', 'b']), 1)

    def test_empty_gold_is_na(self):
        self.assertIsNone(q.role_recall([], ['x'])['rate'])
        self.assertIsNone(q.precision([], ['x'])['rate'])

    def test_false_alarm_on_control(self):
        r = q.false_alarm_rate(['c1', 'c2'], ['c2', 'zz'])
        self.assertEqual((r['numerator'], r['denominator']), (1, 2))

    def test_gold_leak(self):
        self.assertEqual(q.leaked_gold('ctx has GOLD-7 inside', ['GOLD-7', 'GOLD-8']), ['GOLD-7'])
        self.assertEqual(q.leaked_gold('clean', ['GOLD-7']), [])

    def test_budget_stop_keeps_remaining(self):
        self.assertEqual(q.remaining(120, [f'T{i}' for i in range(50)] * 2), 70)

    def test_not_run_is_not_pass(self):
        self.assertEqual(q.run_status(False, True), 'not_run')
        self.assertEqual(q.run_status(True, True), 'pass')

    def test_baseline_comparison_same_gold_only(self):
        self.assertEqual(q.compare_runs(['a', 'b'], ['b', 'c'], 'g', 'g'), dict(new_false_alarms=['c'], improved=['a']))
        with self.assertRaises(ValueError):
            q.compare_runs([], [], 'g1', 'g2')

    def test_evaluate_counts_unprocessed_and_hallucination(self):
        gold = dict(cases=[dict(id='A', requiredRoles=['x', 'y']), dict(id='B', requiredRoles=['x']),
                           dict(id='N', control=True, requiredRoles=[])])
        r = q.evaluate(gold, dict(A=dict(roles=['x'], ids=['K1', 'BAD']), N=dict(roles=['x'])), known_ids=['K1'])
        self.assertEqual(r['unprocessed'], ['B'])
        self.assertEqual(r['cases'][0]['hallucinated'], ['BAD'])
        self.assertEqual(r['falseAlarm']['numerator'], 1)


if __name__ == '__main__':
    unittest.main()
