"""#115: real responses of the planning-job routes (rtl and requirements) must satisfy the documented schemas."""
import json
import sys
import time
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def validator(path, status, method='post'):
    schema = API['paths'][path][method]['responses'][str(status)]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class PlanJobResponses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = SimpleNamespace(project=ROOT / 'examples/sync_fifo', profile=None, server_port=8765,
                                 task_providers=(), task_adapters={})
        cls.state = serve.State(server)
        cls.model = cls.state.publish(model_loader.load(ROOT / 'examples/sync_fifo'))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project = cls.state.project
        cls.server.state = cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def get(self, path):
        request = Request(self.base + path, headers={'X-SAEL-Session': self.state.token})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def post(self, path, body, confirm=True):
        headers = {'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json',
                   'Origin': self.base}
        if confirm:
            headers['X-SAEL-Confirm'] = 'yes'
        request = Request(self.base + path, data=json.dumps(body).encode(), headers=headers, method='POST')
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def wait_finished(self, kind, job, snap):
        for _ in range(200):
            status, body = self.get(f'/api/v1/tasks/{kind}/plan-jobs/{job}?snapshot={snap}')
            if status == 200 and body['data']['state'] in ('completed', 'canceled', 'failed'):
                self.state.plan_job_slots.acquire()  # the slot is freed after the state is set; wait for it
                self.state.plan_job_slots.release()
                return body['data']
            time.sleep(0.1)
        self.fail('job never finished')

    BODIES = {'rtl': lambda snap: {'snapshotId': snap, 'artifactId': 'ART-RTL', 'requirementIds': ['REQ-FIFO-001']},
              'requirements': lambda snap: {'snapshotId': snap, 'artifactId': 'ART-SPEC'},
              'patterns': lambda snap: {'snapshotId': snap, 'requirementIds': ['REQ-FIFO-002']}}

    def run_kind(self, kind):
        snap = self.model.snapshot_id
        start = f'/api/v1/tasks/{kind}/plan-jobs'
        status, body = self.post(start, self.BODIES[kind](snap))
        self.assertEqual(status, 202, body)
        validator(start, 202).validate(body)
        self.assertEqual(body['data']['state'], 'queued')
        self.assertEqual(body['data']['snapshotId'], snap)
        job = body['data']['jobId']
        item = f'{start}/{job}'
        status, body = self.get(f'{item}?snapshot={snap}')
        self.assertEqual(status, 200, body)
        validator(start + '/{jobId}', 200, 'get').validate(body)
        final = self.wait_finished(kind, job, snap)
        status, body = self.get(f'{item}?snapshot={snap}')
        validator(start + '/{jobId}', 200, 'get').validate(body)
        self.assertEqual(final['state'], 'completed', final)
        self.assertIn('result', final)
        status, body = self.post(item + '/cancel', {'snapshotId': snap})
        self.assertEqual(status, 200, body)
        validator(start + '/{jobId}/cancel', 200).validate(body)
        self.assertEqual(body['data']['jobId'], job)
        return job

    def test_rtl_job_lifecycle_matches_the_documented_schemas(self):
        self.run_kind('rtl')

    def test_requirements_job_lifecycle_matches_the_documented_schemas(self):
        self.run_kind('requirements')

    def test_patterns_job_lifecycle_matches_the_documented_schemas(self):
        self.run_kind('patterns')

    def test_patterns_job_cancel_does_not_publish_a_plan(self):
        from threading import Event
        entered, release = Event(), Event()
        original = serve.task_router._pattern_context_index

        def blocked_index(model, cancel_event=None):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test timeout')
            return original(model, cancel_event)

        snap = self.model.snapshot_id
        with patch.object(serve.task_router, '_pattern_context_index', side_effect=blocked_index):
            status, body = self.post('/api/v1/tasks/patterns/plan-jobs', self.BODIES['patterns'](snap))
            self.assertEqual(status, 202, body)
            job = body['data']['jobId']
            try:
                self.assertTrue(entered.wait(5))
                status, body = self.post(f'/api/v1/tasks/patterns/plan-jobs/{job}/cancel', {'snapshotId': snap})
                self.assertEqual(status, 200, body)
            finally:
                release.set()
            final = self.wait_finished('patterns', job, snap)
        self.assertEqual(final['state'], 'canceled')
        self.assertNotIn('result', final)

    def test_a_job_of_one_kind_is_not_reachable_through_the_other(self):
        snap = self.model.snapshot_id
        status, body = self.post('/api/v1/tasks/rtl/plan-jobs', self.BODIES['rtl'](snap))
        job = body['data']['jobId']
        status, body = self.get(f'/api/v1/tasks/requirements/plan-jobs/{job}?snapshot={snap}')
        self.assertEqual(status, 409, body)
        status, body = self.post(f'/api/v1/tasks/requirements/plan-jobs/{job}/cancel', {'snapshotId': snap})
        self.assertEqual(status, 409, body)
        self.wait_finished('rtl', job, snap)  # release the planning slot for the other tests

    def test_start_rejects_a_missing_snapshot_with_422_and_without_confirm_with_403(self):
        status, body = self.post('/api/v1/tasks/requirements/plan-jobs', {'artifactId': 'ART-SPEC'})
        self.assertEqual(status, 422, body)
        status, _ = self.post('/api/v1/tasks/requirements/plan-jobs', self.BODIES['requirements'](self.model.snapshot_id), confirm=False)
        self.assertEqual(status, 403)


if __name__ == '__main__':
    unittest.main()
