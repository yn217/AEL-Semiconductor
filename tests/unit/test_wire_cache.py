from concurrent.futures import ThreadPoolExecutor
import gzip
from pathlib import Path
import sys
from threading import Event
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from wire_cache import WireCache


class WireCacheTest(unittest.TestCase):
    def test_single_flight_and_compression(self):
        cache = WireCache()
        entered, release = Event(), Event()
        calls = []
        def build():
            calls.append(1)
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            return b"private source " * 2000
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(cache.get, "page", build) for _ in range(4)]
            self.assertTrue(entered.wait(5))
            release.set()
            results = [job.result() for job in jobs]
        self.assertEqual(len(calls), 1)
        self.assertTrue(all(value is results[0] for value in results))
        raw, zipped = results[0]
        self.assertEqual(gzip.decompress(zipped), raw)

    def test_eviction_oversize_and_failure(self):
        cache = WireCache(max_bytes=6, max_entries=2)
        cache.get("a", lambda: b"aaa")
        cache.get("b", lambda: b"bbb")
        cache.get("a", lambda: self.fail("cache miss"))
        cache.get("c", lambda: b"ccc")
        self.assertEqual(list(cache.entries), ["a", "c"])
        cache.get("large", lambda: b"1234567")
        self.assertNotIn("large", cache.entries)
        def fail():
            raise ValueError("broken")
        with self.assertRaises(ValueError):
            cache.get("broken", fail)
        self.assertEqual(cache.get("broken", lambda: b"ok")[0], b"ok")
