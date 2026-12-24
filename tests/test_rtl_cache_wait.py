import sys
import tempfile
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import task_router
from source_index import IndexCancelled, open_source


class RtlCacheWaitTest(unittest.TestCase):
    def test_partial_partition_does_not_poison_later_full_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(b'module m; endmodule\n')
            source = open_source(path)
            partial = task_router.ContextSliceSet((object(),), 20, 5, False, 'partial')
            full = task_router.ContextSliceSet((object(), object()), 20, 20, True, 'full')
            self.assertIs(task_router._cached_rtl_context(
                source, 'ART', 10, 'RTL', lambda: partial, max_ranges=1), partial)
            self.assertIs(task_router._cached_rtl_context(
                source, 'ART', 10, 'RTL', lambda: full, max_ranges=10), full)
            with self.assertRaisesRegex(ValueError, 'range limit'):
                task_router._cached_rtl_context(source, 'ART', 10, 'RTL',
                    lambda: self.fail('complete partition should be cached'), max_ranges=1)

    def test_semantic_boundary_cannot_split_utf8(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes('a😀b'.encode())
            source = open_source(path)
            with self.assertRaisesRegex(ValueError, 'UTF-8'):
                task_router.source_context_slices('ART', source, semantic_spans=[(0, 2)])

    def test_waiter_retries_when_owner_cancels(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(b'module m; endmodule\n')
            source = open_source(path)
            started, waiting, release = Event(), Event(), Event()
            result = task_router.ContextSliceSet((), 0, 0, True, 'test')

            class ObservedFuture(Future):
                def result(self, timeout=None):
                    waiting.set()
                    return super().result(timeout)

            def canceled_build():
                started.set()
                if not release.wait(3):
                    raise RuntimeError('test timeout')
                raise IndexCancelled('owner canceled')

            with patch.object(task_router, 'Future', ObservedFuture), ThreadPoolExecutor(max_workers=2) as pool:
                owner = pool.submit(task_router._cached_rtl_context, source, 'ART', 10, 'RTL', canceled_build)
                self.assertTrue(started.wait(3))
                waiter = pool.submit(task_router._cached_rtl_context, source, 'ART', 10, 'RTL', lambda: result)
                try:
                    self.assertTrue(waiting.wait(3))
                finally:
                    release.set()
                with self.assertRaises(IndexCancelled):
                    owner.result(timeout=3)
                self.assertIs(waiter.result(timeout=3), result)

    def test_different_range_budgets_do_not_share_failed_builds(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(b'module m; endmodule\n')
            source = open_source(path)
            started, release = Event(), Event()
            result = task_router.ContextSliceSet((), 0, 0, True, 'test')

            def limited():
                started.set()
                if not release.wait(3):
                    raise RuntimeError('test timeout')
                raise ValueError('range limit')

            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(task_router._cached_rtl_context, source, 'ART', 10, 'RTL', limited, max_ranges=1)
                self.assertTrue(started.wait(3))
                try:
                    second = pool.submit(task_router._cached_rtl_context, source, 'ART', 10, 'RTL',
                                         lambda: result, max_ranges=10)
                    self.assertIs(second.result(timeout=3), result)
                finally:
                    release.set()
                with self.assertRaisesRegex(ValueError, 'range limit'):
                    first.result(timeout=3)

    def test_canceled_request_does_not_use_cached_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(b'module m; endmodule\n')
            source = open_source(path)
            result = task_router.ContextSliceSet((), 0, 0, True, 'test')
            task_router._cached_rtl_context(source, 'ART', 10, 'RTL', lambda: result)
            cancel = Event()
            cancel.set()
            with self.assertRaises(IndexCancelled):
                task_router._cached_rtl_context(source, 'ART', 10, 'RTL', lambda: result, cancel_event=cancel)


if __name__ == '__main__':
    unittest.main()
