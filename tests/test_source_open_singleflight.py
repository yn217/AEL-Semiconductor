import sys
import tempfile
import unittest
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event, Lock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index as index


class SourceOpenSingleFlightTest(unittest.TestCase):
    def test_sparse_index_cache_obeys_byte_budget_and_lru(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(index, '_indexed_sources', OrderedDict()), \
                patch.object(index, '_indexed_bytes', 0), \
                patch.object(index, 'INDEXED_CACHE_BYTES', 200), \
                patch.object(index, 'indexed_weight', return_value=100):
            paths = [Path(tmp) / f'{i}.sv' for i in range(3)]
            for path in paths:
                path.write_bytes(b'wire a;\n')
            first, second = map(index.open_source, paths[:2])
            self.assertIs(index.open_source(paths[0]), first)
            index.open_source(paths[2])
            self.assertIsNot(index.open_source(paths[1]), second)
            self.assertEqual(index._indexed_bytes, 200)
            with patch.object(index, 'indexed_weight', return_value=201):
                oversized = Path(tmp) / 'large.sv'
                oversized.write_bytes(b'wire b;\n')
                self.assertIsNot(index.open_source(oversized), index.open_source(oversized))
            self.assertEqual(index._indexed_bytes, 200)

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
