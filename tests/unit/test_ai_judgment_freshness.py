from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ai_judgment_freshness import classify_late_answer, judgment_freshness, reask_candidate

J = {'id': 'J1', 'snapshot': 'S1', 'dependencies': {'spec': 'a', 'rtl': 'b', 'pattern': 'c'}}


class FreshnessTest(unittest.TestCase):
    def test_required_manifest_cannot_be_satisfied_by_partial_dependencies(self):
        record = dict(id='J', dependencies={'spec': 's'}, requiredInputs=('spec', 'rtl', 'pattern'))
        result = judgment_freshness(record, {'spec': 's', 'rtl': 'r', 'pattern': 'p'})
        self.assertEqual((result['state'], result['missing']), ('unknown', ['pattern', 'rtl']))
        record['previousVersion'] = True
        self.assertEqual(judgment_freshness(record, {'spec': 's'})['state'], 'stale')

    def test_fresh_control(self):
        cur = {'spec': 'a', 'rtl': 'b', 'pattern': 'c', 'layout': 'x'}
        self.assertEqual(judgment_freshness(J, cur)['state'], 'fresh')
        self.assertIsNone(reask_candidate(J, cur))

    def test_each_input_change_is_stale(self):
        for kind in ('spec', 'rtl', 'pattern'):
            cur = {'spec': 'a', 'rtl': 'b', 'pattern': 'c', kind: 'new'}
            r = judgment_freshness(J, cur)
            self.assertEqual((r['state'], r['changed']), ('stale', [kind]))
            c = reask_candidate(J, cur)
            self.assertEqual((c['previousJudgmentRef'], c['sent'], c['approved']), ('J1', False, False))

    def test_unknown_when_dependency_unobservable_or_undeclared(self):
        self.assertEqual(judgment_freshness(J, {'spec': 'a', 'rtl': 'b'})['state'], 'unknown')
        self.assertEqual(judgment_freshness({'id': 'J'}, {'spec': 'a'})['state'], 'unknown')
        self.assertEqual(judgment_freshness({'id': 'J', 'dependencies': {'spec': ''}}, {'spec': ''})['state'], 'unknown')
        self.assertEqual(judgment_freshness(J, {'spec': 'z'})['state'], 'stale')

    def test_late_answer(self):
        self.assertEqual(classify_late_answer('S1', 'S2'), 'stale')
        self.assertEqual(classify_late_answer('S2', 'S2'), 'current')
        self.assertEqual(classify_late_answer(None, None), 'unknown')
        self.assertEqual(judgment_freshness(J, {'spec': None, 'rtl': 'b', 'pattern': 'c'})['state'], 'unknown')
        self.assertEqual(judgment_freshness({'id': 'J', 'dependencies': {'spec': None}}, {'spec': 'x'})['state'], 'unknown')


if __name__ == '__main__':
    unittest.main()
