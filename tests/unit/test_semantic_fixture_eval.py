import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semantic_fixture_eval import evaluate

FIXTURE = json.loads((ROOT / 'tests/contracts/sync-fifo-semantic-trace-vectors.json').read_text(encoding='utf-8'))


def good(case):
    return [dict(role=r['role'], path=r['span']['path'], byteStart=r['span']['byteStart'],
                 byteEnd=r['span']['byteEnd']) for r in case['requiredRoles']]


class FixtureEvalTest(unittest.TestCase):
    def test_correct_wrong_and_unresolved_are_separate(self):
        f01, f02 = FIXTURE['cases'][:2]
        neg = f02['negativeFragments'][0]
        wrong = [dict(role='acceptance', path=neg['path'], byteStart=neg['byteStart'], byteEnd=neg['byteEnd'])]
        runs = {'F01': dict(status='resolved', candidates=good(f01)),
                'F02': dict(status='resolved', candidates=wrong),
                'F03': dict(status='truncated')}
        r = evaluate(FIXTURE, runs)
        self.assertTrue(r['cases']['F01']['score']['atK'][1]['complete'])
        self.assertEqual(r['cases']['F01']['wrongCandidates'], 0)
        self.assertFalse(r['cases']['F02']['score']['atK'][10]['complete'])
        self.assertEqual(r['cases']['F02']['wrongCandidates'], 1)
        self.assertEqual(r['cases']['F03']['status'], 'truncated')
        self.assertEqual(r['cases']['F04']['status'], 'unknown')
        self.assertEqual(r['cases']['F09']['status'], 'excluded')
        self.assertEqual(r['summary']['statusCounts'], dict(resolved=2, truncated=1, unknown=5))
        self.assertFalse(r['approved'])

    def test_misassigned_role_is_not_complete(self):
        c = good(FIXTURE['cases'][2])
        c[0]['role'] = 'output'
        r = evaluate(FIXTURE, {'F03': dict(status='resolved', candidates=c)})
        self.assertFalse(r['cases']['F03']['score']['atK'][5]['complete'])


if __name__ == '__main__':
    unittest.main()
