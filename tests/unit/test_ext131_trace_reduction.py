"""EXT-131 fixed synthetic replay controls. No RTL or external execution."""
import unittest

from sael.analysis.counterexample_minimization import replay as fifo_replay
from sael.analysis.trace_reduction import reduce_trace, replay_input_digest


SIGNATURE = dict(obligationRef='O', checkpointRef='C', checkerRef='K', instanceRef='I',
                 observableRef='write_accept', violationKind='wrong_accept', phase='sample', cycle=9)
SCOPE = dict(snapshotId='S1', profileId='P', originalTraceRef='T', initializationRef='reset',
             manifestDigest='M1')


def result(binding, status='reproduced', **extra):
    return dict(scopeDigest=binding, initializationRef='reset', status=status,
        environmentValid=True, stimulusValid=True, observationsComplete=True, checkerValid=True,
        terminated=True, signatures=[SIGNATURE], rootCauseVerified=True, rootCauseRefs=['root'],
        rootCauseEvidenceRef='fixture-root-proof', **extra)


def bound_adapter(replay):
    def bound(ids, binding):
        record = replay(ids, binding)
        record['candidateDigest'] = replay_input_digest(ids, binding)
        return record
    return bound


def reduce(steps, replay, **kwargs):
    return reduce_trace(steps, scope=SCOPE, signatures=[SIGNATURE], root_cause_refs=['root'],
                        replay=bound_adapter(replay), **kwargs)


class TraceReductionTest(unittest.TestCase):
    def test_replay_identity_and_total_budget_accounting(self):
        def replay(ids, binding):
            return result(binding)
        out = reduce(['A'], replay, budget=0, repetitions=2)
        self.assertEqual((out['attempts'], out['totalReplayCalls']), (0, 4))
        self.assertEqual(out['minimum'], 'best_found')
        out = reduce_trace(['A'], scope=SCOPE, signatures=[SIGNATURE], root_cause_refs=['root'],
                           replay=lambda ids, binding: result(binding))
        self.assertEqual((out['minimum'], out['totalReplayCalls']), ('unknown', 1))

    def test_fifo_removes_idle_but_retains_reset_reachable_fill(self):
        stimulus = 'IWWWWWWWWIBI'
        steps = [str(i) for i in range(len(stimulus))]
        def replay(ids, binding):
            text = ''.join(stimulus[int(i)] for i in ids)
            r = result(binding, fifo_replay(dict(kind='fifo', seed=0), text))
            r['signatures'] = [dict(SIGNATURE, transactionRef='write', relativeCycle=0)]
            return r
        out = reduce_trace(steps, scope=dict(SCOPE, comparisonPolicy='transaction_relative'),
            signatures=[dict(SIGNATURE, transactionRef='write', relativeCycle=0)],
            root_cause_refs=['root'], replay=bound_adapter(replay), budget=100)
        self.assertEqual(out['minimum'], 'local_minimal')
        self.assertEqual(''.join(stimulus[i] for i in out['originalEventMapping']), 'WWWWWWWWB')
        self.assertEqual(out['finalReplay'], 'reproduced')
        self.assertEqual(len(steps), len(stimulus))

    def test_different_failure_unknown_root_and_budget_are_not_minimal(self):
        def replay(ids, binding):
            if ids == ('A', 'B'):
                return result(binding)
            r = result(binding)
            r['signatures'] = [dict(SIGNATURE, checkpointRef='other')]
            return r
        out = reduce(['A', 'B'], replay)
        self.assertEqual(out['minimum'], 'local_minimal')
        self.assertTrue(all(h['outcome'] == 'different_failure' for h in out['history']))
        out = reduce(['A', 'B'], replay, budget=0)
        self.assertEqual(out['minimum'], 'best_found')
        def missing_root(ids, binding):
            r = result(binding)
            r['rootCauseVerified'] = False
            return r
        self.assertEqual(reduce(['A'], missing_root)['minimum'], 'unknown')

    def test_nonmonotonic_scoped_global_and_dependency_closure(self):
        def replay(ids, binding):
            return result(binding, 'reproduced' if ids in [('A', 'B', 'C'), ('C',)] else 'not_reproduced')
        out = reduce(['A', 'B', 'C'], replay, global_search=True)
        self.assertEqual((out['minimum'], out['best']), ('global_minimum_scoped', ['C']))
        out = reduce(['A', 'B', 'C'], replay, dependencies={'C': ['A']}, global_search=True)
        self.assertEqual(out['best'], ['A', 'B', 'C'])
        self.assertEqual(out['minimum'], 'global_minimum_scoped')

    def test_missing_observations_and_flaky_replay(self):
        def incomplete(ids, binding):
            r = result(binding)
            r['observationsComplete'] = False
            return r
        self.assertEqual(reduce(['A'], incomplete)['minimum'], 'unknown')
        count = 0
        def flaky(ids, binding):
            nonlocal count
            count += 1
            return result(binding, 'reproduced' if count % 2 else 'not_reproduced')
        self.assertEqual(reduce(['A'], flaky, repetitions=2)['minimum'], 'flaky')

    def test_invalid_signature_and_dependency_rejected(self):
        with self.assertRaises(ValueError):
            reduce(['A', 'B'], lambda *_: None, dependencies={'A': ['B']})
        with self.assertRaises(ValueError):
            reduce_trace(['A'], scope=SCOPE, signatures=[{'checkpointRef': 'C'}],
                         root_cause_refs=['root'], replay=lambda *_: None)
