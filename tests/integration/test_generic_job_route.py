"""#115 / REM-014: GET /api/v1/jobs/{jobId} gives one uniform progress view over task, plan and index jobs."""
import json
import sys
import time
import unittest
from threading import Event
from unittest.mock import patch
from urllib.parse import urlencode

ROOT = __import__('pathlib').Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import serve
from jsonschema import Draft202012Validator
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration import test_rtl_plan_page_responses as plan_page

API = plan_page.API
Base = plan_page.RtlPlanPageResponses


def validator(status='200'):
    schema = API['paths']['/api/v1/jobs/{jobId}']['get']['responses'][status]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class GenericJobRoute(Base):
    def job(self, job_id, snapshot=None, profile=None):
        query = urlencode({'snapshot': snapshot or self.model.snapshot_id, 'profile': profile or self.model.profile})
        return self.call('GET', f'/api/v1/jobs/{job_id}?{query}', None)

    def start(self, release):
        snap = self.model.snapshot_id
        status, plan = self.call('POST', '/api/v1/tasks/rtl/plan',
            {'snapshotId': snap, 'artifactId': 'ART-RTL', 'requirementIds': ['REQ-FIFO-001']})
        self.assertEqual(status, 200, plan)
        started = Event()

        def slow(*_a, **_k):
            started.set()
            release.wait(10)
            return {'proposals': [], 'unresolved': [], 'searchedArtifactIds': ['ART-RTL']}

        patcher = patch.object(serve.task_router, 'execute_assignment', side_effect=slow)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(release.set)
        status, body = self.call('POST', '/api/v1/tasks/rtl/execute', {'taskId': plan['data']['taskId'], 'snapshotId': snap})
        self.assertEqual(status, 202, body)
        self.assertTrue(started.wait(10))
        return body['data']['jobId']

    def wait(self, job, wanted):
        for _ in range(300):
            status, body = self.job(job)
            self.assertEqual(status, 200, body)
            if body['data']['state'] in wanted:
                return body
            time.sleep(0.05)
        self.fail(f'{job} never reached {wanted}')

    def test_task_job_progress_cancel_resume_and_completion(self):
        release = Event()
        job = self.start(release)
        status, body = self.job(job)
        self.assertEqual(status, 200, body)
        validator().validate(body)
        self.assertEqual(body['data']['state'], 'running')
        self.assertEqual((body['snapshotId'], body['profileId']), (self.model.snapshot_id, self.model.profile))
        self.call('POST', f'/api/v1/tasks/rtl/jobs/{job}/cancel', {'snapshotId': self.model.snapshot_id})
        release.set()
        canceled = self.wait(job, {'canceled'})
        validator().validate(canceled)
        self.call('POST', f'/api/v1/tasks/rtl/jobs/{job}/resume', {'snapshotId': self.model.snapshot_id})
        done = self.wait(job, {'completed'})
        validator().validate(done)
        self.assertEqual(done['data']['completedUnits'], done['data']['totalUnits'])

    def test_plan_job_is_visible_through_the_generic_route(self):
        snap = self.model.snapshot_id
        status, body = self.call('POST', '/api/v1/tasks/rtl/plan-jobs',
            {'snapshotId': snap, 'artifactId': 'ART-RTL', 'requirementIds': ['REQ-FIFO-001']})
        job = body['data']['jobId']
        done = self.wait(job, {'completed', 'failed', 'canceled'})
        validator().validate(done)
        self.assertEqual(done['data']['state'], 'completed')

    def test_index_job_is_visible_through_the_generic_route(self):
        job = self.state._start_index_job(force=True, verify=True)
        done = self.wait(job, {'completed', 'failed', 'canceled'})
        validator().validate(done)
        self.assertEqual(done['data']['jobId'], job)

    def test_stale_task_job_is_reported_as_canceled_by_the_generic_route(self):
        job = self.start(Event())
        with self.state.task_lock:
            self.state.task_jobs[job]['state'] = 'stale'
        status, body = self.job(job)
        self.assertEqual(status, 200, body)
        validator().validate(body)
        self.assertEqual(body['data']['state'], 'canceled')

    def test_a_cancelling_index_job_is_still_running_and_an_unknown_state_is_not_success(self):
        snap = self.model.snapshot_id
        with serve.INIT:
            self.state.index_jobs['INDEXJOB-CANCELLING'] = {'jobId': 'INDEXJOB-CANCELLING', 'state': 'cancelling',
                                                           'message': 'winding down'}
            self.state.index_jobs['INDEXJOB-ODD'] = {'jobId': 'INDEXJOB-ODD', 'state': 'bogus', 'message': 'm'}
        self.addCleanup(lambda: [self.state.index_jobs.pop(k, None) for k in ('INDEXJOB-CANCELLING', 'INDEXJOB-ODD')])
        status, body = self.job('INDEXJOB-CANCELLING')
        self.assertEqual((status, body['data']['state']), (200, 'running'), body)
        validator().validate(body)
        status, body = self.job('INDEXJOB-ODD')
        self.assertEqual((status, body['data']['state']), (200, 'failed'), body)    # never reported as success
        self.assertIn('bogus', body['data']['message'])

    def test_a_restored_job_without_result_data_is_still_reported(self):
        snap = self.model.snapshot_id
        with self.state.task_lock:
            self.state.task_jobs['TASKJOB-RESTORED'] = {'jobId': 'TASKJOB-RESTORED', 'taskId': 'TASK-R',
                'snapshotId': snap, 'profileId': self.model.profile, 'state': 'completed',
                'completedUnits': 2, 'totalUnits': 2, 'message': 'restored'}      # no data / diagnostics keys
        self.addCleanup(lambda: self.state.task_jobs.pop('TASKJOB-RESTORED', None))
        status, body = self.job('TASKJOB-RESTORED')
        self.assertEqual(status, 200, body)
        validator().validate(body)
        self.assertEqual((body['data']['completedUnits'], body['data']['totalUnits']), (2, 2))

    def test_error_paths(self):
        snap = self.model.snapshot_id
        self.assertEqual(self.job('TASKJOB-NONE')[0], 404)
        self.assertEqual(self.job('x' * 129)[0], 404)         # route pattern rejects over-long ids
        status, body = self.call('GET', f'/api/v1/jobs/TASKJOB-NONE?snapshot={snap}', None)
        self.assertEqual(status, 400, body)
        self.assertEqual(self.call('GET', f'/api/v1/jobs/TASKJOB-NONE?snapshot={snap}&profile=p&x=1', None)[0], 400)
        index = self.state._start_index_job(force=True, verify=True)
        self.wait(index, {'completed', 'failed', 'canceled'})
        self.assertEqual(self.job(index, snapshot='a' * 64)[0], 409)
        self.assertEqual(self.job(index, profile='other')[0], 409)
        self.assertEqual(self.job(index)[0], 200)

    def test_schema_rejects_bad_jobs(self):
        v = validator()
        good = {'snapshotId': 's', 'profileId': 'p', 'diagnostics': [], 'nextCursor': None,
                'data': {'jobId': 'J', 'state': 'running', 'completedUnits': 0, 'totalUnits': None, 'message': 'm'}}
        self.assertTrue(v.is_valid(good))
        self.assertFalse(v.is_valid(dict(good, data=dict(good['data'], state='stale'))))
        self.assertFalse(v.is_valid(dict(good, data=dict(good['data'], completedUnits=-1))))


for name in [n for n in dir(Base) if n.startswith('test_')]:
    if name not in GenericJobRoute.__dict__:
        setattr(GenericJobRoute, name, None)
del Base

if __name__ == '__main__':
    unittest.main()
