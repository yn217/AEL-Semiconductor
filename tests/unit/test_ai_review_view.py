"""AI review view API: AIR-12/13/14/15/16/17/20 exercised through the real HTTP route."""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

PATH = '/api/v1/ai-review-view'


class AiReviewViewHttp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(self.tmp.name) / 'fixture',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        self.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
                                                 task_providers=(), task_adapters={}))
        self.project = project
        self.model = self.state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.project, self.server.state = self.state.project, self.state
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close(), thread.join(timeout=2)))
        self.base = f'http://127.0.0.1:{self.server.server_port}'

        trace = self.model.records['TR-RTL-001']
        anchor = trace['anchors'][0]['anchorId']
        span = self.model.anchor_spans[anchor]
        source = self.model.sources[self.model.records[anchor]['artifact']]
        quote = source.range_text(span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
        self.anchor = anchor
        self.answer = dict(snapshotId=self.model.snapshot_id, profileId=self.model.profile,
                           requirementId=trace['from']['id'], targetRefs=[trace['id']], modelLabel='A',
                           verdict='supported', summary='ok', limitations=['No simulation'],
                           findings=[dict(anchorId=anchor, quote=quote, category='condition', severity='low',
                                          issue='i', impact='m')])

    def post(self, body, path=PATH):
        headers = {'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json',
                   'Origin': self.base, 'X-SAEL-Confirm': 'yes'}
        request = Request(self.base + path, data=json.dumps(body).encode(), headers=headers, method='POST')
        try:
            with urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def view(self, items, **extra):
        return self.post(dict(snapshotId=self.model.snapshot_id, items=items, **extra))

    def other(self, label, verdict):
        return dict(self.answer, modelLabel=label, verdict=verdict)

    def test_axes_citations_and_freshness_are_shown_separately(self):
        status, body = self.view([dict(answer=self.answer, dependencies={'spec': '1', 'rtl': '2'})],
                                 currentDigests={'spec': '1', 'rtl': '9'})
        self.assertEqual(status, 200, body)
        item = body['items'][0]
        self.assertEqual(item['freshness']['state'], 'stale')
        self.assertEqual(item['freshness']['changed'], ['rtl'])
        self.assertEqual(item['reask']['sent'], False)
        self.assertEqual(item['citations']['counts'], {'exact_match': 1})
        self.assertEqual(item['findings'][0]['span'], self.model.anchor_spans[self.anchor])
        self.assertEqual(item['axes']['aiJudgment'], dict(verdict='supported', status='candidate_review'))
        self.assertEqual(item['axes']['traceReview'][0]['traceId'], 'TR-RTL-001')

    def test_unrecorded_dependencies_are_unknown_not_fresh(self):
        _, body = self.view([dict(answer=self.answer)], currentDigests={'spec': '1'})
        self.assertEqual(body['items'][0]['freshness']['state'], 'unknown')

    def test_ai_supported_verdict_is_not_an_execution_pass(self):
        _, body = self.view([dict(answer=self.answer)])
        self.assertEqual((body['approval'], body['executionEvidence']), ('none', 'none'))
        self.assertEqual(body['items'][0]['axes']['executionEvidence'], 'none')
        self.assertEqual(body['items'][0]['axes']['approval'], 'none')
        self.assertEqual(body['modelIdentity'], 'self-declared')

    def test_misquoted_and_malformed_answers_are_rejected_not_fatal(self):
        bad_quote = copy.deepcopy(self.answer)
        bad_quote['findings'][0]['quote'] += 'x'
        status, body = self.view([dict(answer=bad_quote), dict(answer={'x': 1}), dict(answer=self.answer)])
        self.assertEqual(status, 200, body)
        self.assertEqual([i['state'] for i in body['items']], ['rejected', 'rejected', 'candidate'])
        self.assertIn('quote_mismatch', body['items'][0]['error'])
        self.assertIsNone(body['items'][0]['axes']['aiJudgment']['verdict'])

    def test_previous_version_answer_is_kept_and_marked_stale_after_real_rtl_change(self):
        artifact = self.model.records[self.anchor]['artifact']
        old_digest = self.model.sources[artifact].hash
        rtl = self.project / 'rtl' / 'sync_fifo.sv'
        rtl.write_text(rtl.read_text(encoding='utf8') + '\n// audit: input version changed\n', encoding='utf8')
        new_model = self.state.publish(model_loader.load(self.project))
        self.assertNotEqual(new_model.snapshot_id, self.model.snapshot_id)
        self.assertNotEqual(new_model.sources[artifact].hash, old_digest)
        status, body = self.post(dict(snapshotId=new_model.snapshot_id,
                                      items=[dict(answer=self.answer, dependencies={'rtl': old_digest})],
                                      currentDigests={'rtl': new_model.sources[artifact].hash}))
        self.assertEqual(status, 200, body)
        item = body['items'][0]
        self.assertEqual(item['state'], 'stale-version')
        self.assertEqual(item['summary'], 'ok')
        self.assertEqual(item['freshness']['state'], 'stale')
        self.assertEqual(item['freshness']['changed'], ['rtl'])
        self.assertEqual(item['reask']['originalSnapshot'], self.model.snapshot_id)
        self.assertEqual((item['reask']['sent'], item['reask']['approved']), (False, False))
        self.assertEqual(item['citations']['counts'], {'stale_version': 1})
        self.assertEqual(item['axes']['approval'], 'none')
        self.assertEqual(body['comparison'], dict(available=False, reason='blind lanes are not merged'))

    def test_each_real_input_version_change_marks_only_its_dependency_stale(self):
        kinds = {'spec': 'ART-SPEC', 'rtl': 'ART-RTL', 'pattern': 'ART-SVA'}
        old = {kind: self.model.sources[art].hash for kind, art in kinds.items()}
        for kind, art in kinds.items():
            path = self.project / self.model.records[art]['path']
            path.write_text(path.read_text(encoding='utf8') + '\n// audit: version of ' + kind + '\n', encoding='utf8')
        new_model = self.state.publish(model_loader.load(self.project))
        current = {kind: new_model.sources[art].hash for kind, art in kinds.items()}
        for kind in kinds:
            self.assertNotEqual(current[kind], old[kind])
            status, body = self.post(dict(snapshotId=new_model.snapshot_id,
                                          items=[dict(answer=self.answer, dependencies=old)],
                                          currentDigests=current))
            self.assertEqual(status, 200, body)
            self.assertEqual(body['items'][0]['freshness']['changed'], sorted(kinds))
            status, body = self.post(dict(snapshotId=new_model.snapshot_id,
                                          items=[dict(answer=self.answer, dependencies={kind: old[kind]})],
                                          currentDigests=dict(current, **{kind: old[kind]})))
            self.assertEqual(body['items'][0]['freshness']['state'], 'stale', kind)
            self.assertIsNotNone(body['items'][0]['reask'])

    def test_previous_version_cannot_become_fresh_with_matching_dependencies(self):
        artifact = self.model.records[self.anchor]['artifact']
        rtl = self.project / 'rtl' / 'sync_fifo.sv'
        rtl.write_text(rtl.read_text(encoding='utf8') + '\n// audit: input version changed\n', encoding='utf8')
        new_model = self.state.publish(model_loader.load(self.project))
        status, body = self.post(dict(snapshotId=new_model.snapshot_id, items=[
            dict(answer=self.answer, dependencies={'spec': 'same'}),
            dict(answer=self.answer)], currentDigests={'spec': 'same', 'rtl': new_model.sources[artifact].hash}))
        self.assertEqual(status, 200, body)
        self.assertEqual([i['freshness']['state'] for i in body['items']], ['stale', 'stale'])
        self.assertIsNotNone(body['items'][0]['reask'])
        self.assertIsNotNone(body['items'][1]['reask'])
        self.assertEqual([i['state'] for i in body['items']], ['stale-version', 'stale-version'])

    def test_disagreement_is_shown_after_merge_without_majority_approval(self):
        items = [dict(answer=self.other(l, v), lane=l) for l, v in (('A', 'supported'), ('B', 'supported'),
                                                                     ('C', 'contradicted'))]
        status, body = self.view(items, merged=True)
        self.assertEqual(status, 200, body)
        self.assertTrue(body['comparison']['available'])
        self.assertEqual(body['comparison']['agreement'], 'disagree')
        self.assertFalse(body['comparison']['approvalEligible'])
        self.assertEqual(body['approval'], 'none')

    def test_blind_lanes_are_isolated_until_merge(self):
        items = [dict(answer=self.other('A', 'supported'), lane='a'), dict(answer=self.other('B', 'contradicted'), lane='b')]
        status, body = self.view(items, viewLane='a')
        self.assertEqual(status, 200, body)
        self.assertEqual([i['lane'] for i in body['items']], ['a'])
        self.assertEqual(body['hiddenLaneCount'], 1)
        self.assertFalse(body['comparison']['available'])
        self.assertEqual([item['modelId'] for item in body['items']], ['A（自己申告）'])
        self.assertEqual(self.view(items)[0], 422)                       # lane must be chosen explicitly
        self.assertEqual(self.view(items, viewLane='zz')[0], 422)

    def test_merge_needs_two_valid_distinct_answers(self):
        _, body = self.view([dict(answer=self.answer), dict(answer={'x': 1})], merged=True)
        self.assertFalse(body['comparison']['available'])
        self.assertEqual(self.view([dict(answer=self.answer), dict(answer=self.answer)], merged=True)[0], 422)

    def test_cli_auth_failure_never_falls_back_to_a_paid_api(self):
        route = dict(routeId='cli-1', method='cli', authenticated=False, contractActive=True, usageAllowed=True,
                     capabilities=['local-bundle-export', 'answer-import'])
        _, body = self.view([dict(answer=self.answer)], route=route, requestSend=True)
        self.assertEqual(body['route']['status'], 'unconnected')
        self.assertEqual(body['route']['billing'], 'none')
        self.assertFalse(body['send']['paidApiFallback'])
        self.assertFalse(body['send']['performed'])
        _, forced = self.view([dict(answer=self.answer)], route=dict(route, paidApiFallback=True))
        self.assertEqual(forced['route']['status'], 'blocked')
        _, secret = self.view([dict(answer=self.answer)], route=dict(route, apiKey='x'))
        self.assertNotIn('"x"', json.dumps(secret))

    def test_external_send_is_refused_by_default_and_never_performed(self):
        route = dict(routeId='cli-1', method='cli', authenticated=True, contractActive=True, usageAllowed=True,
                     capabilities=['local-bundle-export', 'answer-import'])
        _, body = self.view([dict(answer=self.answer)], route=route, requestSend=True)
        self.assertEqual((body['send']['refused'], body['send']['reason']), (True, 'external-send-disabled'))
        self.state.external_send_enabled = True
        _, body = self.view([dict(answer=self.answer)], route=route, requestSend=True)
        self.assertFalse(body['send']['performed'])
        self.assertEqual(body['send']['reason'], 'send-not-implemented')
        _, body = self.view([dict(answer=self.answer)], requestSend=True)
        self.assertEqual(body['send']['reason'], 'route-not-available')
        _, body = self.view([dict(answer=self.answer)])
        self.assertFalse(body['send']['refused'])

    def test_bad_requests(self):
        sid = self.model.snapshot_id
        self.assertEqual(self.post(dict(snapshotId='SNAP-OLD', items=[dict(answer=self.answer)]))[0], 409)
        for body in (dict(snapshotId=sid), dict(snapshotId=sid, items=[]), dict(snapshotId=sid, items=[1]),
                     dict(snapshotId=sid, items=[dict(answer=self.answer, extra=1)]),
                     dict(snapshotId=sid, items=[dict(answer=self.answer)], bogus=1),
                     dict(snapshotId=sid, items=[dict(answer=self.answer)], currentDigests={'a': 1}),
                     dict(snapshotId=sid, items=[dict(answer=self.answer)], merged='yes'),
                     dict(snapshotId=sid, items=[dict(answer=self.answer)] * 11)):
            self.assertEqual(self.post(body)[0], 422, body)

    def test_write_confirmation_is_still_required(self):
        headers = {'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json', 'Origin': self.base}
        request = Request(self.base + PATH, data=b'{}', headers=headers, method='POST')
        with self.assertRaises(HTTPError) as ctx:
            urlopen(request, timeout=10)
        self.assertEqual(ctx.exception.code, 403)


if __name__ == '__main__':
    unittest.main()
