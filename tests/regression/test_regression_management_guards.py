import os
import sys
import unittest

import regression_management as rm
from regression_model import derive_verdict


class RegressionGuards(unittest.TestCase):
    def test_navigation_and_actuals(self):
        refs = dict(anchorRef='spec', codeRef='rtl', runId='run')
        edges = rm.links(refs)
        self.assertEqual(len(edges), 6)
        self.assertEqual(rm.resolve_links(refs, ['spec', 'rtl'])['unresolved'], ['run'])
        self.assertEqual(len(rm.resolve_links(refs, ['spec', 'rtl', 'run'])['links']), 6)
        actual = dict(runId='run', executionStatus='completed', provenance='tool')
        self.assertEqual(rm.actual_results([actual, dict(actual, provenance='demo'),
                                          dict(actual, executionStatus='not_run')]), [actual])

    def test_keys_preserve_delimiters_and_seed_types(self):
        a = dict(testRef='a|b', profileId='c', seed=1, compileDigest='x', runOptionsDigest='y')
        b = dict(a, testRef='a', profileId='b|c')
        self.assertNotEqual(rm.target_key(a), rm.target_key(b))
        self.assertNotEqual(rm.target_key(a), rm.target_key(dict(a, seed='1')))

    def test_scope_duplicate_and_demo_evidence(self):
        a = dict(runId='R', snapshotId='S', profileId='p')
        run = dict(a, results=[dict(patternId='P', checkpointId='C', status='pass')])
        self.assertEqual(derive_verdict(a, [run])['verdict'], 'pass')
        for bad in (dict(run, snapshotId='old'), dict(run, profileId='other'),
                    dict(run, provenance='synthetic'), dict(run, results=run['results'] * 2)):
            self.assertEqual(derive_verdict(a, [bad])['verdict'], 'unknown')

    def test_output_is_bounded_and_exit_conflict_is_unknown(self):
        policy = dict(timeoutSec=10, maxOutputBytes=16, envAllowlist=['SYSTEMROOT'])
        inv = rm.build_invocation(policy, [sys.executable, '-c', 'print("x" * 1000000)'], os.environ, True)
        status, code, out, truncated = rm.run_invocation(inv)
        self.assertEqual((status, code, len(out), truncated), ('completed', 0, 16, True))
        self.assertEqual(rm.classify(dict(executionStatus='completed', exitCode=1), True, ['pass']), 'unknown')


class UnknownStatusGuard(unittest.TestCase):
    def test_unknown_status_cannot_pass(self):
        self.assertEqual(rm.classify(dict(executionStatus="unrecognized", exitCode=0), True, ["pass"]), "unknown")
