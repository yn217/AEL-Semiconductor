"""#323: /api/fsm/<snapshot> over real HTTP. Unstated priorities stay unknown; other versions are excluded."""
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

ANCHOR = ['ANC-1']


def rec(snapshot, profile, rid, kind, **extra):
    return dict(id=rid, kind=kind, snapshotId=snapshot, profileId=profile, sourceAnchors=ANCHOR, **extra)


def fsm_records(snapshot, profile):
    fsm = rec(snapshot, profile, 'FSM-A', 'Fsm', stateRefs=['S-IDLE', 'S-RUN'], transitionRefs=['T-A', 'T-B'],
              resetRule={'status': 'defined', 'stateRef': 'S-IDLE'})
    states = [rec(snapshot, profile, 'S-IDLE', 'State', label='idle', encoding={'status': 'defined', 'width': 2, 'value': '0'}),
              rec(snapshot, profile, 'S-RUN', 'State', label='run', encoding={'status': 'unknown'})]
    moves = [rec(snapshot, profile, tid, 'Transition', fromRef='S-IDLE', toRef='S-RUN',
                 guardRef={'status': 'unknown'}, priority={'status': 'unknown'}, priorityAnchors=[])
             for tid in ('T-A', 'T-B')]
    return {'Fsm': [fsm], 'State': states, 'Transition': moves}


class FsmReadHttp(unittest.TestCase):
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
        self.model.by_kind.update(fsm_records(self.snapshot, self.profile))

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

    def test_pinned_snapshot_returns_fsm_with_unstated_priority_unknown(self):
        status, view = self.get('/api/fsm/' + self.snapshot)
        self.assertEqual(status, 200)
        self.assertEqual((view['status'], view['snapshotId'], view['profileId'], view['excluded']),
                         ('ok', self.snapshot, self.profile, 0))
        entry = view['fsms'][0]
        self.assertEqual((entry['id'], entry['status']), ('FSM-A', 'ok'))
        self.assertEqual([t['id'] for t in entry['fsm']['transitions']], ['T-A', 'T-B'])
        self.assertTrue(all(t['priority'] is None for t in entry['fsm']['transitions']))
        self.assertEqual(entry['coreDiagnostics']['priority-missing'], dict(state='issue', refs=['T-A', 'T-B']))

    def test_unknown_snapshot_is_409(self):
        status, _ = self.get('/api/fsm/' + 'c' * 64)
        self.assertEqual(status, 409)

    def test_query_is_rejected_with_400(self):
        status, _ = self.get('/api/fsm/' + self.snapshot + '?profile=other')
        self.assertEqual(status, 400)

    def test_other_profile_fsm_is_excluded_and_counted(self):
        other = fsm_records(self.snapshot, 'other-profile')['Fsm'][0]
        self.model.by_kind['Fsm'] = self.model.by_kind['Fsm'] + [other]
        status, view = self.get('/api/fsm/' + self.snapshot)
        self.assertEqual(status, 200)
        self.assertEqual((view['excluded'], [f['id'] for f in view['fsms']]), (1, ['FSM-A']))

    def test_only_other_profile_records_is_unknown_not_ok(self):
        self.model.by_kind.update(fsm_records(self.snapshot, 'other-profile'))
        status, view = self.get('/api/fsm/' + self.snapshot)
        self.assertEqual(status, 200)
        self.assertEqual((view['status'], view['fsms']), ('unknown', []))

    def test_malformed_pinned_fsm_is_reported_invalid(self):
        self.model.by_kind['Fsm'] = [dict(self.model.by_kind['Fsm'][0], stateRefs='S-IDLE')]
        status, view = self.get('/api/fsm/' + self.snapshot)
        self.assertEqual(status, 200)
        self.assertEqual(view['fsms'][0]['status'], 'invalid')
        self.assertIsNone(view['fsms'][0]['fsm'])


if __name__ == '__main__':
    unittest.main()
