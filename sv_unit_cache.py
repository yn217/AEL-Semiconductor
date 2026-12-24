"""Bounded snapshot-local cache of SystemVerilog module boundaries."""
from collections import OrderedDict
from collections.abc import Mapping
from threading import RLock


class UnitBoundaryCache(OrderedDict):
    """Caller holds the snapshot's SV cache lock for concurrent access."""
    def __init__(self, max_files=32, max_units=200_000):
        super().__init__()
        self.max_files = max_files
        self.max_units = max_units
        self.weights = {}
        self.units = 0


    def __getitem__(self, key):
        value = super().__getitem__(key)
        self.move_to_end(key)
        return value

    def __setitem__(self, key, value):
        weight = max(1, sum(len(ranges) for ranges in value.values()))
        if key in self:
            self.units -= self.weights.pop(key)
            super().__delitem__(key)
        if weight > self.max_units:
            return
        super().__setitem__(key, value)
        self.weights[key] = weight
        self.units += weight
        while len(self) > self.max_files or self.units > self.max_units:
            old = next(iter(self))
            super().__delitem__(old)
            self.units -= self.weights.pop(old)

    def get(self, key, default=None):
        return self[key] if key in self else default

    def clear(self):
        super().clear()
        self.weights.clear()
        self.units = 0


class DerivedUnitCache(Mapping):
    """Thread-safe bounded cache for derived SV indexes.

    An oversized value is returned to its caller without being retained.
    """
    def __init__(self, weight=len, max_files=32, max_units=200_000):
        self.weight, self.max_files, self.max_units = weight, max_files, max_units
        self._entries = OrderedDict()
        self._units = 0
        self._lock = RLock()

    def get(self, key, default=None):
        with self._lock:
            if key not in self._entries:
                return default
            self._entries.move_to_end(key)
            return self._entries[key][0]

    def __setitem__(self, key, value):
        with self._lock:
            previous = self._entries.pop(key, None)
            if previous is not None:
                self._units -= previous[1]
            size = max(1, self.weight(value))
            if size > self.max_units:
                return
            self._entries[key] = value, size
            self._units += size
            while len(self._entries) > self.max_files or self._units > self.max_units:
                _, (_, removed) = self._entries.popitem(last=False)
                self._units -= removed

    def setdefault(self, key, value):
        with self._lock:
            if key in self._entries:
                return self.get(key)
            self[key] = value
            return value

    def __getitem__(self, key):
        with self._lock:
            if key not in self._entries:
                raise KeyError(key)
            return self.get(key)

    def __contains__(self, key):
        with self._lock:
            return key in self._entries

    def __iter__(self):
        with self._lock:
            return iter(tuple(self._entries))

    def __len__(self):
        with self._lock:
            return len(self._entries)

    def items(self):
        with self._lock:
            return [(key, value) for key, (value, _) in self._entries.items()]
