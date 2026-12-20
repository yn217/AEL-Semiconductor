"""Bounded single-flight cache for expensive, immutable comparison results."""
from collections import OrderedDict
from concurrent.futures import Future
from sys import getsizeof
from threading import BoundedSemaphore, Lock

_comparison_workers = BoundedSemaphore(2)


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
        if isinstance(item, dict):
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

    def get(self, key, compute):
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
                return self._entries[key][0]
            future = self._pending.get(key)
            owner = future is None
            if owner:
                future = self._pending[key] = Future()
        if not owner:
            return future.result()
        try:
            with self._workers:
                value = compute()
                size = result_size(value, self._max_bytes)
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
