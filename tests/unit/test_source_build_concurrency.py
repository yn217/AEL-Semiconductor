import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from sael.source import source_index as index


class SourceBuildConcurrencyTest(unittest.TestCase):
    def test_distinct_large_scans_are_bounded_and_duplicate_builds_shared(self):
        lock = threading.Lock()
        active = peak = 0
        calls = []

        def build(path, stamp):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                calls.append(path)
            time.sleep(.025)
            with lock:
                active -= 1
            return object()

        with patch.object(index, 'Source', side_effect=build), patch.object(index, 'indexed_weight', return_value=0):
            with ThreadPoolExecutor(max_workers=12) as pool:
                results = list(pool.map(lambda p: index.indexed(p, 'test-stamp'), ['bounded-' + str(i) for i in range(8)] * 2))
        self.assertLessEqual(peak, 4)
        self.assertEqual(len(calls), 8)
        self.assertIs(results[0], results[8])
        with index._indexed_lock:
            for key in list(index._indexed_sources):
                if key[1] == 'test-stamp':
                    _, weight = index._indexed_sources.pop(key)
                    index._indexed_bytes -= weight
