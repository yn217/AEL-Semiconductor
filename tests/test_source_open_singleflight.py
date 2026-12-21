import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event, Lock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index as index


class SourceOpenSingleFlightTest(unittest.TestCase):
    def test_concurrent_open_shares_scan_and_unrelated_files_can_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / name for name in ('a.sv', 'b.sv')]
            for path in paths:
                path.write_text('module m; endmodule\n', encoding='utf8')
            original = index.Source
            started = {path: Event() for path in paths}
            release, barrier, lock = Event(), Barrier(9), Lock()
            calls = []

            def build(path, stamp):
                with lock:
                    calls.append(path)
                started[path].set()
                if not release.wait(5):
                    raise TimeoutError('test release timed out')
                return original(path, stamp)

            def open_together(path):
                barrier.wait(timeout=5)
                return index.open_source(path)

            with patch.object(index, 'Source', side_effect=build), ThreadPoolExecutor(8) as pool:
                futures = [pool.submit(open_together, paths[i % 2]) for i in range(8)]
                try:
                    barrier.wait(timeout=5)
                    self.assertTrue(all(event.wait(5) for event in started.values()))
                finally:
                    release.set()
                results = [future.result(timeout=5) for future in futures]
            self.assertCountEqual(calls, paths)
            self.assertTrue(all(value is results[i % 2] for i, value in enumerate(results)))

    def test_failed_scan_can_be_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'retry.sv'
            path.write_bytes(b'module m; endmodule\n')
            with patch.object(index, 'Source', side_effect=OSError('unavailable')):
                with self.assertRaises(OSError):
                    index.open_source(path)
            self.assertEqual(index.open_source(path).lines, 2)


if __name__ == '__main__':
    unittest.main()
