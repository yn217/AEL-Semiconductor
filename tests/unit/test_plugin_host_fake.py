import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "tests/evidence/plugin-host-fake-result.json"


def _exited(pid):
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return True
    try:
        return k32.WaitForSingleObject(handle, 5000) == 0
    finally:
        k32.CloseHandle(handle)


class PluginHostFakeRecord(unittest.TestCase):
    def test_strict_response_rejects_ambiguous_json(self):
        import plugin_host as host
        self.assertEqual(host._strict_response('{"result":{"a":1}}')['result'], {'a': 1})
        for text in ('{"result":1,"result":2}', '{"result":{"a":1,"a":2}}', '{"result":NaN}'):
            with self.assertRaises(ValueError):
                host._strict_response(text)

    def test_invalid_request_fields_do_not_start_fixture(self):
        import plugin_host as host
        root = ROOT / 'tests/fixtures/fake_plugin'
        manifest = host.fixture_manifest(root / 'fake_plugin.py')
        self.assertEqual(host.run_plugin(dict(manifest, capabilities=None), root, 'fake.echo')['status'], 'rejected')
        self.assertEqual(host.run_plugin(manifest, root, 'fake.echo', params=[])['status'], 'rejected')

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

    def test_untrusted_file_outside_fixture_root_is_not_run(self):
        import plugin_host as host
        root = ROOT / 'tests/fixtures/fake_plugin'
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "ran.txt"
            entry = Path(d) / "untrusted.py"
            entry.write_text("open(%r, 'w').close()\n" % str(marker), encoding="utf-8")
            r = host.run_plugin(host.fixture_manifest(entry), root, 'fake.echo')
            self.assertEqual(r['status'], 'rejected')
            self.assertFalse(marker.exists())

    def test_request_write_counts_against_timeout(self):
        import plugin_host as host
        root = ROOT / 'tests/fixtures/fake_plugin'
        manifest = host.fixture_manifest(root / 'fake_silent_plugin.py')
        start = time.monotonic()
        r = host.run_plugin(manifest, root, 'fake.echo', {"blob": "x" * (2 * 1024 * 1024)}, timeout_s=0.5)
        self.assertEqual(r['status'], 'timeout')
        self.assertLess(time.monotonic() - start, 4)

    def test_stderr_beyond_cap_is_drained_and_response_is_ok(self):
        import plugin_host as host
        root = ROOT / 'tests/fixtures/fake_plugin'
        manifest = host.fixture_manifest(root / 'fake_stderr_plugin.py')
        r = host.run_plugin(manifest, root, 'fake.echo')
        self.assertEqual(r['status'], 'ok')
        self.assertLessEqual(len(r['stderr']), host.STDERR_CAP)

    @unittest.skipUnless(os.name == "nt", "Job Object tree stop is Windows-only")
    def test_timeout_stops_grandchild(self):
        import plugin_host as host
        root = ROOT / 'tests/fixtures/fake_plugin'
        manifest = host.fixture_manifest(root / 'fake_silent_plugin.py')
        r = host.run_plugin(manifest, root, 'fake.echo', timeout_s=2)
        self.assertEqual(r['status'], 'timeout')
        pid = int(re.search(r"grandchild pid=(\d+)", r['stderr']).group(1))
        self.assertTrue(_exited(pid))

    def test_child_that_survives_stop_is_reported_unstopped(self):
        import plugin_host as host
        root = ROOT / 'tests/fixtures/fake_plugin'
        manifest = host.fixture_manifest(root / 'fake_plugin.py')
        launched, workdirs = [], []
        real_stop, real_mkdtemp = host._stop, tempfile.mkdtemp

        def stop_without_effect(proc, job):
            launched.append(proc)

        def record_mkdtemp(**kw):
            path = real_mkdtemp(**kw)
            workdirs.append(path)
            return path

        host._stop = stop_without_effect
        try:
            with unittest.mock.patch.object(tempfile, "mkdtemp", record_mkdtemp):
                r = host.run_plugin(manifest, root, 'fake.echo', {"mode": "hang"}, timeout_s=0.5)
        finally:
            host._stop = real_stop
            for proc in launched:
                proc.kill()
                proc.wait()
            for path in workdirs:
                shutil.rmtree(path, ignore_errors=True)
        self.assertEqual(r['status'], 'unstopped')
        self.assertIsNone(r['result'])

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
