import unittest

from sael.ai.ai_task_planner import DEFAULT_POLICY, _Context
from sael.ai.requeue_scheduler import POLICY, RequeueLedger, plan_requeue
from sael.traceability.requirement_atoms import check_relations
from sael.traceability.requirement_origin import candidate_issues
from sael.core.ip_perspective_packs import load_packs, validate_packs


class ExtractionRecoveryBoundaries(unittest.TestCase):
    def test_malformed_pack_reports_diagnostics(self):
        packs = load_packs()
        pack = next(iter(packs.values()))
        pack['perspectives'][0]['question'] = None
        pack['perspectives'][0]['requiredEvidence'] = 'any'
        self.assertTrue(validate_packs(packs))
        pack['perspectives'] = None
        self.assertTrue(validate_packs(packs))

    def test_explicit_normalization_needs_matching_source_claim(self):
        evidence = dict(occurrenceId='O', locatorRef='L', quote='Write accepted', revisionId='R')
        candidate = dict(candidateId='C', origin='EXPLICIT', reviewState='PENDING', publicationState='DRAFT',
                         scope=dict(ip='I', profile='P', revisionId='R'), sourceEvidence=[evidence],
                         normalized='write accepted')
        self.assertIn('not_stated_by_source', candidate_issues(candidate))
        candidate['sourceEvidence'] = [dict(evidence, normalized='write accepted')]
        self.assertNotIn('not_stated_by_source', candidate_issues(candidate))

    def test_long_decomposition_ordering_cycle_is_reported(self):
        ids = [str(i) for i in range(2500)]
        edges = [dict(id=str(i), kind='ordering', **{'from': a, 'to': b})
                 for i, (a, b) in enumerate(zip(ids, ids[1:]))]
        group = dict(children=ids, edges=edges)
        self.assertEqual(check_relations(group, dict.fromkeys(ids, {})), [])
        edges.append(dict(id='cycle', kind='ordering', **{'from': ids[-1], 'to': ids[0]}))
        self.assertIn('EDGE_CYCLE', [f['code'] for f in check_relations(group, dict.fromkeys(ids, {}))])

    def test_required_context_upgrades_through_optional_path(self):
        def occurrence(ident, links=()):
            return dict(occurrenceId=ident, order=1, tokens=10, status='available',
                        requires=[dict(occurrenceId=i, reason='context', required=r) for i, r in links])
        rows = [occurrence('A', [('B', False), ('C', True)]), occurrence('B', [('D', True)]),
                occurrence('C', [('B', True)]), occurrence('D')]
        policy = dict(DEFAULT_POLICY, maxContextDepth=4)
        ctx = _Context({r['occurrenceId']: r for r in rows}, policy, dict(contextLimit=10000, outputLimit=10000))
        closure, _ = ctx.closure('A')
        self.assertTrue(closure['B']['required'])
        self.assertTrue(closure['D']['required'])

    def test_required_context_beyond_depth_blocks_estimate(self):
        rows = {str(i): dict(order=i, tokens=10, status='available', requires=[
            dict(occurrenceId=str(i + 1), reason='context', required=True)] if i < 3 else []) for i in range(4)}
        ctx = _Context(rows, dict(DEFAULT_POLICY, maxContextDepth=1), dict(contextLimit=10000, outputLimit=10000))
        _, _, missing, diagnostics, _ = ctx.estimate([dict(occurrenceId='0', perspectiveId='P')])
        self.assertIn('2', [item['occurrenceId'] for item in missing])
        self.assertIn('REQUIRED_CONTEXT_DEPTH_LIMIT', [item['code'] for item in diagnostics])

    def test_batch_rejection_is_atomic_and_expired_workers_are_fenced(self):
        led = RequeueLedger('S', 'r', ['A', 'B'])
        plans = plan_requeue('S', 'r', ['A', 'B'], chunk_size=1)['plans']
        with self.assertRaises(ValueError):
            led.add_plans(plans + [plans[0]])
        self.assertEqual(led.tasks, {})
        first, second = led.add_plans(plans)
        fence = led.lease(first, 'worker', now=1, lease_seconds=5)
        with self.assertRaises(ValueError):
            led.commit(first, fence, 'r', ['A'], now=6)
        self.assertEqual(led.expire_leases(6), [first])
        next_fence = led.lease(first, 'worker2', now=7, lease_seconds=5)
        with self.assertRaises(ValueError):
            led.commit(first, fence, 'r', ['A'], now=8)
        led.commit(first, next_fence, 'r', ['A'], now=8)
        self.assertEqual(led.remaining()['processing'], ['B'])

    def test_expiry_respects_obligation_attempt_limit(self):
        led = RequeueLedger('S', 'r', ['A'], policy=dict(POLICY, obligationAttemptMax=1))
        ident = led.add_plans(plan_requeue('S', 'r', ['A'])['plans'])[0]
        led.lease(ident, 'worker', now=1, lease_seconds=2)
        led.expire_leases(3)
        self.assertEqual(led.tasks[ident]['state'], 'ESCALATED')
        self.assertEqual(led.remaining()['processing'], ['A'])
