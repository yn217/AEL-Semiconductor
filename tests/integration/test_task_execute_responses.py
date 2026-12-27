"""#115: real 202 responses of POST /api/v1/tasks/{checkpoints,impacts}/execute satisfy the documented schemas."""
import json
import shutil
import sys
import tempfile
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import model_loader
import serve
from task_router import ProviderSpec
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_change_impact import ImpactProvider
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_checkpoint_task import CheckpointProvider

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
CHECKPOINT = '/api/v1/tasks/checkpoints/execute'
IMPACT = '/api/v1/tasks/impacts/execute'
RTL = '/api/v1/tasks/rtl/execute'


def validator(path):
    schema = API['paths'][path]['post']['responses']['202']['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class Providers:
    """Routes both task kinds to one local adapter that answers each with its own fixture provider."""
    provider_id, model_id, is_local = 'MODEL-B', 'local-test', True

    def __init__(self):
        self.checkpoint, self.impact = CheckpointProvider(), ImpactProvider()
        self.model_id = self.checkpoint.model_id

    def __getattr__(self, name):
        return getattr(self.checkpoint, name)

    def generate(self, task, assignment):
        target = self.impact if task.kind == 'review_change_impact' else self.checkpoint
        return target.generate(task, assignment)


class TaskExecuteResponses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(cls.tmp.name) / 'fixture',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        baseline = model_loader.load(project)
        rtl = project / 'rtl/sync_fifo.sv'
        rtl.write_text(rtl.read_text(encoding='utf8') + '\n// changed for impact review\n', encoding='utf8')
        cls.current = model_loader.load(project, full=True)
        provider = Providers()
        spec = ProviderSpec('MODEL-B', provider.model_id, frozenset({'propose_checkpoint_links', 'review_change_impact', 'propose_rtl_links'}),
                            600_000, frozenset({'internal'}), is_local=True)
        cls.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(spec,), task_adapters={'MODEL-B': provider}, external_send_enabled=False))
        cls.state.publish(cls.current)
        cls.state.versions = (cls.current, baseline)

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project, cls.server.state = cls.state.project, cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.tmp.cleanup()

    def call(self, method, path, body=None, confirm=True):
        headers = {'X-SAEL-Session': self.state.token}
        data = None
        if body is not None:
            headers.update({'Content-Type': 'application/json', 'Origin': self.base})
            if confirm:
                headers['X-SAEL-Confirm'] = 'yes'
            data = json.dumps(body).encode()
        try:
            with urlopen(Request(self.base + path, data=data, headers=headers, method=method), timeout=30) as r:
                return r.status, json.loads(r.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def finish(self, job):
        snap = self.current.snapshot_id
        for _ in range(300):
            status, body = self.call('GET', f'/api/v1/tasks/rtl/jobs/{job}?snapshot={snap}')
            if body['data']['state'] in ('completed', 'failed'):
                self.state.task_slots.acquire()   # the slot is freed after the final state; wait for it
                self.state.task_slots.release()
                return body['data']['state']
            time.sleep(0.05)
        self.fail('job never finished')

    def run_kind(self, plan_path, plan_body, execute_path):
        snap = self.current.snapshot_id
        status, plan = self.call('POST', plan_path, dict(plan_body, snapshotId=snap))
        self.assertEqual((status, plan['data']['status']), (200, 'queued'), plan)
        status, body = self.call('POST', execute_path, {'taskId': plan['data']['taskId'], 'snapshotId': snap})
        self.assertEqual(status, 202, body)
        validator(execute_path).validate(body)
        self.assertEqual(body['data']['snapshotId'], snap)
        self.assertEqual(self.finish(body['data']['jobId']), 'completed')
        return plan['data']['taskId']

    def test_checkpoint_execute_response_matches_the_schema(self):
        task = self.run_kind('/api/v1/tasks/checkpoints/plan',
                             {'patternId': 'VP-FIFO-001-01', 'artifactId': 'ART-SVA'}, CHECKPOINT)
        status, body = self.call('POST', CHECKPOINT, {'taskId': task, 'snapshotId': self.current.snapshot_id})
        self.assertEqual(status, 409, body)                       # the plan is consumed by the first execute

    def test_impact_execute_response_matches_the_schema(self):
        self.run_kind('/api/v1/tasks/impacts/plan', {}, IMPACT)

    def test_rtl_execute_response_matches_the_schema(self):
        snap = self.current.snapshot_id
        status, plan = self.call('POST', '/api/v1/tasks/rtl/plan',
            {'snapshotId': snap, 'artifactId': 'ART-RTL', 'requirementIds': ['REQ-FIFO-001']})
        self.assertEqual((status, plan['data']['status']), (200, 'queued'), plan)
        status, body = self.call('POST', RTL, {'taskId': plan['data']['taskId'], 'snapshotId': snap})
        self.assertEqual(status, 202, body)
        validator(RTL).validate(body)
        self.assertEqual(set(body['data']), {'jobId', 'taskId', 'snapshotId', 'profileId', 'state',
                                             'completedUnits', 'totalUnits', 'message'})
        for _ in range(300):                      # let the worker finish so its slot is free for other tests
            state = self.call('GET', f"/api/v1/tasks/rtl/jobs/{body['data']['jobId']}?snapshot={snap}")[1]['data']['state']
            if state in ('completed', 'failed'):
                break
            time.sleep(0.05)
        self.state.task_slots.acquire()
        self.state.task_slots.release()

    def test_execute_refuses_without_confirm_and_for_unknown_or_malformed_requests(self):
        snap = self.current.snapshot_id
        for path in (CHECKPOINT, IMPACT, RTL):
            self.assertEqual(self.call('POST', path, {'taskId': 'TASK-X', 'snapshotId': snap}, confirm=False)[0], 403)
            self.assertEqual(self.call('POST', path, {'taskId': 'TASK-NONE', 'snapshotId': snap})[0], 409)
            self.assertEqual(self.call('POST', path, {'taskId': 'TASK-X'})[0], 422)

    def test_schema_rejects_bad_job_state_and_missing_fields(self):
        for path in (CHECKPOINT, IMPACT, RTL):
            v = validator(path)
            good = {'snapshotId': 's', 'profileId': 'p', 'data': {'jobId': 'J', 'taskId': 'T', 'snapshotId': 's',
                    'profileId': 'p', 'state': 'queued', 'completedUnits': 0, 'totalUnits': 1, 'message': 'm'}}
            self.assertTrue(v.is_valid(good))
            self.assertFalse(v.is_valid(dict(good, data=dict(good['data'], state='bogus'))))
            self.assertFalse(v.is_valid(dict(good, data={k: x for k, x in good['data'].items() if k != 'jobId'})))
            self.assertFalse(v.is_valid(dict(good, data=dict(good['data'], extra=1))))


if __name__ == '__main__':
    unittest.main()
