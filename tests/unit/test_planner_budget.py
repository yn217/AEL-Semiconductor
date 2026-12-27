import unittest
import tempfile
from pathlib import Path

import planner_budget


class PlannerBudgetTest(unittest.TestCase):
    def test_policy_approval_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = planner_budget.PolicyStore(Path(tmp) / 'policy.sqlite3')
            try:
                proposal = store.propose(dict(fingerprint='fixture', runs=[dict(
                    profileId='UNVERIFIED-LOCAL', profileRevision=1, workload='CODE', size=2000,
                    fingerprint='fixture', truncated=True)]))
                self.assertEqual(proposal['proposals']['CODE']['action'], 'SHRINK')
                self.assertEqual(store.approve(proposal['id'], 'reviewer', 'truncation'), 2)
                self.assertEqual(store.current()[1]['limits']['CODE'], 1000)
                with self.assertRaises(ValueError):
                    store.approve(proposal['id'], 'reviewer', 'again')
                self.assertEqual(store.rollback(1, 'reviewer', 'restore'), 3)
                self.assertEqual(store.current()[1]['limits']['CODE'], 2000)
            finally:
                store.close()

    def test_reasoning_accounting_and_quality_cap(self):
        profile = dict(profileId='test', revision=1, contextLimit=40000, outputLimit=10000,
                       inputLimit=None, reasoningAccounting='IN_OUTPUT', status='UNVERIFIED')
        config = planner_budget.settings(profile, {'SIMPLE_TEXT': 1000}, {'reasoning': 300})
        self.assertEqual(config['plannerModel']['outputLimit'], 4700)
        self.assertEqual(config['plannerPolicy']['maxPrimaryTokens'], 1000)
        task = dict(taskId='T', inputDigest='input', status='PLANNED',
                    primary=[dict(occurrenceId='O', perspectiveId='P')],
                    supplementary=[], budget=dict(primaryTokensEstimate=500, supplementaryTokensEstimate=0,
                                                  outputTokensReserve=250))
        plan = dict(tasks=[task])
        planner_budget.attach(plan, dict(O=dict(elementType='PARAGRAPH')), config)
        manifest = task['budgetManifest']
        self.assertEqual(manifest['estimated']['output'], 550)
        self.assertEqual(manifest['qualityPrimaryLimit'], 1000)
        self.assertIsNone(manifest['actualUsage'])
