"""Snapshot-local, weighted LRU for selective SystemVerilog indexes."""
from collections import OrderedDict
from concurrent.futures import Future, TimeoutError
from threading import RLock
from source_index import IndexCancelled


class ModuleIndexCache:
    def __init__(self, max_entries=32, max_nodes=200_000):
        self.max_entries = max_entries
        self.max_nodes = max_nodes
        self._entries = OrderedDict()
        self._weight = 0
        self._lock = RLock()
        self._builds = {}

    def get(self, key, default=None):
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return default
            self._entries.move_to_end(key)
            return entry[0]

    def __getitem__(self, key):
        with self._lock:
            entry = self._entries[key]
            self._entries.move_to_end(key)
            return entry[0]

    def __contains__(self, key):
        with self._lock:
            return key in self._entries

    def pop(self, key, default=None):
        with self._lock:
            entry = self._entries.pop(key, None)
            if entry is None:
                return default
            self._weight -= entry[1]
            return entry[0]

    def __setitem__(self, key, index):
        weight = max(1, len(index.nodes))
        with self._lock:
            old = self._entries.pop(key, None)
            if old is not None:
                self._weight -= old[1]
            if weight > self.max_nodes:
                return
            self._entries[key] = (index, weight)
            self._weight += weight
            while len(self._entries) > self.max_entries or self._weight > self.max_nodes:
                _, (_, removed_weight) = self._entries.popitem(last=False)
                self._weight -= removed_weight

    def items(self):
        with self._lock:
            return [(key, entry[0]) for key, entry in self._entries.items()]

    def get_or_build(self, key, build, cancel=None):
        while True:
            if cancel is not None and cancel.is_set():
                raise IndexCancelled("SV index request canceled")
            with self._lock:
                cached = self.get(key)
                if cached is not None:
                    return cached
                future = self._builds.get(key)
                owner = future is None
                if owner:
                    future = self._builds[key] = Future()
            if owner:
                break
            try:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise IndexCancelled("SV index request canceled")
                    try:
                        return future.result(timeout=.05 if cancel is not None else None)
                    except TimeoutError:
                        if future.done():
                            raise
            except IndexCancelled:
                # The shared owner may have canceled its own build. An active
                # waiter can take ownership and build with its own signal.
                if cancel is not None and cancel.is_set():
                    raise
                continue
        try:
            index = build()
            if cancel is not None and cancel.is_set():
                raise IndexCancelled("SV index request canceled")
        except BaseException as error:
            with self._lock:
                self._builds.pop(key, None)
                future.set_exception(error)
            raise
        with self._lock:
            self[key] = index
            self._builds.pop(key, None)
            future.set_result(index)
        return index

    def __len__(self):
        with self._lock:
            return len(self._entries)
