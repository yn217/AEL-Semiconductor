import unittest

from sael.ai.authoring_inventory import chapter_work, check_inventory, inventory, run_chapters


class AuthoringResumeTest(unittest.TestCase):
    def setUp(self):
        self.work = dict(tasks=[dict(id='a', state='pending', snapshotId='s'),
                                dict(id='b', state='pending', snapshotId='s'),
                                dict(id='c', state='blocked', snapshotId='s')],
                         unassigned=[], inventoryComplete=True)

    def test_failed_attempt_does_not_lose_other_targets_or_starve_them(self):
        def fail(_):
            raise RuntimeError('private provider detail')

        first = run_chapters(self.work, fail, budget_runs=1)
        self.assertEqual(first['failed'], {'a': 'RuntimeError'})
        self.assertEqual(first['pending'], ['b'])
        self.assertEqual(first['blocked'], ['c'])
        second = run_chapters(self.work, lambda t: t['id'], budget_runs=1, previous=first)
        self.assertEqual(second['results'], {'b': 'b'})
        third = run_chapters(self.work, lambda t: t['id'], budget_runs=1, previous=second)
        self.assertEqual(third['results'], {'a': 'a', 'b': 'b'})
        self.assertEqual(third['attempts'], {'a': 2, 'b': 1})
        self.assertEqual(third['state'], 'partial')
        self.assertFalse(third['published'])

    def test_resume_rejects_changed_task_bindings(self):
        first = run_chapters(self.work, lambda t: t['id'], budget_runs=1)
        changed = dict(self.work, tasks=[dict(t, snapshotId='new') for t in self.work['tasks']])
        with self.assertRaisesRegex(ValueError, 'stale'):
            run_chapters(changed, lambda t: t['id'], budget_runs=1, previous=first)

    def test_invalid_budget_and_duplicate_tasks_rejected(self):
        for budget in (-1, True, 1.5):
            with self.assertRaises(ValueError):
                run_chapters(self.work, lambda t: t, budget_runs=budget)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            run_chapters(dict(tasks=[self.work['tasks'][0]] * 2), lambda t: t, budget_runs=1)

    def test_unavailable_inventory_prevents_complete_even_after_all_tasks_run(self):
        work = dict(self.work, tasks=self.work['tasks'][:2], inventoryComplete=False,
                    unavailableArtifacts=['footnotes'])
        result = run_chapters(work, lambda t: t['id'], budget_runs=2)
        self.assertEqual(result['state'], 'partial')
        self.assertTrue(result['inventoryPending'])

    def test_modified_inventory_cannot_be_reused_as_pinned_evidence(self):
        manifest = inventory([dict(id='spec', lines=['Read shall hold.']), dict(id='figure', lines=None)],
                             snapshot_id='s', profile_id='p')
        check_inventory(manifest)
        with self.assertRaisesRegex(ValueError, 'completeness'):
            check_inventory(dict(manifest, complete=True))
        manifest['units'][0]['fetched'] = False
        with self.assertRaisesRegex(ValueError, 'digest'):
            chapter_work(manifest, {}, terminology={}, shared_interface={})
