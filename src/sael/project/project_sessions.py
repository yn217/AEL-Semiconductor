"""Explicitly registered, isolated loopback workbenches for project selection."""
from pathlib import Path
from threading import Lock, Thread
import json
import os
import tempfile


class ProjectSessions:
    def __init__(self, initial, projects, factory, recent_path=None):
        self._roots = tuple(dict.fromkeys(Path(p).resolve() for p in (initial, *projects)))
        self._factory = factory
        self._servers = {}
        self._lock = Lock()
        self._closed = False
        self._recent_path = Path(recent_path) if recent_path else None
        self._recent = []
        if self._recent_path:
            try:
                with self._recent_path.open(encoding='utf8') as stream:
                    entries = json.loads(stream.read(65536))
                allowed = {str(p) for p in self._roots}
                self._recent = list(dict.fromkeys(p for p in entries if isinstance(p, str) and p in allowed))
            except (OSError, ValueError, TypeError):
                pass

    def catalog(self):
        with self._lock:
            order = {path: i for i, path in enumerate(self._recent)}
            roots = sorted(enumerate(self._roots), key=lambda item: order.get(str(item[1]), len(order) + item[0]))
        result = []
        for i, root in roots:
            profiles, default = self._profiles(root)
            result.append(dict(id=str(i), path=str(root), available=bool(profiles),
                               profiles=profiles, defaultProfile=default))
        return result

    def project_id(self, root):
        return str(self._roots.index(Path(root).resolve()))

    @staticmethod
    def _profiles(root):
        if not ProjectSessions._valid(root):
            return [], None
        try:
            from model_loader import read_object, safe_path
            config = read_object(safe_path(root, 'sael.project.yaml'))
            profiles = [p['id'] for p in config['profiles'] if isinstance(p.get('id'), str)]
            default = config['defaultProfile']
            if not profiles or len(set(profiles)) != len(profiles) or default not in profiles:
                return [], None
            return profiles, default
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return [], None

    def _remember(self, root):
        self._recent = [str(root)] + [p for p in self._recent if p != str(root)]
        if not self._recent_path:
            return
        temporary = None
        try:
            self._recent_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf8', dir=self._recent_path.parent,
                                             delete=False) as stream:
                temporary = stream.name
                json.dump(self._recent, stream, ensure_ascii=False)
            os.replace(temporary, self._recent_path)
        except OSError:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    @staticmethod
    def _valid(root):
        try:
            return root.resolve(strict=True) == root and (root / 'sael.project.yaml').is_file()
        except OSError:
            return False

    def register_initial(self, server):
        _, default = self._profiles(self._roots[0])
        self._servers[(self._roots[0], getattr(server, 'profile', None) or default)] = server
        self._remember(self._roots[0])

    def open(self, project_id, profile_id=None):
        if (not isinstance(project_id, str) or len(project_id) > 8
                or not project_id.isascii() or not project_id.isdecimal()):
            raise ValueError('登録済みプロジェクトを選択してください。')
        index = int(project_id)
        if str(index) != project_id or index >= len(self._roots):
            raise ValueError('登録済みプロジェクトを選択してください。')
        root = self._roots[index]
        with self._lock:
            profiles, default = self._profiles(root)
            profile = default if profile_id is None else profile_id
            if self._closed or not profiles or profile not in profiles:
                raise ValueError('プロジェクトを開けません。')
            key = root, profile
            server = self._servers.get(key)
            if server is None:
                server = self._factory(root, self, profile)
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                self._servers[key] = server
            self._remember(root)
            return f'http://127.0.0.1:{server.server_port}/'

    def close(self, initial):
        with self._lock:
            self._closed = True
            children = [server for server in self._servers.values() if server is not initial]
            self._servers.clear()
        for server in children:
            server.shutdown()
            server.server_close()
