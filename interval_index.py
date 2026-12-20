"""Immutable interval index over rows whose first two fields are start/end.

Coordinates may be tuples. End coordinates are exclusive.
"""


class IntervalIndex:
    def __init__(self, ordered):
        self.rows = ordered
        base = 1
        while base < len(ordered):
            base *= 2
        self.base = base
        self.ends = [None] * (base * 2)
        for i, row in enumerate(ordered):
            self.ends[base + i] = row[1]
        for i in range(base - 1, 0, -1):
            left, right = self.ends[2 * i:2 * i + 2]
            self.ends[i] = right if left is None else left if right is None else max(left, right)

    def overlap(self, first, stop):
        """Yield overlapping rows in their original sorted order."""
        if first >= stop or not self.rows:
            return
        stack = [(1, 0, self.base)]
        while stack:
            node, lo, hi = stack.pop()
            if (lo >= len(self.rows) or self.ends[node] is None
                    or self.ends[node] <= first or self.rows[lo][0] >= stop):
                continue
            if hi - lo == 1:
                yield self.rows[lo]
                continue
            mid = (lo + hi) // 2
            stack.append((node * 2 + 1, mid, hi))
            stack.append((node * 2, lo, mid))
