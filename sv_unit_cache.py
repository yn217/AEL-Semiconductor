"""Bounded snapshot-local cache of SystemVerilog module boundaries."""
from collections import OrderedDict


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
