from contextlib import closing
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

import ai_task_planner as planner
import extraction_perspectives as perspectives
import readonly_scope_cache
from sael.verification import coverage_reprocessing as work


class CoveragePerspectiveQueueTests(unittest.TestCase):
    def test_assignment_queues_exact_obligation_without_external_send(self):
        library = perspectives.common_library()
        perspective = perspectives.active_perspectives(library)[0]
        pid, revision = perspective['perspectiveId'], perspective['revision']
        mid = planner.digest(['E', pid, revision])
        scope = dict(coverageScopeId='C', snapshotId='S', profileId='P', generation=1, documents=[],
                     storeVersion=1, entries=[dict(entryId='E', occurrenceId='O', processingRole='PRIMARY')])
        preview = dict(family='COV-004', axis='PROCESSED', targets=[dict(id=mid, refs=['E', pid])], skipped=[])
        with tempfile.TemporaryDirectory() as root:
            Path(root, '.sael', 'coverage').mkdir(parents=True)
            with closing(work.ledger.open_db(root)) as db:
                db.execute('INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (work.scope_binding(scope), 'M', 'COV-004', 'PROCESSED', '{}', '{}',
                            'FIXED', 'PUBLISHED', 1, '1', '[]', '{}', 0))
            with patch.object(work.resolution, 'preview', return_value=preview), \
                 patch.object(readonly_scope_cache, 'current_scope', return_value=([], scope)):
                p = work.plan(root, scope, 'M', [mid], 'owner', 'check')
                assignment = work.assign(root, scope, 'M', [mid], 'owner', 'check', p['previewDigest'])
                rid = assignment['requestId']
                q = work.queue_preview(root, scope, 'M', rid)
                self.assertEqual(q['plan']['targets'][0]['occurrenceId'], 'O')
                with self.assertRaises(ValueError):
                    work.queue(root, scope, 'M', rid, 'wrong')
                first = work.queue(root, scope, 'M', rid, q['previewDigest'])
                second = work.queue(root, scope, 'M', rid, q['previewDigest'])
                self.assertEqual(first['items'][0]['status'], 'QUEUED')
                self.assertEqual(second['items'][0]['status'], 'ALREADY_QUEUED')
                self.assertFalse(first['externalSend'])


if __name__ == '__main__':
    unittest.main()
