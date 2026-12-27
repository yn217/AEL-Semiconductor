import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "tests/evidence/plugin-host-fake-result.json"


class PluginHostFakeRecord(unittest.TestCase):
    def test_host_rejects_unlisted_roots_and_unbounded_limits(self):
        import plugin_host as host
        root = ROOT / 'tests/fixtures/fake_plugin'
        manifest = host.fixture_manifest(root / 'fake_plugin.py')
        self.assertEqual(host.run_plugin(manifest, ROOT, 'fake.echo')['status'], 'rejected')
        self.assertEqual(host.run_plugin(manifest, root, 'fake.echo', timeout_s=0)['status'], 'rejected')
        self.assertEqual(host.run_plugin(manifest, root, 'fake.echo', max_response_bytes=-1)['status'], 'rejected')

    def test_result_member_keeps_source_text(self):
        import plugin_host as host
        line = '{ "jsonrpc" : "2.0",\n "result": {"a" : [1, 2] , "b":"x"}, "id": "req-1" }'
        self.assertEqual(host._member_span(line, "result"), '{"a" : [1, 2] , "b":"x"}')
        self.assertEqual(host._member_span(line, "id"), '"req-1"')
        self.assertEqual(host._member_span('{"result":1,"result":2}', "result"), "2")

    def test_run_writes_record(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.json"
            p = subprocess.run([sys.executable, str(ROOT / "tests/plugin_host_fake.py"), "--out", str(out)],
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            rec = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(rec["outcome"], "PASS")
        self.assertEqual(rec["results"]["ok"], "ok")
        self.assertEqual(rec["results"]["hang"], "timeout")
        self.assertEqual(rec["results"]["crash"], "crashed")
        self.assertEqual(rec["results"]["partial_exit0"], "invalid_response")
        self.assertEqual(len(rec["fixture"]["sha256"]), 64)

    def test_failed_run_writes_no_record(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.json"
            p = subprocess.run([sys.executable, "-c",
                                "import sys;sys.path.insert(0,'tests');import plugin_host_fake as f;"
                                "f.h.run_plugin=lambda *a,**k:{'status':'ok','result':None};f.main()",
                                ], cwd=ROOT, capture_output=True, text=True, timeout=120)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse(out.exists())

    def test_committed_evidence_matches_fixture(self):
        rec = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        import hashlib
        data = (ROOT / rec["fixture"]["entry"]).read_bytes()
        self.assertEqual(rec["fixture"]["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(rec["outcome"], "PASS")


if __name__ == "__main__":
    unittest.main()
