"""Coverage ledger for tests/contracts/rendering-advanced-cases.json (docs/96 v0.40, issue #549).

Cases are mapped to the node tests that exercise them; unmapped cases are
unimplemented features and must stay not_run (never reported as passed).
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / 'tests/contracts/rendering-advanced-cases.json').read_text(encoding='utf8'))['cases']
NODE_TEST = (ROOT / 'tests/performance_scale.test.mjs').read_text(encoding='utf8')

# case id -> test title in tests/performance_scale.test.mjs
COVERED = {
    'RAD-2': 'instance is 24 bytes and round-trips',
    'RAD-5': 'scene decode accepts valid and rejects each corruption',
    'RAD-6': 'scene decode accepts valid and rejects each corruption',
    'RAD-9': 'pyramid upper levels equal direct summary without double counting',
    'RAD-10': 'short pulse survives aggregation',
    'RAD-12': 'prefetch honors budget, generation and foreground',
    'RAD-13': 'prefetch honors budget, generation and foreground',
}


class RenderingAdvancedCases(unittest.TestCase):
    def test_all_22_cases_present_and_unique(self):
        ids = [c['id'] for c in CASES]
        self.assertEqual(ids, ['RAD-%d' % i for i in range(1, 23)])

    def test_covered_cases_point_to_existing_node_tests(self):
        for cid, title in COVERED.items():
            self.assertIn(title, NODE_TEST, cid)

    def test_uncovered_cases_are_not_claimed_as_run(self):
        for c in CASES:
            if c['id'] not in COVERED:
                self.assertEqual(c['status'], 'not_run', c['id'])


if __name__ == '__main__':
    unittest.main()
