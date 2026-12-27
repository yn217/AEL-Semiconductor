import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import open_source


class SourceLazyLocksTest(unittest.TestCase):
    def test_unused_sources_allocate_no_search_locks_and_concurrent_access_shares_them(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.sv"
            path.write_text("wire signal;\n", encoding="utf8")
            source = open_source(path)
            self.assertNotIn("_cache_lock", source.__dict__)
            self.assertNotIn("_search_slots", source.__dict__)
            barrier = Barrier(8)

            def acquire(_):
                barrier.wait(timeout=5)
                return source._cache_lock, source._search_slots

            with ThreadPoolExecutor(max_workers=8) as pool:
                locks = list(pool.map(acquire, range(8)))
            self.assertTrue(all(lock is locks[0][0] and slots is locks[0][1] for lock, slots in locks))


if __name__ == "__main__":
    unittest.main()
