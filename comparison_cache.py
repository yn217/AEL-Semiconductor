"""Bounded single-flight cache for expensive, immutable comparison results."""
from collections import OrderedDict
from concurrent.futures import Future
from threading import BoundedSemaphore, Lock

_comparison_workers = BoundedSemaphore(2)


class ComparisonCache:
    def __init__(self, capacity=2):
        if capacity < 1:
            raise ValueError("Invalid comparison cache limits")
        self._capacity = capacity
        self._entries = OrderedDict()
        self._pending = {}
        self._lock = Lock()
        # RTL and specification comparisons share the memory budget.
        self._workers = _comparison_workers

    def get(self, key, compute):
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
                return self._entries[key]
            future = self._pending.get(key)
            owner = future is None
            if owner:
                future = self._pending[key] = Future()
        if not owner:
            return future.result()
        try:
            with self._workers:
                value = compute()
        except BaseException as error:
            with self._lock:
                self._pending.pop(key)
                future.set_exception(error)
            raise
        with self._lock:
            self._entries[key] = value
            self._entries.move_to_end(key)
            while len(self._entries) > self._capacity:
                self._entries.popitem(last=False)
            self._pending.pop(key)
            future.set_result(value)
        return value
