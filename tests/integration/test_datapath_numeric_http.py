"""#308: /api/datapath-numeric/<snapshot> over real HTTP, with numeric records attached to the published snapshot."""
import json
import shutil
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

UNKNOWN = 'unknown'
HASH = 'b' * 64
ANCHOR = {'id': 'ANC-1', 'artifact': 'ART-1', 'anchorKind': 'md_block',
          'locator': {'type': 'md_block', 'fingerprint': 'a' * 64},
          'snapshot': {'contentHash': HASH, 'span': {'startLine': 1, 'startColumn': 1, 'endLine': 2, 'endColumn': 1}}}


def numeric_records(snapshot, profile):
    common = {'snapshotId': snapshot, 'profileId': profile, 'reviewState': UNKNOWN, 'anchor': ANCHOR}
    fmt = {'id': 'FA', 'type': 'DataFormat', 'width': 8, 'signed': True, 'encoding': 'twos', 'fractionBits': 0,
           'scale': 1, 'zeroPoint': 0, 'laneCount': 1, 'laneOrder': UNKNOWN, 'packing': UNKNOWN,
           'floatFormat': UNKNOWN, 'specialValues': UNKNOWN, 'signedZero': UNKNOWN, 'ftz': UNKNOWN, **common}
    op = {'id': 'OP1', 'type': 'NumericOperation', 'operandRefs': ['FA'], 'resultRef': 'FA', 'mathDefinition': 'a*b',
          'intermediateFormats': ['FA'], 'rounding': UNKNOWN, 'overflowPolicy': UNKNOWN,
          'underflowPolicy': UNKNOWN, 'invalidValuePolicy': UNKNOWN, 'exceptionPolicy': UNKNOWN,
          'accumulatorWidth': UNKNOWN, 'referenceModelRef': UNKNOWN, **common}
    stage = {'id': 'ST1', 'type': 'PipelineStage', 'operation': 'mul', 'inputRefs': ['FA'], 'outputRefs': ['FA'],
             'acceptEvent': 'valid', 'produceEvent': 'done', 'outputAcceptEvent': UNKNOWN, 'stallRule': 'hold',
             'flushRule': UNKNOWN, 'resetRule': UNKNOWN, 'bubbleRule': UNKNOWN, 'transactionId': UNKNOWN,
             'latency': 3, 'latencyKind': UNKNOWN, 'ii': 1, 'reductionOrder': UNKNOWN, 'roundingPoint': UNKNOWN,
             'maskRule': UNKNOWN, 'tailRule': UNKNOWN, **common}
    return {'DataFormat': [fmt], 'NumericOperation': [op], 'PipelineStage': [stage]}


class DatapathNumericHttp(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'sync_fifo'
        shutil.copytree(ROOT / 'examples' / 'sync_fifo', self.project)
        self.state = serve.State(SimpleNamespace(project=self.project, profile=None, server_port=8765,
                                                 task_providers=(), task_adapters={}, external_send_enabled=False))
        self.state.publish(model_loader.load(self.project))
        self.model = self.state.versions[0]
        self.snapshot, self.profile = self.model.snapshot_id, self.model.profile
        self.model.by_kind.update(numeric_records(self.snapshot, self.profile))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.project, self.server.state = self.project, self.state
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def get(self, path):
        request = Request(self.base + path, headers={'X-SAEL-Session': self.state.token})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as exc:
            return exc.code, None

    def test_pinned_snapshot_returns_stage_timing_and_data_types(self):
        status, view = self.get('/api/datapath-numeric/' + self.snapshot)
        self.assertEqual(status, 200)
        self.assertEqual(view['status'], 'ok')
        self.assertEqual(view['profileId'], self.profile)
        stage = view['stages'][0]
        self.assertEqual(stage['timing']['latency'], 3)
        self.assertEqual(stage['timing']['ii'], 1)
        self.assertEqual(stage['timing']['stallRule'], 'hold')
        self.assertEqual(stage['timing']['flushRule'], UNKNOWN)
        self.assertEqual(stage['dataTypes']['FA']['signed'], True)
        self.assertEqual(stage['dataTypes']['FA']['encoding'], 'twos')
        self.assertEqual(stage['dataTypes']['FA']['scale'], 1)
        op = view['operations'][0]
        self.assertEqual(op['operandDataTypes']['FA']['width'], 8)
        self.assertEqual(op['resultDataType']['signed'], True)
        self.assertEqual(op['referenceModelRef'], UNKNOWN)

    def test_unknown_snapshot_is_409(self):
        status, _ = self.get('/api/datapath-numeric/' + 'c' * 64)
        self.assertEqual(status, 409)

    def test_query_is_rejected_with_400(self):
        status, _ = self.get('/api/datapath-numeric/' + self.snapshot + '?profile=other')
        self.assertEqual(status, 400)

    def test_other_profile_records_are_excluded_not_shown(self):
        self.model.by_kind.update(numeric_records(self.snapshot, 'other-profile'))
        status, view = self.get('/api/datapath-numeric/' + self.snapshot)
        self.assertEqual(status, 200)
        self.assertEqual(view['status'], 'unknown')
        self.assertEqual(view['excluded'], 3)
        self.assertEqual(view['stages'], [])

    def test_invalid_pinned_record_turns_view_unknown(self):
        broken = dict(numeric_records(self.snapshot, self.profile)['NumericOperation'][0], resultRef=5)
        self.model.by_kind['NumericOperation'] = [broken]
        status, view = self.get('/api/datapath-numeric/' + self.snapshot)
        self.assertEqual(status, 200)
        self.assertEqual(view['status'], 'unknown')
        self.assertEqual(view['stages'], [])
        self.assertEqual([r['id'] for r in view['rejected']], ['OP1'])

    def test_record_without_snapshot_is_not_treated_as_current(self):
        record = dict(numeric_records(self.snapshot, self.profile)['DataFormat'][0])
        del record['snapshotId']
        self.model.by_kind['DataFormat'] = [record]
        status, view = self.get('/api/datapath-numeric/' + self.snapshot)
        self.assertEqual(status, 200)
        self.assertEqual(view['status'], 'unknown')
        self.assertEqual(view['stages'], [])


if __name__ == '__main__':
    unittest.main()
