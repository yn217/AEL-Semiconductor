from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Event, Lock
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


class NavigationIndexTest(unittest.TestCase):
    def test_build_is_shared_without_holding_range_lock(self):
        impact = {"_rangeLock": Lock()}
        started, release = Event(), Event()
        calls = []

        def build():
            calls.append(1)
            started.set()
            if not release.wait(5):
                raise TimeoutError("test build timed out")
            return (1, 2)

        with ThreadPoolExecutor(max_workers=3) as pool:
            first = pool.submit(BrowseIndex._navigation_index, impact, "rtl", build)
            self.assertTrue(started.wait(5))
            second = pool.submit(BrowseIndex._navigation_index, impact, "rtl", build)
            try:
                other = pool.submit(BrowseIndex._navigation_index, impact, "verification", lambda: (3,))
                self.assertEqual(other.result(timeout=2), (3,))
            finally:
                release.set()
            self.assertIs(first.result(timeout=5), second.result(timeout=5))
        self.assertEqual(len(calls), 1)

    def test_failed_build_can_be_retried(self):
        impact = {"_rangeLock": Lock()}
        def fail():
            raise ValueError("invalid index")
        with self.assertRaises(ValueError):
            BrowseIndex._navigation_index(impact, "rtl", fail)
        self.assertEqual(BrowseIndex._navigation_index(impact, "rtl", lambda: 42), 42)


if __name__ == "__main__":
    unittest.main()
