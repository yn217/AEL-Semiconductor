from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from requeue_scheduler import RequeueLedger, check_partition, handoff_package, plan_requeue, remaining_sets

E = ['O%03d' % n for n in range(100)]


def ledger(valid=(), **kw):
    return RequeueLedger('S', 'r1', E, valid=valid, **kw)


class PlanTests(unittest.TestCase):
    def test_stable_plans_and_invalid_costs(self):
        a = plan_requeue('S', 'r1', ['b', 'a'])
        b = plan_requeue('S', 'r1', ['a', 'b'])
        self.assertEqual(a, b)
        for value in (-1, float('nan'), float('inf'), True):
            with self.assertRaises(ValueError):
                plan_requeue('S', 'r1', ['a'], costs={'a': value})
            with self.assertRaises(ValueError):
                plan_requeue('S', 'r1', ['a'], context_budget=value)

    def test_streamed_expected_and_large_partition(self):
        self.assertEqual(remaining_sets(iter(["a", "b"]), iter(["a"]))["processing"], ["b"])
        ids = ["O%d" % i for i in range(20000)]
        self.assertTrue(check_partition(iter(ids), (dict(primary=ids[i:i+100]) for i in range(0, len(ids), 100))))
        with self.assertRaises(ValueError):
            check_partition(ids, [dict(primary=ids), dict(primary=[ids[-1]])])

    def test_remaining_sets_separate_and_exact(self):
        r = remaining_sets(['a', 'b', 'c', 'd'], ['a'], ['a', 'b'], ['d'])
        self.assertEqual(r, dict(processing=['b', 'c'], approval=['c']))
        with self.assertRaises(ValueError):
            remaining_sets(['a', 'a'], [])

    def test_forty_of_hundred_split_in_four_with_exact_union(self):
        rem = E[60:]
        plans = plan_requeue('S', 'r1', rem, chunk_size=10)['plans']
        self.assertEqual([len(p['primary']) for p in plans], [10] * 4)
        self.assertTrue(check_partition(rem, plans))
        self.assertEqual(sorted(o for p in plans for o in p['primary']), rem)
        with self.assertRaises(ValueError):
            check_partition(rem, [plans[0], plans[0], plans[1], plans[2], plans[3]])
        with self.assertRaises(ValueError):
            check_partition(rem, plans[:3])

    def test_active_duplicates_rejected_and_unknown_reason(self):
        out = plan_requeue('S', 'r1', E[:3], active_primary=['O001'])
        self.assertEqual(out['rejectedDuplicates'], ['O001'])
        self.assertEqual(sum(len(p['primary']) for p in out['plans']), 2)
        with self.assertRaises(ValueError):
            plan_requeue('S', 'r1', ['x'], reasons={'x': ['RTY-999']})
        led = ledger(E[:60])
        led.add_plans(plan_requeue('S', 'r1', E[60:])['plans'])
        with self.assertRaises(ValueError):
            led.add_plans(plan_requeue('S', 'r1', E[60:70])['plans'])

    def test_reasons_keep_multiple_and_choose_strategy(self):
        p = plan_requeue('S', 'r1', ['a', 'b'], reasons={'a': ['RTY-002', 'RTY-004'], 'b': ['RTY-004']})['plans']
        by = {x['strategy']: x for x in p}
        self.assertEqual(by['SPLIT_SOURCE']['reasonsByObligation']['a'], ['RTY-002', 'RTY-004'])
        self.assertIn('SPLIT_PERSPECTIVE', by)

    def test_context_budget_shrinks_primary_and_context_not_counted(self):
        p = plan_requeue('S', 'r1', ['a', 'b', 'c'], reasons={k: ['RTY-008'] for k in 'abc'}, context={'DEF1': 5},
                         context_budget=7)['plans']
        self.assertEqual([len(x['primary']) for x in p], [2, 1])
        self.assertTrue(all(x['context'] == ['DEF1'] for x in p))
        self.assertFalse(any('DEF1' in x['primary'] for x in p))
        big = plan_requeue('S', 'r1', ['a'], reasons={'a': ['RTY-008']}, context={'D': 9}, context_budget=7)['plans']
        self.assertEqual((big[0]['state'], big[0]['diagnostic']), ('BLOCKED', 'context exceeds budget'))


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.led = ledger(E[:60])
        self.ids = self.led.add_plans(plan_requeue('S', 'r1', E[60:], chunk_size=40)['plans'])

    def test_partial_success_requeues_only_missing(self):
        t = self.ids[0]
        f = self.led.lease(t, 'w1')
        res = self.led.commit(t, f, 'r1', E[60:96])
        self.assertEqual(res['left'], E[96:])
        self.assertEqual(self.led.tasks[t]['state'], 'SUPERSEDED')
        self.assertEqual(self.led.tasks['TASK-002']['primary'], E[96:])
        self.assertEqual(self.led.stats()['coverage'], 0.96)
        self.assertFalse(self.led.stats()['complete'])

    def test_commit_atomic_outside_primary_and_fencing(self):
        t = self.ids[0]
        f = self.led.lease(t, 'w1')
        with self.assertRaises(ValueError):
            self.led.commit(t, f, 'r1', [E[60], 'O000'])
        self.assertNotIn(E[60], self.led.valid)
        with self.assertRaises(ValueError):
            self.led.commit(t, f + 1, 'r1', [E[60]])
        with self.assertRaises(ValueError):
            self.led.lease(t, 'w2')

    def test_stale_revision_rejected(self):
        t = self.ids[0]
        f = self.led.lease(t, 'w1')
        self.led.mark_revision('r2')
        with self.assertRaises(ValueError):
            self.led.commit(t, f, 'r2', [E[60]])
        self.assertNotIn(E[60], self.led.valid)
        self.assertEqual(self.led.tasks[t]['state'], 'STALE')

    def test_transient_backoff_and_limit(self):
        t = self.ids[0]
        times, now = [], 0
        for n in range(3):
            f = self.led.lease(t, 'w', now=now)
            now = self.led.fail(t, f, 'transient', 'net%d' % n, now=now)['notBefore']
            times.append(now)
        self.assertEqual(times, [2, 6, 14])
        self.assertEqual(self.led.ready(now=5), [])
        f = self.led.lease(t, 'w', now=14)
        self.assertEqual(self.led.fail(t, f, 'transient', 'net4', now=14)['state'], 'ESCALATED')
        self.assertEqual(len(self.led.remaining()['processing']), 40)

    def test_zero_progress_repeat_escalates_not_complete(self):
        f = self.led.lease(self.ids[0], 'w')
        self.led.fail(self.ids[0], f, 'logic', 'fp1')
        f = self.led.lease('TASK-002', 'w')
        self.assertEqual(self.led.fail('TASK-002', f, 'logic', 'fp1')['state'], 'ESCALATED')
        self.assertFalse(self.led.stats()['complete'])
        self.assertEqual(self.led.stats()['remaining'], 40)

    def test_attempt_budget_exhausted_is_not_completion(self):
        led = ledger(E[:99], total_attempt_budget=1)
        t = led.add_plans(plan_requeue('S', 'r1', E[99:])['plans'])[0]
        f = led.lease(t, 'w')
        self.assertEqual(led.fail(t, f, 'logic', 'x')['state'], 'ESCALATED')
        with self.assertRaises(ValueError):
            led.lease(t, 'w')
        self.assertFalse(led.stats()['complete'])

    def test_dependency_first_and_cycle_blocked(self):
        deps = {'b': ['a'], 'a': ['b'], 'c': ['d'], 'd': []}
        led2 = RequeueLedger('S', 'r1', ['c', 'd'])
        plans = plan_requeue('S', 'r1', ['c', 'd'], reasons={'c': ['RTY-001'], 'd': ['RTY-009']}, dependencies=deps)['plans']
        ids = led2.add_plans(plans)
        states = {led2.tasks[i]['primary'][0]: led2.tasks[i]['state'] for i in ids}
        self.assertEqual(states, {'c': 'WAIT_DEPENDENCY', 'd': 'READY'})
        d_task = next(i for i in ids if led2.tasks[i]['primary'] == ['d'])
        f = led2.lease(d_task, 'w')
        led2.commit(d_task, f, 'r1', ['d'])
        self.assertEqual(led2.ready(), [next(i for i in ids if i != d_task)])
        led3 = RequeueLedger('S', 'r1', ['a', 'b'])
        ids3 = led3.add_plans(plan_requeue('S', 'r1', ['a', 'b'], dependencies=deps, chunk_size=1)['plans'])
        self.assertEqual({led3.tasks[i]['state'] for i in ids3}, {'BLOCKED'})
        self.assertEqual(led3.ready(), [])

    def test_aging_prevents_starvation_and_unknown_severity_not_low(self):
        led = RequeueLedger('S', 'r1', ['a', 'b', 'c'])
        led.add_plans(plan_requeue('S', 'r1', ['a'], severity={'a': 1})['plans'], now=0)
        led.add_plans(plan_requeue('S', 'r1', ['b'], severity={'b': 2}, reasons={'b': ['RTY-004']})['plans'], now=1000)
        led.add_plans(plan_requeue('S', 'r1', ['c'], reasons={'c': ['RTY-005']})['plans'], now=1000)
        self.assertEqual(led.ready(now=1000), ['TASK-001', 'TASK-003', 'TASK-002'])

    def test_blind_human_pause_and_worker_limit(self):
        led = RequeueLedger('S', 'r1', ['a', 'b', 'c'], max_workers=1)
        p = plan_requeue('S', 'r1', ['a'], reasons={'a': ['RTY-011']})['plans'][0]
        p['priorAnswerRefs'] = ['ANS-1']
        t1 = led.add_plans([p])[0]
        with self.assertRaises(ValueError):
            led.lease(t1, 'w')
        t2 = led.add_plans(plan_requeue('S', 'r1', ['b'], reasons={'b': ['RTY-012']})['plans'])[0]
        with self.assertRaises(ValueError):
            led.lease(t2, 'ai-1')
        led.lease(t2, 'human:yn')
        t3 = led.add_plans(plan_requeue('S', 'r1', ['c'])['plans'])[0]
        with self.assertRaises(ValueError):
            led.lease(t3, 'w')
        led.pause()
        self.assertEqual(led.ready(), [])

    def test_retry_not_counted_as_independent_pass(self):
        led = RequeueLedger('S', 'r1', ['a'])
        p = plan_requeue('S', 'r1', ['a'])['plans'][0]
        p['passId'] = 'EXTRACT-B'
        t = led.add_plans([p])[0]
        f = led.lease(t, 'w')
        led.fail(t, f, 'logic', 'f')
        self.assertEqual(led.independent_passes(), 0)
        led.tasks['TASK-002']['passId'] = 'EXTRACT-B'
        f = led.lease('TASK-002', 'w')
        led.commit('TASK-002', f, 'r1', ['a'])
        self.assertEqual(led.independent_passes(), 1)
        self.assertEqual(led.attempts['a'], 2)

    def test_gate_reevaluation_after_invalidation_and_handoff_secrets(self):
        t = self.ids[0]
        f = self.led.lease(t, 'w1')
        self.led.commit(t, f, 'r1', E[60:])
        self.assertTrue(self.led.stats()['complete'])
        self.led.invalidate(['O005'])
        self.assertEqual(self.led.remaining()['processing'], ['O005'])
        self.assertLess(self.led.stats()['coverage'], 1.0)
        task = dict(self.led.tasks[t], context=[{'note': 'x', 'token': 'abc'}])
        self.assertNotIn('abc', str(handoff_package(task)))

    def test_resume_after_interruption_uses_checkpoint(self):
        led = RequeueLedger('S', 'r1', ['a', 'b', 'c'])
        t = led.add_plans(plan_requeue('S', 'r1', ['a', 'b', 'c'], reasons={k: ['RTY-018'] for k in 'abc'})['plans'])[0]
        f = led.lease(t, 'w')
        led.commit(t, f, 'r1', ['a'])
        child = led.tasks['TASK-002']
        self.assertEqual((child['strategy'], child['primary']), ('RESUME', ['b', 'c']))


if __name__ == '__main__':
    unittest.main()
