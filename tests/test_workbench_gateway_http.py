import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


class GatewayHttpTest(unittest.TestCase):
    def test_scoped_read_routes_and_csv_stream(self):
        with tempfile.TemporaryDirectory() as root, serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            model = SimpleNamespace(snapshot_id="snap", profile="p")
            server.state = SimpleNamespace(token="test-token", versions=[model], project=Path(root), profile="p")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            def post(path, body):
                req = Request(base + path, json.dumps(body).encode(), headers={"Content-Type": "application/json",
                    "X-SAEL-Session": "test-token", "X-SAEL-Confirm": "yes", "Origin": base})
                with urlopen(req) as response:
                    return json.load(response)
            try:
                scope = dict(coverageScopeId="S")
                with patch("readonly_scope_cache.current_scope", return_value=([], scope)), \
                     patch("coverage_resolution.residual_page", return_value={"items": []}), \
                     patch("formal_workbench_gateway.dispatch", return_value={"scopes": []}), \
                     patch("coverage_resolution.csv_export", return_value=(x for x in ["scope,member\n", "S,A\n"])):
                    result = post("/api/v1/coverage-resolution", dict(snapshot="snap", scope="S", operation="residual",
                        payload=dict(snapshotId="metric")))
                    self.assertEqual(result["data"]["items"], [])
                    result = post("/api/v1/formal-workbench", dict(snapshot="snap", operation="scopes", payload={}, actor="", reason=""))
                    self.assertEqual(result["data"]["scopes"], [])
                    req = Request(base + "/api/v1/coverage-resolution-export?snapshot=snap&scope=S&metric=metric",
                                  headers={"X-SAEL-Session": "test-token"})
                    with urlopen(req) as response:
                        self.assertEqual(response.read(), b"scope,member\nS,A\n")
            finally:
                server.shutdown()
                thread.join(timeout=3)
