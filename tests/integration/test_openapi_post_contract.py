"""#115: POST paths and the elaboration job routes of api/openapi.json against the real HTTP server.

Positive: every documented POST path is routed, and real responses validate against their documented schema.
Negative: documented error statuses come back with the Error body. The failed/canceled elaboration states are produced
by replacing elaboration.run (the worker), not by a real timeout or user cancel; the HTTP, job table and schema are real."""
import json
import re
import sys
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve
from source_index import IndexCancelled

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def validator(schema):
    return Draft202012Validator(dict(schema, components=API['components']))


def response_validator(path, method, status):
    return validator(API['paths'][path][method]['responses'][str(status)]['content']['application/json']['schema'])


ERROR = validator({'$ref': '#/components/schemas/Error'})


class Base(unittest.TestCase):
    def setUp(self):
        self.state = serve.State(SimpleNamespace(project=ROOT / 'examples/sync_fifo', profile=None, server_port=8765,
                                                 task_providers=(), task_adapters={}, external_send_enabled=False))
        self.model = self.state.publish(model_loader.load(ROOT / 'examples/sync_fifo'))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.project, self.server.state = self.state.project, self.state
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def call(self, method, path, body=None, session=True, confirm=True):
        headers = {}
        if session:
            headers['X-SAEL-Session'] = self.state.token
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

    def expect_error(self, status, *args, **kwargs):
        got, body = self.call(*args, **kwargs)
        self.assertEqual(got, status, body)
        ERROR.validate(body)
        self.assertEqual(body['code'], str(status))
        return body


class PostRoutesServed(Base):
    def test_every_documented_post_path_is_routed(self):
        unknown_status, unknown_body = self.call('POST', '/api/v1/zz-no-such-route', {})
        self.assertEqual((unknown_status, unknown_body['message']), (404, 'Unknown route'))   # the control
        unrouted = []
        for template, methods in API['paths'].items():
            if 'post' not in methods:
                continue
            path = re.sub(r'\{[^}]+\}', 'X', template)
            status, body = self.call('POST', path, {})
            if (status, body.get('message')) == (404, 'Unknown route'):
                unrouted.append(template)
        self.assertEqual(unrouted, [])

    def test_projects_errors_carry_the_error_body(self):
        self.expect_error(401, 'POST', '/api/v1/projects', {'action': 'list'}, session=False)
        self.expect_error(403, 'POST', '/api/v1/projects', {'action': 'list'}, confirm=False)
        self.expect_error(503, 'POST', '/api/v1/projects', {'action': 'list'})        # no project sessions registered
        for code in ('401', '403', '422', '503'):
            self.assertEqual(API['paths']['/api/v1/projects']['post']['responses'][code]['content']['application/json']['schema'],
                             {'$ref': '#/components/schemas/Error'})


class ElaborationJobContract(Base):
    def start(self, snapshot=None):
        return self.call('POST', '/api/v1/elaboration/jobs', {'snapshotId': snapshot or self.model.snapshot_id})

    def poll(self, job_id, snapshot=None):
        deadline = time.monotonic() + 30
        while True:
            status, body = self.call('GET', f'/api/v1/elaboration/jobs/{job_id}?snapshot={snapshot or self.model.snapshot_id}')
            self.assertEqual(status, 200, body)
            response_validator('/api/v1/elaboration/jobs/{jobId}', 'get', 200).validate(body)
            if body['data']['state'] not in ('queued', 'running') or time.monotonic() > deadline:
                return body['data']
            time.sleep(.05)

    def test_start_poll_and_cached_completion_follow_the_schema(self):
        status, body = self.start()
        self.assertEqual(status, 202, body)
        response_validator('/api/v1/elaboration/jobs', 'post', 202).validate(body)
        job = body['data']
        self.assertRegex(job['jobId'], r'^ELAB-[0-9A-F]+$')
        self.assertEqual(self.poll(job['jobId'])['state'], 'completed')
        status, body = self.start()                       # result is cached now: no new job, no jobId
        self.assertEqual(status, 202)
        response_validator('/api/v1/elaboration/jobs', 'post', 202).validate(body)
        self.assertEqual(body['data'], {'snapshotId': self.model.snapshot_id, 'state': 'completed'})

    def test_cancel_reaches_canceled_state_and_is_idempotent(self):
        def blocked(model, cancel_event=None, **_options):
            self.assertTrue(cancel_event.wait(10))
            raise IndexCancelled()
        with patch('elaboration.run', side_effect=blocked):
            status, body = self.start()
            self.assertEqual(status, 202, body)
            job_id = body['data']['jobId']
            path = f'/api/v1/elaboration/jobs/{job_id}/cancel'
            status, body = self.call('POST', path, {'snapshotId': self.model.snapshot_id})
            self.assertEqual(status, 200, body)
            response_validator('/api/v1/elaboration/jobs/{jobId}/cancel', 'post', 200).validate(body)
            self.assertEqual(self.poll(job_id)['state'], 'canceled')
            status, body = self.call('POST', path, {'snapshotId': self.model.snapshot_id})   # finished job keeps its state
            self.assertEqual((status, body['data']['state']), (200, 'canceled'))
            response_validator('/api/v1/elaboration/jobs/{jobId}/cancel', 'post', 200).validate(body)
        self.assertIsNone(getattr(self.model, 'elaboration_result', None))

    def test_failed_job_reports_error_code_and_message(self):
        with patch('elaboration.run', side_effect=ValueError('limit')):
            status, body = self.start()
            job = self.poll(body['data']['jobId'])
        self.assertEqual((job['state'], job['errorCode']), ('failed', 'invalid_input'))
        self.assertTrue(job['message'])
        response_validator('/api/v1/elaboration/jobs/{jobId}', 'get', 200).validate(dict(data=job))

    def test_busy_slot_is_503_with_error_body(self):
        self.assertTrue(self.state.elaboration_jobs.slot.acquire(blocking=False))
        self.addCleanup(self.state.elaboration_jobs.slot.release)
        body = self.expect_error(503, 'POST', '/api/v1/elaboration/jobs', {'snapshotId': self.model.snapshot_id})
        self.assertEqual(body['message'], 'Elaboration is busy')

    def test_request_errors_carry_the_error_body(self):
        snapshot = self.model.snapshot_id
        self.expect_error(401, 'POST', '/api/v1/elaboration/jobs', {'snapshotId': snapshot}, session=False)
        self.expect_error(403, 'POST', '/api/v1/elaboration/jobs', {'snapshotId': snapshot}, confirm=False)
        self.expect_error(422, 'POST', '/api/v1/elaboration/jobs', {})
        self.expect_error(422, 'POST', '/api/v1/elaboration/jobs', {'snapshotId': snapshot, 'extra': 1})
        self.expect_error(422, 'POST', '/api/v1/elaboration/jobs', {'snapshotId': 7})
        self.assertTrue(self.expect_error(409, 'POST', '/api/v1/elaboration/jobs', {'snapshotId': 'f' * 64})['retryable'])
        self.expect_error(400, 'GET', '/api/v1/elaboration/jobs/ELAB-1')
        self.expect_error(409, 'GET', f'/api/v1/elaboration/jobs/ELAB-1?snapshot={snapshot}')
        self.expect_error(422, 'POST', '/api/v1/elaboration/jobs/ELAB-1/cancel', {})
        self.expect_error(409, 'POST', '/api/v1/elaboration/jobs/ELAB-1/cancel', {'snapshotId': snapshot})

    def test_job_of_another_snapshot_is_refused(self):
        status, body = self.start()
        job_id = body['data']['jobId']
        self.poll(job_id)
        self.expect_error(409, 'GET', f'/api/v1/elaboration/jobs/{job_id}?snapshot={"f" * 64}')
        self.expect_error(409, 'POST', f'/api/v1/elaboration/jobs/{job_id}/cancel', {'snapshotId': 'f' * 64})


class BrowseAndNewGetErrors(Base):
    def requirement(self):
        return next(r for r, v in self.model.records.items() if v.get('kind') == 'Requirement')

    def test_pattern_catalog_errors_carry_the_error_body(self):
        snapshot = self.model.snapshot_id
        self.expect_error(404, 'GET', f'/api/browse/{snapshot}/pattern-catalog/REQ-NO-SUCH')
        self.expect_error(400, 'GET', f'/api/browse/{snapshot}/pattern-catalog/{self.requirement()}?desc=2')

    def test_impact_overview_without_browse_index_is_a_retryable_409(self):
        snapshot = self.model.snapshot_id
        self.assertFalse(self.model.browse)                         # small fixture: no browse index is built
        body = self.expect_error(409, 'GET', f'/api/browse/{snapshot}/impact-overview/REQ-X?artifact=a&hash={"0" * 64}&state=all')
        self.assertTrue(body['retryable'])

    def test_source_overview_matches_its_schema_and_rejects_bad_requests(self):
        artifact, source = next(iter(self.model.sources.items()))
        status, body = self.call('GET', f'/api/v1/source-overview?artifact={artifact}&hash={source.hash}')
        self.assertEqual(status, 200, body)
        response_validator('/api/v1/source-overview', 'get', 200).validate(body)
        self.assertEqual(body['lines'], source.lines)
        self.expect_error(400, 'GET', '/api/v1/source-overview?artifact=' + artifact)
        self.assertTrue(self.expect_error(409, 'GET', f'/api/v1/source-overview?artifact={artifact}&hash={"0" * 64}')['retryable'])

    def test_requirement_source_check_matches_its_schema_and_rejects_bad_requests(self):
        snapshot, requirement = self.model.snapshot_id, self.requirement()
        status, body = self.call('GET', f'/api/v1/requirement-source-check?snapshot={snapshot}&requirement={requirement}')
        self.assertEqual(status, 200, body)
        response_validator('/api/v1/requirement-source-check', 'get', 200).validate(body)
        self.expect_error(400, 'GET', f'/api/v1/requirement-source-check?snapshot={snapshot}')
        self.expect_error(422, 'GET', f'/api/v1/requirement-source-check?snapshot={snapshot}&requirement=REQ-NO-SUCH')
        self.assertTrue(self.expect_error(409, 'GET', f'/api/v1/requirement-source-check?snapshot={"f" * 64}&requirement={requirement}')['retryable'])

    def test_decision_rule_review_and_trace_diff_reject_bad_requests(self):
        snapshot = self.model.snapshot_id
        self.expect_error(400, 'GET', f'/api/v1/decision-rule-review?snapshot={snapshot}&rule=bad%20rule')
        self.expect_error(400, 'GET', f'/api/v1/decision-rule-review?snapshot={snapshot}')
        self.assertTrue(self.expect_error(409, 'GET', f'/api/v1/decision-rule-review?snapshot={"f" * 64}&rule=R1')['retryable'])
        self.expect_error(400, 'GET', f'/api/v1/trace-diff?snapshot={snapshot}&trace=TR-X')
        self.assertTrue(self.expect_error(409, 'GET', f'/api/v1/trace-diff?snapshot={"f" * 64}&trace=TR-X&revision=HEAD')['retryable'])


if __name__ == '__main__':
    unittest.main()
