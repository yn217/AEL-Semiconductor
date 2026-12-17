import sys
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


class CountedIds(list):
    scans = 0

    def __iter__(self):
        self.scans += 1
        return super().__iter__()


class WatchedFuture(Future):
    def __init__(self, waiting):
        super().__init__()
        self.waiting = waiting

    def result(self, timeout=None):
        self.waiting.set()
        return super().result(timeout)


class ReversePageTests(unittest.TestCase):
    def test_dense_sequential_pages_resume_catalog_position(self):
        rows = [dict(id=f"REQ-{i:05}", kind="Requirement",
                     sourceAnchors=["A"] if i % 2 == 0 else []) for i in range(2000)]
        index = BrowseIndex(rows)
        class IndexedIds(CountedIds):
            reads = 0
            def __getitem__(self, key):
                self.reads += 1
                return super().__getitem__(key)
        index.ids = IndexedIds(index.ids)
        for start in (0, 50, 100):
            page = index.reverse_many(["A"], start=start, size=50)
            self.assertEqual(page["items"], [f"REQ-{i:05}" for i in range(start * 2, (start + 50) * 2, 2)])
        self.assertEqual(index.ids.scans, 1)
        self.assertLessEqual(index.ids.reads, 200)

    def test_concurrent_pages_share_canonical_owner_union(self):
        rows = [dict(id=f"REQ-{i:02}", kind="Requirement", sourceAnchors=["A", "B"])
                for i in range(10)]
        index = BrowseIndex(rows)
        started, waiting, release = Event(), Event(), Event()
        get_owners = index.by_anchor.get

        def blocked_get(anchor, default):
            if anchor == "A":
                started.set()
                if not release.wait(5):
                    raise TimeoutError("Timed out waiting to release the owner build")
            return get_owners(anchor, default)

        with patch("browse.Future", side_effect=lambda: WatchedFuture(waiting)):
            with patch.object(index, "by_anchor", wraps=index.by_anchor) as anchors:
                anchors.get.side_effect = blocked_get
                with ThreadPoolExecutor(max_workers=2) as pool:
                    first = pool.submit(index.reverse_many, ["A", "B"], start=0, size=2)
                    try:
                        self.assertTrue(started.wait(5))
                        second = pool.submit(index.reverse_many, ["B", "A"], start=2, size=2)
                        self.assertTrue(waiting.wait(5))
                    finally:
                        release.set()
                    self.assertEqual(first.result(timeout=5),
                                     {"items": ["REQ-00", "REQ-01"], "total": 10, "start": 0})
                    self.assertEqual(second.result(timeout=5),
                                     {"items": ["REQ-02", "REQ-03"], "total": 10, "start": 2})
                self.assertEqual(anchors.get.call_count, 2)

    def test_concurrent_dense_pages_share_catalog_scan(self):
        rows = [dict(id=f"REQ-{i:05}", kind="Requirement", sourceAnchors=["A", "B"])
                for i in range(10_010)]
        for starts in ((100, 100), (10_001, 10_002)):
            with self.subTest(starts=starts):
                index = BrowseIndex(rows)
                index.reverse_many(["A", "B"], size=1)
                started, waiting, release = Event(), Event(), Event()

                class BlockedIds(CountedIds):
                    indexed = False
                    def __iter__(self):
                        started.set()
                        if not release.wait(5):
                            raise TimeoutError("Timed out waiting to release the catalog scan")
                        return super().__iter__()

                    def __getitem__(self, index):
                        if not self.indexed:
                            self.indexed = True
                            self.scans += 1
                            started.set()
                            if not release.wait(5):
                                raise TimeoutError("Timed out waiting to release the catalog scan")
                        return super().__getitem__(index)

                index.ids = BlockedIds(index.ids)
                with patch("browse.Future", side_effect=lambda: WatchedFuture(waiting)):
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        first = pool.submit(index.reverse_many, ["A", "B"], start=starts[0], size=2)
                        try:
                            self.assertTrue(started.wait(5))
                            second = pool.submit(index.reverse_many, ["B", "A"], start=starts[1], size=2)
                            self.assertTrue(waiting.wait(5))
                        finally:
                            release.set()
                        for job, start in zip((first, second), starts):
                            self.assertEqual(job.result(timeout=5), {
                                "items": [row["id"] for row in rows[start:start + 2]],
                                "total": len(rows), "start": start,
                            })
                self.assertEqual(index.ids.scans, 1)

    def test_out_of_range_dense_page_skips_catalog_scan(self):
        rows = [dict(id=f"REQ-{i:05}", kind="Requirement", sourceAnchors=["A"])
                for i in range(2_000)]
        index = BrowseIndex(rows)
        index.ids = CountedIds(index.ids)
        for start in (2_000, 10_001):
            with self.subTest(start=start):
                self.assertEqual(index.reverse_many(["A"], start=start),
                                 {"items": [], "total": 2_000, "start": start})
        self.assertEqual(index.ids.scans, 0)

    def test_failed_union_can_retry(self):
        index = BrowseIndex([dict(id="REQ-A", kind="Requirement", sourceAnchors=["A"])])
        class FailingOnce(dict):
            failed = False
            def get(self, key, default=None):
                if not self.failed:
                    self.failed = True
                    raise ValueError("interrupted")
                return super().get(key, default)
        index.by_anchor = FailingOnce(index.by_anchor)
        with self.assertRaises(ValueError):
            index.reverse_many(["A", "B"])
        self.assertEqual(index.reverse_many(["B", "A"])["items"], ["REQ-A"])

    def test_dense_pages_reuse_order_independent_results(self):
        rows = [dict(id=f"REQ-{i:05}", kind="Requirement", sourceAnchors=["A", "B"])
                for i in range(2000)]
        index = BrowseIndex(rows)
        index.ids = CountedIds(index.ids)
        first = index.reverse_many(["A", "B"], start=100, size=50)
        self.assertEqual(index.ids.scans, 1)
        second = index.reverse_many(["B", "A"], start=100, size=50)
        self.assertEqual(first, second)
        self.assertEqual(index.ids.scans, 1)
        self.assertEqual(len(index.reverse_cache), 1)
        second["items"].clear()
        self.assertEqual(len(index.reverse_many(["A", "B"], start=100, size=50)["items"]), 50)
        self.assertEqual(index.reverse_many(["A"], start=100, size=50)["total"], 2000)


if __name__ == "__main__":
    unittest.main()
