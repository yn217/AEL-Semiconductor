"""Bounded single-flight cache for expensive, immutable comparison results."""
from collections import OrderedDict
from array import array
from bisect import bisect_right
from concurrent.futures import Future, TimeoutError
import json
from sys import getsizeof
from tempfile import TemporaryFile
from threading import BoundedSemaphore, Lock

_comparison_workers = BoundedSemaphore(2)


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        from source_index import IndexCancelled
        raise IndexCancelled("Comparison canceled")


class PagedResults:
    """Read-only indexed temporary storage for large JSON comparison results."""
    def __init__(self, rows, disk_limit, cancel=None):
        self._file = TemporaryFile(mode="w+b")
        self._lock = Lock()
        self._offsets = array("Q", [0])
        try:
            for index, row in enumerate(rows):
                if index % 256 == 0:
                    check_cancel(cancel)
                data = json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf8")
                if self._offsets[-1] + len(data) > disk_limit:
                    raise ValueError("Comparison exceeds temporary storage budget")
                self._file.write(data)
                self._offsets.append(self._offsets[-1] + len(data))
            check_cancel(cancel)
            self._file.flush()
        except BaseException:
            self._file.close()
            raise

    def __len__(self):
        return len(self._offsets) - 1

    def __del__(self):
        stream = getattr(self, "_file", None)
        if stream is not None:
            stream.close()

    def __getitem__(self, key):
        if isinstance(key, slice):
            first, stop, step = key.indices(len(self))
            if step != 1:
                return [self[i] for i in range(first, stop, step)]
            rows = []
            while first < stop:
                # Read adjacent rows together, keeping temporary buffers bounded.
                end = min(stop, max(first + 1, bisect_right(
                    self._offsets, self._offsets[first] + 4 * 1024 * 1024) - 1))
                base = self._offsets[first]
                with self._lock:
                    self._file.seek(base)
                    data = self._file.read(self._offsets[end] - base)
                rows.extend(json.loads(data[self._offsets[i] - base:self._offsets[i + 1] - base])
                            for i in range(first, end))
                first = end
            return rows
        if key < 0:
            key += len(self)
        if not 0 <= key < len(self):
            raise IndexError(key)
        with self._lock:
            self._file.seek(self._offsets[key])
            data = self._file.read(self._offsets[key + 1] - self._offsets[key])
        return json.loads(data)


def result_size(value, limit):
    """Estimate retained JSON-like result size, stopping once over budget.

    Shared objects are counted more than once to keep the estimate conservative.
    """
    size = 0

    def visit(item):
        nonlocal size
        size += getsizeof(item)
        if size > limit:
            return
        if isinstance(item, PagedResults):
            size += getsizeof(item._offsets)
        elif isinstance(item, dict):
            for key, child in item.items():
                visit(key)
                if size > limit:
                    break
                visit(child)
                if size > limit:
                    break
        elif isinstance(item, (list, tuple)):
            for child in item:
                visit(child)
                if size > limit:
                    break

    visit(value)
    return size


class ComparisonCache:
    def __init__(self, capacity=2, max_bytes=32 * 1024 * 1024):
        if capacity < 1 or max_bytes < 1:
            raise ValueError("Invalid comparison cache limits")
        self._capacity = capacity
        self._max_bytes = max_bytes
        self._bytes = 0
        self._entries = OrderedDict()
        self._pending = {}
        self._lock = Lock()
        # RTL and specification comparisons share the memory budget.
        self._workers = _comparison_workers

    def get_paged(self, key, compute, *, with_scope=False, cancel=None):
        """Spool oversized results while preserving the comparison's page interface."""
        def build():
            value = compute()
            if result_size(value, self._max_bytes) <= self._max_bytes:
                return value
            rows = value[0] if with_scope else value
            try:
                paged = PagedResults(rows, 256 * 1024 * 1024, cancel=cancel)
            except (OSError, ValueError):
                # Storage unavailable or full: preserve the result without caching it.
                return value
            return (paged, value[1]) if with_scope else paged
        return self.get(key, build, cancel=cancel)

    def get(self, key, compute, *, cancel=None):
        while True:
            check_cancel(cancel)
            with self._lock:
                if key in self._entries:
                    self._entries.move_to_end(key)
                    return self._entries[key][0]
                future = self._pending.get(key)
                owner = future is None
                if owner:
                    future = self._pending[key] = Future()
            if owner:
                break
            try:
                while True:
                    check_cancel(cancel)
                    try:
                        return future.result(timeout=.05 if cancel is not None else None)
                    except TimeoutError:
                        if future.done():
                            raise
            except Exception as error:
                from source_index import IndexCancelled
                if not isinstance(error, IndexCancelled):
                    raise
                check_cancel(cancel)
        try:
            while not self._workers.acquire(timeout=.05):
                check_cancel(cancel)
            try:
                check_cancel(cancel)
                value = compute()
                size = result_size(value, self._max_bytes)
                check_cancel(cancel)
            finally:
                self._workers.release()
        except BaseException as error:
            with self._lock:
                self._pending.pop(key)
                future.set_exception(error)
            raise
        with self._lock:
            if size <= self._max_bytes:
                self._entries[key] = (value, size)
                self._bytes += size
                self._entries.move_to_end(key)
                while len(self._entries) > self._capacity or self._bytes > self._max_bytes:
                    _, (_, removed_size) = self._entries.popitem(last=False)
                    self._bytes -= removed_size
            self._pending.pop(key)
            future.set_result(value)
        return value
