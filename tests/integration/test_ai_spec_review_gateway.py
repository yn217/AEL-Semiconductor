import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import serve


class ReviewGateway(unittest.TestCase):
    def test_session_snapshot_and_empty_store(self):
        with tempfile.TemporaryDirectory() as root, serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            server.state = SimpleNamespace(token="test-token", project=Path(root),
                versions=[SimpleNamespace(snapshot_id="snap", profile="p")])
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}/api/v1/ai-spec-review"
            def get(query, authorized=True):
                return urlopen(Request(base + "?" + query,
                    headers={"X-SAEL-Session": "test-token"} if authorized else {}))
            try:
                for query, authorized, code in [("snapshot=snap&profile=p", False, 401),
                        ("snapshot=old&profile=p", True, 409), ("snapshot=snap&profile=p&target=T", True, 400)]:
                    with self.assertRaises(HTTPError) as error:
                        get(query, authorized)
                    self.assertEqual(error.exception.code, code)
                with get("snapshot=snap&profile=p") as response:
                    self.assertEqual(json.load(response)["state"], "empty")
                self.assertFalse((Path(root) / ".sael-workbench").exists())
            finally:
                server.shutdown()
                thread.join(timeout=3)
