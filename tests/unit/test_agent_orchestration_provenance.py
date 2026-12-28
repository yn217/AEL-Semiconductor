import json
import unittest
from dataclasses import replace

from sael.ai.agent_orchestration import AgentTask, Budget, Orchestrator, OrchestrationError, SchedulerConfig
from sael.ai.agent_scheduler import Scheduler


def task(ident, role='author'):
    return AgentTask(id=ident, role=role, taskKind='draft', targetKey='T', inputDigest='D',
                     contextManifestRef='ctx', budgetRef='budget', cost=1, attemptPolicy={'maxAttempts': 2},
                     snapshotId='S', profileId='P', modelVersion='M', promptVersion='V')


def scheduler(tasks, budget=3):
    engine = Orchestrator()
    engine.add_tasks(tasks)
    return Scheduler(engine, Budget(budget), SchedulerConfig(workers=1, priority_order='high_first'))


class AgentProvenanceTest(unittest.TestCase):
    def test_provider_context_requires_resolved_pinned_independent_source(self):
        s = scheduler([task('C', 'counter_reviewer')])
        manifest = dict(id='ctx', targetKey='T', inputDigest='D', snapshotId='S', profileId='P',
                        modelVersion='M', promptVersion='V', inputs=dict(source=['SRC'], target=['T']),
                        outputs=['independent_finding'])
        records = {key: dict(id=key, kind=kind, inputDigest='D', snapshotId='S', profileId='P')
                   for key, kind in [('SRC', 'source'), ('T', 'target')]}
        def prepare(m=manifest, digest='D'):
            return s.prepare_provider_context('C', m, resolve_ref=records.get, current_digest=digest)
        self.assertEqual(prepare()['referenceStatus'], 'resolved')
        with self.assertRaises(OrchestrationError):
            prepare(dict(manifest, promptVersion='old'))
        with self.assertRaises(OrchestrationError):
            prepare(digest='old')
        records['SRC']['originRole'] = 'author'
        with self.assertRaises(OrchestrationError):
            prepare()
        records['SRC']['originRole'] = 'inventory'
        records['SRC']['snapshotId'] = 'old'
        with self.assertRaises(OrchestrationError):
            prepare()
        with self.assertRaises(OrchestrationError):
            s.prepare_provider_context('C', manifest, resolve_ref=None, current_digest='D')

    def test_cancel_and_stale_invalidate_lease_and_preserve_budget(self):
        s = scheduler([task('A'), task('B'), task('C')])
        old = s.dispatch(0)['leases'][0]
        s.cancel(old.id, old.revision, 'user canceled')
        self.assertEqual(s.budget.remaining, 2)
        with self.assertRaises(OrchestrationError):
            s.finish(old.id, old.revision, old.leaseToken, 1, 'ok', actual_cost=0, outputs=['late'])
        current = s.dispatch(2)['leases'][0]
        s.engine.mark_stale(current.id, current.revision, 'D2')
        checkpoint = json.loads(json.dumps(s.checkpoint({}, 'cursor')))
        self.assertEqual(checkpoint['held'], {})
        restored, _, _ = Scheduler.restore(checkpoint)
        self.assertEqual(restored.dispatch(3)['leases'][0].id, 'C')
        self.assertEqual(restored.engine.get('A').state, 'canceled')
        self.assertEqual(restored.engine.get('B').state, 'stale')

    def test_partial_provenance_and_invalid_outputs_are_rejected(self):
        with self.assertRaises(OrchestrationError):
            scheduler([replace(task('A'), profileId=None)])
        s = scheduler([task('A')])
        lease = s.dispatch(0)['leases'][0]
        for outputs in ([''], ['x', 'x'], 'abc'):
            with self.assertRaises(OrchestrationError):
                s.finish(lease.id, lease.revision, lease.leaseToken, 1, 'ok', actual_cost=0, outputs=outputs)
        self.assertEqual(s.engine.get('A').state, 'running')
