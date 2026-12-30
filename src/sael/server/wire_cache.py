"""Bounded, snapshot-local cache for encoded workbench responses."""
from collections import OrderedDict
from concurrent.futures import Future
import gzip
from threading import BoundedSemaphore, Lock


class WireBusy(RuntimeError):
    """The bounded response-build queue is full."""


class WireCache:
    def __init__(self, max_bytes=32 * 1024**2, max_entries=64, max_builds=8, max_pending=128):
        if type(max_builds) is not int or max_builds < 1:
            raise ValueError("max_builds must be a positive integer")
        if type(max_pending) is not int or max_pending < max_builds:
            raise ValueError("max_pending must be at least max_builds")
        self.build_slots = BoundedSemaphore(max_builds)
        self.max_pending = max_pending
        self.max_bytes, self.max_entries = max_bytes, max_entries
        self.entries, self.pending = OrderedDict(), {}
        self.weight = 0
        self.lock = Lock()

    def get(self, key, build):
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
            future = self.pending.get(key)
            owner = future is None
            if owner:
                if len(self.pending) >= self.max_pending:
                    raise WireBusy("Response build queue is full")
                future = self.pending[key] = Future()
        if not owner:
            return future.result()
        try:
            # Distinct misses can each allocate a large response. Limit
            # their simultaneous construction and compression independently
            # of the cache's retained-byte budget.
            with self.build_slots:
                raw = build()
                compressed = gzip.compress(raw, compresslevel=1, mtime=0) if len(raw) >= 16 * 1024 else None
                value = raw, compressed
                weight = len(raw) + (len(compressed) if compressed else 0)
        except BaseException as exc:
            with self.lock:
                self.pending.pop(key, None)
                future.set_exception(exc)
            raise
        with self.lock:
            if weight <= self.max_bytes and self.max_entries > 0:
                self.entries[key] = value
                self.weight += weight
                while self.weight > self.max_bytes or len(self.entries) > self.max_entries:
                    _, (old, zipped) = self.entries.popitem(last=False)
                    self.weight -= len(old) + (len(zipped) if zipped else 0)
            self.pending.pop(key, None)
            future.set_result(value)
        return value
