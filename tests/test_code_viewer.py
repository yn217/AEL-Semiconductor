"""docs/69 6.1 shared code viewer: snapshot-pinned read API (real HTTP) and Viewer wiring."""
import json
import subprocess
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import code_viewer_view as cvv  # noqa: E402
import model_loader  # noqa: E402
import serve  # noqa: E402


class ReadView(unittest.TestCase):
    rec = dict(artifactKind="rtl", path="rtl/a.sv")

    def test_kinds(self):
        self.assertEqual([cvv.viewer_kind(k) for k in ("rtl", "uvm", "test", "sva", "spec", "log")],
                         ["RTL", "UVM", "UVM", "SVA", None, None])

    def test_unregistered_values_stay_unknown(self):
        v = cvv.read_view("S", "P", "A", self.rec, "h", 3, 1, ["x", "y"])
        self.assertEqual((v["scope"], v["level"], v["anchors"], v["anchorsStatus"]), (None, None, None, "unknown"))
        self.assertEqual((v["window"], v["readOnly"], v["version"]), (dict(first=1, last=2), True, "h"))

    def test_empty_window(self):
        self.assertEqual(cvv.read_view("S", "P", "A", self.rec, "h", 0, 1, [])["window"], dict(first=1, last=0))

    def test_anchor_index_uses_only_resolved_current_source(self):
        source = SimpleNamespace(hash="h", lf_hash="h")
        def anchor(id, content_hash="h"):
            return dict(id=id, artifact="A", snapshot=dict(contentHash=content_hash))
        span = dict(startLine=2, startColumn=1, endLine=4, endColumn=1)
        model = SimpleNamespace(profile="p", by_kind={"Trace": [], "Anchor": [anchor("ok"), anchor("old", "old"), anchor("bad")]},
            resolved={"ok", "old"}, stale=set(), sources={"A": source}, valid_traces=set(),
            anchor_spans={"ok": span, "old": span, "bad": span})
        self.assertEqual([a["id"] for a in cvv.anchor_window(model, "A", "h", 3, 3)], ["ok"])
        self.assertEqual(cvv.anchor_window(model, "A", "h", 4, 4), [])
        self.assertEqual(cvv.anchor_window(model, "A", "other", 2, 3), [])


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = model_loader.load(ROOT / "examples/sync_fifo")
        server = SimpleNamespace(project=ROOT / "examples/sync_fifo", profile=None, server_port=8765,
                                 task_providers=(), task_adapters={})
        cls.state = serve.State(server)
        cls.model = cls.state.publish(base)
        cls.snap = cls.model.snapshot_id
        cls.by_kind = {}
        for key, rec in cls.model.records.items():
            if key in cls.model.sources and rec.get("artifactKind"):
                cls.by_kind.setdefault(rec["artifactKind"], key)

    def setUp(self):
        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.project = self.state.project
        self.server.state = self.state
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def get(self, path):
        with urlopen(self.base + path, timeout=5) as r:
            return json.loads(r.read())

    def code(self, status, path):
        with self.assertRaises(HTTPError) as e:
            self.get(path)
        self.assertEqual(e.exception.code, status, path)

    def test_rtl_window_is_pinned_and_read_only(self):
        art = self.by_kind["rtl"]
        d = self.get(f"/api/code-viewer/{self.snap}/{art}")
        self.assertEqual((d["state"], d["kind"], d["readOnly"], d["snapshotId"]), ("ready", "RTL", True, self.snap))
        self.assertEqual(d["version"], self.model.sources[art].hash)
        self.assertEqual(d["totalLines"], self.model.sources[art].lines)
        self.assertEqual((d["scope"], d["level"]), (None, None))
        self.assertEqual(d["anchorsStatus"], "resolved")
        self.assertTrue(d["anchors"])
        self.assertTrue(all(a["version"] == d["version"] for a in d["anchors"]))
        self.assertEqual(len(d["lines"]), d["window"]["last"] - d["window"]["first"] + 1)

    def test_focus_range_is_a_slice_of_the_original(self):
        art = self.by_kind["rtl"]
        full = self.get(f"/api/code-viewer/{self.snap}/{art}")
        part = self.get(f"/api/code-viewer/{self.snap}/{art}?first=3&size=2")
        self.assertEqual(part["lines"], full["lines"][2:4])
        self.assertEqual((part["window"], part["version"]), (dict(first=3, last=4), full["version"]))
        self.assertTrue(all(a["startLine"] <= 4 and a["endLine"] >= 3 for a in part["anchors"]))

    def test_fault_unknown_snapshot_kind_and_query(self):
        art = self.by_kind["rtl"]
        self.code(409, f"/api/code-viewer/{'0' * 64}/{art}")
        self.code(404, f"/api/code-viewer/{self.snap}/NO-SUCH")
        spec = self.by_kind.get("spec")
        if spec:
            self.code(404, f"/api/code-viewer/{self.snap}/{spec}")
        n = self.model.sources[art].lines
        for q in ("?first=0", f"?first={n + 1}", "?size=0", "?size=193", "?first=x", "?extra=1", "?first=1&first=2"):
            self.code(400, f"/api/code-viewer/{self.snap}/{art}{q}")


class Wiring(unittest.TestCase):
    def test_openapi_documents_route(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        op = spec["paths"]["/api/code-viewer/{snapshot}/{artifact}"]["get"]
        self.assertTrue({"200", "400", "404", "409"} <= set(op["responses"]))

    def test_app_wires_viewer_module_which_calls_the_api(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/spec-rtl/code-viewer.mjs", app)
        self.assertIn("setupCodeViewer", app)
        mod = (ROOT / "viewer/features/spec-rtl/code-viewer.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/code-viewer/", mod)
        self.assertIn("./rtl-viewer.mjs", mod)

    def test_node_dom_test(self):
        r = subprocess.run(["node", str(ROOT / "tests" / "code_viewer_dom.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
