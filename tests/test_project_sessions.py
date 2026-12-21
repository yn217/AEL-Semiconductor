import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from project_sessions import ProjectSessions
import serve


class ProjectSessionsTest(unittest.TestCase):
    def test_registered_projects_open_in_isolated_servers(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / 'first', root / 'second'
            for path in (first, second):
                path.mkdir()
                (path / 'sael.project.yaml').write_text('projectId: test\n', encoding='utf8')
            children = []
            def factory(path, sessions):
                child = serve.WorkbenchHTTPServer(('127.0.0.1', 0), serve.Handler)
                child.state = SimpleNamespace(token='child')
                child.project_sessions = sessions
                children.append(child)
                return child
            with serve.WorkbenchHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
                server.state = SimpleNamespace(token='test-token')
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
