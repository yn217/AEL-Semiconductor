"""#115: real 202 responses of POST /api/v1/tasks/{patterns,requirements,reviews}/execute satisfy the documented schema."""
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
from unit.test_conflict_review import Reviewer
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[2] / "tests"))
from unit.test_pattern_task import LocalPatternProvider
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_requirement_task import LocalRequirementProvider

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def validator(path):
    schema = API['paths'][path]['post']['responses']['202']['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


KINDS = {
    'patterns': (LocalPatternProvider, 'propose_pattern', '/api/v1/tasks/patterns/plan',
                 {'requirementIds': ['REQ-FIFO-001'], 'externalAllowed': False}),
    'requirements': (LocalRequirementProvider, 'extract_requirement', '/api/v1/tasks/requirements/plan',
                     {'artifactId': 'ART-SPEC', 'maxSliceBytes': 4096}),
    'reviews': (Reviewer, 'review_conflict', '/api/v1/tasks/reviews/plan', {'traceId': 'TR-RTL-001'}),
}


class TaskExecuteKinds(unittest.TestCase):
    def serve_kind(self, kind):
        factory, capability, plan_path, plan_body = KINDS[kind]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp.name) / 'fixture',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        provider = factory()
        spec = ProviderSpec('MODEL-B', getattr(provider, 'model_id', 'Fixture'), frozenset({capability}),
                            500_000, frozenset({'internal'}), is_local=True)
        state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(spec,), task_adapters={'MODEL-B': provider}, external_send_enabled=False))
        model = state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.project, server.state = state.project, state
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=2)))
        base = f'http://127.0.0.1:{server.server_port}'

        def call(method, path, body=None, confirm=True):
            headers = {'X-SAEL-Session': state.token}
            data = None
            if body is not None:
                headers.update({'Content-Type': 'application/json', 'Origin': base})
                if confirm:
                    headers['X-SAEL-Confirm'] = 'yes'
                data = json.dumps(body).encode()
            try:
                with urlopen(Request(base + path, data=data, headers=headers, method=method), timeout=30) as r:
                    return r.status, json.loads(r.read())
            except HTTPError as error:
                return error.code, json.loads(error.read())

        return state, model, call, plan_path, plan_body

    def check(self, kind):
        state, model, call, plan_path, plan_body = self.serve_kind(kind)
        snap = model.snapshot_id
        path = f'/api/v1/tasks/{kind}/execute'
        status, plan = call('POST', plan_path, dict(plan_body, snapshotId=snap))
        self.assertEqual((status, plan['data']['status']), (200, 'queued'), plan)
        self.assertEqual(call('POST', path, {'taskId': plan['data']['taskId'], 'snapshotId': snap}, confirm=False)[0], 403)
        status, body = call('POST', path, {'taskId': plan['data']['taskId'], 'snapshotId': snap})
        self.assertEqual(status, 202, body)
        validator(path).validate(body)
        self.assertEqual(set(body['data']), {'jobId', 'taskId', 'snapshotId', 'profileId', 'state',
                                             'completedUnits', 'totalUnits', 'message'})
        for _ in range(600):                       # wait for the worker so its slot is free
            if state.task_jobs[body['data']['jobId']]['state'] in ('completed', 'failed'):
                break
            time.sleep(0.05)
        self.assertTrue(state.task_slots.acquire(timeout=10))
        state.task_slots.release()
        self.assertEqual(call('POST', path, {'taskId': 'TASK-NONE', 'snapshotId': snap})[0], 409)
        self.assertEqual(call('POST', path, {'taskId': 'TASK-X'})[0], 422)

    def test_patterns_execute(self):
        self.check('patterns')

    def test_requirements_execute(self):
        self.check('requirements')

    def test_reviews_execute(self):
        self.check('reviews')

    def test_schema_rejects_a_job_with_extra_or_missing_fields(self):
        good = {'snapshotId': 's', 'profileId': 'p', 'data': {'jobId': 'J', 'taskId': 'T', 'snapshotId': 's',
                'profileId': 'p', 'state': 'queued', 'completedUnits': 0, 'totalUnits': 1, 'message': 'm'}}
        for kind in KINDS:
            v = validator(f'/api/v1/tasks/{kind}/execute')
            self.assertTrue(v.is_valid(good))
            self.assertFalse(v.is_valid(dict(good, data=dict(good['data'], data=None))))
            self.assertFalse(v.is_valid({'data': good['data']}))


if __name__ == '__main__':
    unittest.main()
