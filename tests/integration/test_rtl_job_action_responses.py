"""#115: real responses of POST /api/v1/tasks/rtl/jobs/{jobId}/cancel and /resume satisfy the documented schemas."""
import json
import sys
import time
import unittest
from threading import Event
from unittest.mock import patch

ROOT = __import__('pathlib').Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import serve
from jsonschema import Draft202012Validator
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration import test_rtl_plan_page_responses as plan_page
API, Base = plan_page.API, plan_page.RtlPlanPageResponses


def validator(path, status):
    schema = API['paths'][path]['post']['responses'][str(status)]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


CANCEL = '/api/v1/tasks/rtl/jobs/{jobId}/cancel'
RESUME = '/api/v1/tasks/rtl/jobs/{jobId}/resume'


class RtlJobActionResponses(Base):
    def start_job(self, release):
        snap = self.model.snapshot_id
        status, body = self.call('POST', '/api/v1/tasks/rtl/plan',
            {'snapshotId': snap, 'artifactId': 'ART-RTL', 'requirementIds': ['REQ-FIFO-001']})
        self.assertEqual(status, 200, body)
        started = Event()

        def slow(*_a, **_k):
            started.set()
            release.wait(10)
            return {'proposals': [], 'unresolved': [], 'searchedArtifactIds': ['ART-RTL']}

        patcher = patch.object(serve.task_router, 'execute_assignment', side_effect=slow)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(release.set)
        status, body = self.call('POST', '/api/v1/tasks/rtl/execute',
            {'taskId': body['data']['taskId'], 'snapshotId': snap})
        self.assertEqual(status, 202, body)
        self.assertTrue(started.wait(10))
        return body['data']['jobId']

    def state_of(self, job):
        return self.call('GET', f"/api/v1/tasks/rtl/jobs/{job}?snapshot={self.model.snapshot_id}", None)[1]['data']['state']

    def wait_state(self, job, wanted):
        for _ in range(300):
            if self.state_of(job) in wanted:
                return
            time.sleep(0.05)
        self.fail(f'job never reached {wanted}')

    def test_cancel_then_resume_responses_match_the_schemas(self):
        snap = self.model.snapshot_id
        release = Event()
        job = self.start_job(release)
        status, body = self.call('POST', f'/api/v1/tasks/rtl/jobs/{job}/cancel', {'snapshotId': snap})
        self.assertEqual(status, 200, body)
        validator(CANCEL, 200).validate(body)
        self.assertEqual(body['data']['jobId'], job)
        self.assertEqual(body['data']['state'], 'running')      # cooperative: the current assignment finishes first
        release.set()
        self.wait_state(job, {'canceled'})
        status, body = self.call('POST', f'/api/v1/tasks/rtl/jobs/{job}/cancel', {'snapshotId': snap})
        self.assertEqual(status, 200, body)                      # canceled job: unchanged
        validator(CANCEL, 200).validate(body)
        self.assertEqual(body['data']['state'], 'canceled')
        status, body = self.call('POST', f'/api/v1/tasks/rtl/jobs/{job}/resume', {'snapshotId': snap})
        self.assertEqual(status, 202, body)
        validator(RESUME, 202).validate(body)
        self.assertIn(body['data']['state'], {'queued', 'running'})
        self.wait_state(job, {'completed'})

    def test_error_paths_are_not_success_shapes(self):
        snap = self.model.snapshot_id
        self.assertEqual(self.call('POST', '/api/v1/tasks/rtl/jobs/JOB-NONE/cancel', {'snapshotId': snap})[0], 409)
        self.assertEqual(self.call('POST', '/api/v1/tasks/rtl/jobs/JOB-NONE/resume', {'snapshotId': snap})[0], 409)
        self.assertEqual(self.call('POST', '/api/v1/tasks/rtl/jobs/JOB-NONE/cancel', {'snapshotId': 3})[0], 422)

    def test_schema_rejects_bad_state_and_missing_fields(self):
        v = validator(CANCEL, 200)
        self.assertFalse(v.is_valid({'data': {'jobId': 'J', 'state': 'bogus'}}))
        self.assertFalse(v.is_valid({'snapshotId': 'x'}))


for name in [n for n in dir(Base) if n.startswith('test_')]:
    setattr(RtlJobActionResponses, name, None)  # reuse only the server/plan setup, not the page tests

del Base  # keep the page tests of the base class out of this module's discovery

if __name__ == '__main__':
    unittest.main()
