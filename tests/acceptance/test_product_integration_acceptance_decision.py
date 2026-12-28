"""Docs/100 acceptance pairs for the product decision and evidence entry points.

These fixtures are synthetic test inputs, never product release evidence.
"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from product_integration import (compute_decision, current, evaluate_gate, gate_digest,
                                 recompute, record_human_decision)
from release_gate import scope_digest

SCOPE = dict(stage='M2', baselineCommit='commit-1', snapshotId='snapshot-1',
             profileId='profile-1', fixtureDigest='fixture-1')
READY = dict(decision='ready_for_review', blockers=[], scopeDigest=scope_digest(SCOPE))
TIME = '2026-12-22T00:00:00Z'


def gate():
    return dict(requirementId='PRD-001', acceptanceId='AT-001', devTaskId='DEV-001',
                stage='M2', applicability='required', status='pass', evidenceRefs=['run-1'])


def evidence(**changes):
    base = dict(testId='AT-001', commit='commit-1', fixtureDigest='fixture-1', environment='local fixture',
                command='python -m unittest fixture', expected='read accepted', actual='read accepted',
                result='pass', provenance='execution', artifactRefs=[dict(kind='execution_log', ref='run.log')])
    return dict(base, **changes)


def approval(scope=SCOPE, actor='human'):
    return dict(provenance='human_approval', reviewerType=actor, reviewerId='reviewer', result='approved',
                scopeDigest=scope_digest(scope), gateDigest=gate_digest(READY))


class ProductAcceptancePairs(unittest.TestCase):
    def test_rel_d02_sys_100_04_execution_required(self):
        self.assertEqual(evaluate_gate(gate(), {'run-1': evidence()}, 'commit-1', 'fixture-1')['status'], 'pass')
        for item in (evidence(result='not_run'), evidence(command=''),
                     evidence(artifactRefs=[dict(kind='json_expectation', ref='expected.json')])):
            with self.subTest(item=item):
                self.assertNotEqual(evaluate_gate(gate(), {'run-1': item}, 'commit-1', 'fixture-1')['status'], 'pass')

    def test_rel_d03_stale_and_demo_cannot_satisfy_a_requirement(self):
        for item in (evidence(freshness='stale'), evidence(provenance='DEMO'), evidence(synthetic=True)):
            with self.subTest(item=item):
                self.assertNotEqual(evaluate_gate(gate(), {'run-1': item}, 'commit-1', 'fixture-1')['status'], 'pass')

    def test_rel_d07_sys_100_01_only_current_human_can_approve(self):
        history = record_human_decision([], SCOPE, READY, 'approved', approval(), TIME)
        self.assertEqual(current(history)['decision'], 'approved')
        with self.assertRaises(ValueError):
            record_human_decision([], SCOPE, READY, 'approved', approval(actor='ai'), TIME)
        changed = dict(SCOPE, profileId='profile-2')
        with self.assertRaises(ValueError):
            record_human_decision([], changed, READY, 'approved', approval(), TIME)
        revised = recompute(history, changed, READY, TIME)
        self.assertEqual(revised[:len(history)], history)
        self.assertEqual(current(revised)['decision'], 'not_ready')

    def test_sys_100_03_failed_evidence_is_read_only(self):
        data = {'run-1': evidence(result='fail')}
        before = copy.deepcopy(data)
        result = evaluate_gate(gate(), data, 'commit-1', 'fixture-1')
        self.assertEqual(result['status'], 'fail')
        self.assertEqual(data, before)
        self.assertEqual(compute_decision(SCOPE, dict(decision='not_ready', blockers=[dict(code='FAIL', target='must')]),
                                          TIME)['decision'], 'not_ready')
