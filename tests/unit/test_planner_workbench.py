import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from planner_workbench import make_plan, persist, readonly, workbench_page, revise, budget_preview
from extraction_perspectives import common_library
from ip_perspective_packs import load_packs


class PlannerWorkbenchTest(unittest.TestCase):
    def test_shards_cover_expected_and_resume(self):
        scope = dict(coverageScopeId='C', projectId='P', snapshotId='S', profileId='p', generation=1,
                     decompositionDigest='D', entries=[dict(occurrenceId=str(i), processingRole='PRIMARY')
                                                       for i in range(3)])
        metadata = {str(i): dict(occurrenceId=str(i), order=i, groupId=str(i), tokens=20,
                                status='available', digest='hash') for i in range(3)}
        meta, shards = make_plan(scope, metadata, None, load_packs(), common_library(), shard_size=2,
                                 completed={('0', 'PER-001', 1)})
        self.assertEqual(meta['expected'], 90)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / '.sael' / 'coverage'
            directory.mkdir(parents=True)
            path = directory / 'plans.sqlite3'
            first = persist(path, meta, shards)
            self.assertTrue(first['complete'])
            self.assertEqual(persist(path, meta, shards), first)
            db = readonly(path)
            try:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM shards').fetchone()[0], 2)
                task = db.execute('SELECT id FROM tasks ORDER BY shard,id LIMIT 1').fetchone()[0]
            finally:
                db.close()
            view = workbench_page(tmp, 'S', 'p', task_id=task)
            self.assertTrue(view['stale'])
            self.assertTrue(view['detail']['obligations'])
            with patch('planner_workbench.workbench_page', return_value=dict(available=True, stale=False, complete=True)):
                preview_budget = budget_preview(tmp, 'S', 'p', task, {'limits': {'SIMPLE_TEXT': 1000}})
                self.assertEqual(preview_budget['qualityEvaluation'], 'NOT_RUN')
                args = (tmp, 'S', 'p', [task], 'split', 'BUDGET_EXCEEDED', 'reviewer', 'smaller output',
                        view['detail']['shardDigest'])
                preview = revise(*args)
                revise(*args, preview_digest=preview['previewDigest'], commit=True)
            updated = workbench_page(tmp, 'S', 'p', task_id=task)
            self.assertEqual(updated['detail']['task']['status'], 'SUPERSEDED')
