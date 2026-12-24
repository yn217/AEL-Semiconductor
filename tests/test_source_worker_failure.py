import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index


class SourceWorkerFailureTest(unittest.TestCase):
    def test_failure_stops_other_workers_without_canceling_caller(self):
        started, stopped, caller = threading.Event(), threading.Event(), threading.Event()

        def scan(path, stamp, cancel):
            if path.name == "fail.sv":
                self.assertTrue(started.wait(3))
                raise ValueError("invalid source")
            started.set()
            # A real source checks this signal between read chunks.
            for _ in range(300):
                if cancel.is_set():
                    stopped.set()
                    raise source_index.IndexCancelled()
                stopped.wait(.01)
            raise AssertionError("worker was not canceled")

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            paths = {name: root / (name + ".sv") for name in ("slow", "fail")}
            for path in paths.values():
                path.write_text("module m; endmodule", encoding="utf8")
            with patch.object(source_index, "Source", side_effect=scan):
                with self.assertRaisesRegex(ValueError, "invalid source"):
                    source_index.index_files(paths, root, full=True, cache=root,
                                             workers=2, cancel_event=caller)
        self.assertTrue(stopped.is_set())
        self.assertFalse(caller.is_set())
