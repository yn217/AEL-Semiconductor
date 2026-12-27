from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from solver_reachability import run_task

FIXTURE = json.loads((ROOT / 'tests/contracts/solver-result-cases.json').read_text('utf-8'))
COMMON = ('taskId', 'status', 'scope', 'assumptionStatus', 'witness', 'proofArtifactRef', 'diagnostics',
          'elapsedMs', 'inputDigest', 'solverVersion')


class SolverResultCases(unittest.TestCase):
    def test_all_outcomes_share_one_result_shape_and_match_expected(self):
        statuses = set()
        for case in FIXTURE['cases']:
            with self.subTest(case['id']):
                got = run_task(case['task'], FIXTURE['exprs'], FIXTURE['models'])
                for key in COMMON:
                    self.assertIn(key, got)
                want = case['expectedResult']
                self.assertEqual(got['taskId'], case['id'])
                self.assertEqual((got['status'], got['scope']), (want['status'], want['scope']))
                if 'witnessTimes' in want:
                    self.assertEqual(sorted({w['time'] for w in got['witness']}), want['witnessTimes'])
                elif 'witness' in want:
                    self.assertEqual(got['witness'], want['witness'])
                self.assertNotEqual(got['scope'], 'unbounded')
                self.assertFalse(got['independentlyChecked'])
                self.assertFalse(got['executionEvidence'])
                statuses.add(got['status'])
        self.assertEqual(statuses, {'sat', 'unsat', 'timeout', 'unsupported'})


if __name__ == '__main__':
    unittest.main()
