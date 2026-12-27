import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from types import SimpleNamespace
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from project_sessions import ProjectSessions
import serve


class ProjectSessionsTest(unittest.TestCase):
    def test_real_core_opens_separate_project_session(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / 'first', root / 'second'
            env = dict(os.environ, LOCALAPPDATA=str(root / 'local'), PYTHONUTF8='1')
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            cli = [sys.executable, str(Path(__file__).resolve().parents[2] / 'sael.py')]
            for project in (first, second):
                subprocess.run([*cli, 'init', '--root', str(project)], env=env,
                               check=True, capture_output=True, creationflags=flags, timeout=30)
            spec = second / 'specs' / 'sael_gate.md'
            with spec.open('a', encoding='utf8') as stream:
                stream.write('\nSecond project only.\n')
            config_path = second / 'sael.project.yaml'
            config = json.loads(config_path.read_text(encoding='utf8'))
            config['profiles'].append(dict(config['profiles'][0], id='alternate'))
            config_path.write_text(json.dumps(config), encoding='utf8')
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                port = listener.getsockname()[1]
            origin = f'http://127.0.0.1:{port}'
            with (root / 'core.log').open('wb') as log:
                process = subprocess.Popen([*cli, '--project', str(first), 'serve', '--no-open',
                    '--port', str(port), '--project-to-open', str(second)], env=env,
                    stdout=log, stderr=log, creationflags=flags)
                try:
                    def snapshot(base):
                        deadline = time.monotonic() + 40
                        while time.monotonic() < deadline:
                            if process.poll() is not None:
                                self.fail('Core exited before responding')
                            try:
                                with urlopen(base + '/api/snapshot', timeout=2) as response:
                                    data = json.load(response)
                                    if response.status == 200:
                                        return data
                            except OSError:
                                pass
                            time.sleep(.1)
                        self.fail('Core snapshot did not become available')
                    initial = snapshot(origin)
                    req = Request(origin + '/api/v1/projects',
                        json.dumps(dict(action='open', projectId='1')).encode(),
                        headers={'Content-Type': 'application/json', 'Origin': origin,
                                 'X-SAEL-Session': initial['session'], 'X-SAEL-Confirm': 'yes'})
                    with urlopen(req, timeout=15) as response:
                        target = json.load(response)['data']['url'].rstrip('/')
                    other = snapshot(target)
                    self.assertNotEqual(initial['session'], other['session'])
                    self.assertNotEqual(initial['instanceId'], other['instanceId'])
                    self.assertNotEqual(initial['snapshotId'], other['snapshotId'])
                    request = Request(origin + '/api/v1/projects',
                        json.dumps(dict(action='open', projectId='1', profileId='alternate')).encode(),
                        headers={'Content-Type': 'application/json', 'Origin': origin,
                                 'X-SAEL-Session': initial['session'], 'X-SAEL-Confirm': 'yes'})
                    with urlopen(request, timeout=15) as response:
                        alternate = json.load(response)['data']['url'].rstrip('/')
                    alternate_snapshot = snapshot(alternate)
                    self.assertEqual(alternate_snapshot['profileId'], 'alternate')
                    self.assertNotEqual(other['session'], alternate_snapshot['session'])
                    self.assertFalse(any(row['kind'] == 'Anchor' for row in alternate_snapshot['records']))
                    with self.assertRaises(HTTPError) as denied:
                        urlopen(Request(target + '/api/v1/projects', b'{"action":"list"}',
                            headers={'Content-Type': 'application/json', 'Origin': target,
                                     'X-SAEL-Session': initial['session'], 'X-SAEL-Confirm': 'yes'}), timeout=5)
                    self.assertEqual(denied.exception.code, 401)
                finally:
                    process.terminate()
                    process.wait(timeout=10)

    def test_registered_projects_open_in_isolated_servers(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / 'first', root / 'second'
            for path in (first, second):
                path.mkdir()
                (path / 'sael.project.yaml').write_text(json.dumps({
                    'defaultProfile': 'default', 'profiles': [{'id': 'default'}, {'id': 'fast'}]
                }), encoding='utf8')
            children = []
            def factory(path, sessions, profile):
                child = serve.WorkbenchHTTPServer(('127.0.0.1', 0), serve.Handler)
                child.state = SimpleNamespace(token='child')
                child.project_sessions = sessions
                child.profile = profile
                children.append(child)
                return child
            with serve.WorkbenchHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
                server.state = SimpleNamespace(token='test-token', project=first)
                recent = root / 'cache' / 'recent.json'
                sessions = ProjectSessions(first, [second], factory, recent)
                sessions.register_initial(server)
                server.project_sessions = sessions
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                origin = f'http://127.0.0.1:{server.server_port}'
                def post(body, token='test-token'):
                    req = Request(origin + '/api/v1/projects', json.dumps(body).encode(),
                        headers={'Content-Type': 'application/json', 'Origin': origin,
                                 'X-SAEL-Session': token, 'X-SAEL-Confirm': 'yes'})
                    with urlopen(req, timeout=5) as response:
                        return json.load(response)['data']
                try:
                    navigation = {'Sec-Fetch-Site': 'same-site', 'Sec-Fetch-Mode': 'navigate',
                                  'Sec-Fetch-Dest': 'document'}
                    with urlopen(Request(origin + '/', headers=navigation), timeout=5) as response:
                        self.assertEqual(response.status, 200)
                    with self.assertRaises(HTTPError) as denied_navigation:
                        urlopen(Request(origin + '/api/status', headers=navigation), timeout=5)
                    self.assertEqual(denied_navigation.exception.code, 403)
                    with self.assertRaises(HTTPError) as cross_site:
                        urlopen(Request(origin + '/', headers={**navigation, 'Sec-Fetch-Site': 'cross-site'}), timeout=5)
                    self.assertEqual(cross_site.exception.code, 403)
                    self.assertEqual(len(post({'action': 'list'})['projects']), 2)
                    with self.assertRaises(HTTPError) as denied:
                        post({'action': 'open', 'projectId': '1'}, token='wrong')
                    self.assertEqual(denied.exception.code, 401)
                    with self.assertRaises(HTTPError) as invalid:
                        post({'action': 'open', 'projectId': '../other'})
                    self.assertEqual(invalid.exception.code, 422)
                    url = post({'action': 'open', 'projectId': '1'})['url']
                    self.assertEqual(url, post({'action': 'open', 'projectId': '1'})['url'])
                    self.assertEqual(len(children), 1)
                    self.assertNotEqual(url, origin + '/')
                    alternate = post({'action': 'open', 'projectId': '1', 'profileId': 'fast'})['url']
                    self.assertNotEqual(alternate, url)
                    self.assertEqual(children[-1].profile, 'fast')
                    with self.assertRaises(HTTPError) as invalid_profile:
                        post({'action': 'open', 'projectId': '1', 'profileId': 'unknown'})
                    self.assertEqual(invalid_profile.exception.code, 422)
                    restored = ProjectSessions(first, [second], factory, recent)
                    self.assertEqual(restored.catalog()[0]['id'], '1')
                    restricted = ProjectSessions(first, [], factory, recent)
                    self.assertEqual([p['id'] for p in restricted.catalog()], ['0'])
                    (second / 'sael.project.yaml').unlink()
                    with self.assertRaises(HTTPError) as missing:
                        post({'action': 'open', 'projectId': '1'})
                    self.assertEqual(missing.exception.code, 422)
                finally:
                    sessions.close(server)
                    server.shutdown()
                    thread.join()


if __name__ == '__main__':
    unittest.main()
