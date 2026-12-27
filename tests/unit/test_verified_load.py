"""Write-gate verification must detect same-stamp edits and reuse validated records."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import source_index
import serve
from types import SimpleNamespace


class VerifiedLoadTest(unittest.TestCase):
    def test_verified_persistent_index_reuses_only_matching_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "source.sv"
            path.write_bytes(b"module a; endmodule\n")
            cache = root / "cache"
            cache.mkdir()
            original = source_index.index_files({"A": path}, root, cache=cache)["A"]
            with patch.object(source_index.Source, "__init__", side_effect=AssertionError("unexpected rebuild")):
                reused = source_index.index_files({"A": path}, root, cache=cache, verify=True)["A"]
            self.assertEqual(reused.hash, original.hash)
            stamp = path.stat()
            path.write_bytes(b"module b; endmodule\n")
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            changed = source_index.index_files({"A": path}, root, cache=cache, verify=True)["A"]
            self.assertNotEqual(changed.hash, original.hash)

    def test_poll_schedules_content_audit_without_stat_change(self):
        state = serve.State(SimpleNamespace(project=ROOT / "examples/sync_fifo"))
        model = object()
        state.versions = (model,)
        state.stamp = {"file": 1}
        state.checked = 0
        state.content_checked = time.monotonic() - 301
        with (patch.object(state, "signature", return_value=state.stamp),
              patch.object(state, "_start_index_job") as start):
            state.poll()
            state.probe_thread.join(timeout=5)
            self.assertFalse(state.probe_thread.is_alive())
            start.assert_called_once_with(verify=True)

    def test_state_verified_refresh_detects_same_stamp_edit(self):
        with tempfile.TemporaryDirectory() as folder:
            project = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder) / "fifo",
                                      ignore=shutil.ignore_patterns(".sael-cache"))
            state = serve.State(SimpleNamespace(project=project))
            before = state.refresh()
            path = project / "rtl/sync_fifo.sv"
            stat = path.stat()
            data = path.read_bytes()
            self.assertIn(b"!full", data)
            path.write_bytes(data.replace(b"!full", b" full", 1))
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            self.assertEqual(state.signature(before), state.stamp)
            after = state.refresh(verify=True)
            self.assertNotEqual(before.snapshot_id, after.snapshot_id)
            self.assertIs(state.versions[0], after)
            self.assertIs(state.refresh(verify=True), after)

    def test_same_stamp_record_and_source_are_verified(self):
        with tempfile.TemporaryDirectory() as folder:
            project = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder) / "fifo",
                                      ignore=shutil.ignore_patterns(".sael-cache"))
            before = model_loader.load(project)
            trace = project / ".sael/traces/TR-RTL-003-A.json"
            source = project / "rtl/sync_fifo.sv"

            def edit_preserving_stamp(path, old, new):
                stat = path.stat()
                data = path.read_bytes()
                self.assertIn(old, data)
                self.assertEqual(len(old), len(new))
                path.write_bytes(data.replace(old, new, 1))
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

            edit_preserving_stamp(trace, b'"revision": 1', b'"revision": 2')
            edit_preserving_stamp(source, b"!full", b" full")
            built = []
            initialize = source_index.Source.__init__

            def count_build(instance, path, stamp, cancel_event=None):
                built.append(path)
                initialize(instance, path, stamp, cancel_event)

            # The record schemas are read once per process (lru_cache). Load them here so that only
            # project files are counted, whether or not another test ran first.
            model_loader.validators()
            with (patch.object(model_loader, "read_object", wraps=model_loader.read_object) as read,
                  patch.object(source_index.Source, "__init__", count_build)):
                verified = model_loader.load(project, previous=before, verify=True)
            self.assertEqual([call.args[0] for call in read.call_args_list],
                             [project / "sael.project.yaml", trace])
            self.assertNotEqual(before.snapshot_id, verified.snapshot_id)
            self.assertNotEqual(before.sources["ART-RTL"].hash, verified.sources["ART-RTL"].hash)
            self.assertEqual(built, [source])
            for key in before.sources:
                if key != "ART-RTL":
                    self.assertIs(before.sources[key], verified.sources[key])
            fresh = model_loader.load(project, full=True)
            self.assertEqual(verified.snapshot_id, fresh.snapshot_id)
            self.assertEqual(verified.diagnostics, fresh.diagnostics)


if __name__ == "__main__":
    unittest.main()
