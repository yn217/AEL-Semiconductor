from copy import deepcopy
import json
from pathlib import Path
import unittest

from sael.analysis.solver_reachability import run_task
from sael.analysis.solver_result_contract_review import review_solver_result

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / 'tests/contracts/solver-result-cases.json').read_text('utf-8'))


class SolverResultContractReviewTests(unittest.TestCase):
    def test_existing_reports_remain_reports(self):
        for case in FIXTURE['cases']:
            with self.subTest(case=case['id']):
                task = case['task']
                result = run_task(task, FIXTURE['exprs'], FIXTURE['models'])
                review = review_solver_result(task, result)
                self.assertTrue(review['valid'], review['problems'])
                self.assertEqual(review['proofVerification'], 'not_performed')
                self.assertFalse(review['executionEvidence'])

    def test_identity_scope_and_witness_corruption(self):
        task = FIXTURE['cases'][1]['task']
        original = run_task(task, FIXTURE['exprs'], FIXTURE['models'])
        for change in ('profile', 'scope', 'time', 'duplicate', 'missing', 'assumption'):
            result = deepcopy(original)
            if change == 'profile': result['profileId'] = 'other'
            if change == 'scope': result['scope'] = 'unbounded'
            if change == 'time': result['witness'][0]['time'] = task['bound'] + 1
            if change == 'duplicate': result['witness'].append(result['witness'][0])
            if change == 'missing': result['witness'] = None
            if change == 'assumption': result['assumptionStatus'] = 'unknown'
            with self.subTest(change=change):
                self.assertFalse(review_solver_result(task, result)['valid'])

    def test_projection_is_detached(self):
        task = FIXTURE['cases'][0]['task']
        result = run_task(task, FIXTURE['exprs'], FIXTURE['models'])
        review = review_solver_result(task, result)
        review['report']['witness'][0]['value'] = -123
        self.assertNotEqual(result['witness'][0]['value'], -123)
