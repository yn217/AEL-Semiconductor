"""Exact compressed id sets (sorted half-open intervals) for large expected/remaining obligation sets (SEC-036 section 5)."""
import hashlib
from bisect import bisect_right
from heapq import merge


class IdSet:
    __slots__ = ("runs", "_count")

    def __init__(self, runs=()):
        self._set_sorted(sorted(runs))

    def _set_sorted(self, runs):
        merged = []
        for lo, hi in runs:
            if type(lo) is not int or type(hi) is not int or lo < 0 or hi < lo:
                raise ValueError("invalid range")
            if lo == hi:
                continue
            if merged and lo <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        self.runs = tuple((lo, hi) for lo, hi in merged)
        self._count = sum(hi - lo for lo, hi in self.runs)

    @classmethod
    def _from_sorted_runs(cls, runs):
        result = cls.__new__(cls)
        result._set_sorted(runs)
        return result

    @classmethod
    def from_sorted_ids(cls, ids):
        """Consume ordered IDs in one pass without retaining a per-ID set.

        Duplicate IDs are returned in encounter order before collapsing.
        """
        runs, duplicates, previous = [], [], None
        for item in ids:
            if type(item) is not int or item < 0 or (previous is not None and item < previous):
                raise ValueError("IDs must be nonnegative sorted integers")
            if item == previous:
                duplicates.append(item)
            elif runs and item == runs[-1][1]:
                runs[-1][1] = item + 1
            else:
                runs.append([item, item + 1])
            previous = item
        return cls._from_sorted_runs(runs), duplicates

    @classmethod
    def from_ids(cls, ids):
        """Return (set, duplicates); duplicates are detected before collapsing."""
        seen, dups = set(), []
        for i in ids:
            if i in seen:
                dups.append(i)
            seen.add(i)
        return cls((i, i + 1) for i in seen), dups

    def __len__(self):
        return self._count

    def __contains__(self, item):
        k = bisect_right(self.runs, (item, float("inf"))) - 1
        return k >= 0 and self.runs[k][0] <= item < self.runs[k][1]

    def union(self, other):
        return IdSet._from_sorted_runs(merge(self.runs, other.runs))

    def intersection(self, other):
        out, a, b = [], self.runs, other.runs
        i = j = 0
        while i < len(a) and j < len(b):
            lo, hi = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
            if lo < hi:
                out.append((lo, hi))
            if a[i][1] < b[j][1]:
                i += 1
            else:
                j += 1
        return IdSet._from_sorted_runs(out)

    def difference(self, other):
        out, j = [], 0
        for lo, hi in self.runs:
            while j < len(other.runs):
                olo, ohi = other.runs[j]
                if ohi <= lo:
                    j += 1
                    continue
                if olo >= hi:
                    break
                if olo > lo:
                    out.append((lo, olo))
                lo = max(lo, ohi)
                if lo >= hi:
                    break
                j += 1
            if lo < hi:
                out.append((lo, hi))
        return IdSet._from_sorted_runs(out)

    def page(self, cursor=0, limit=100):
        """Ids >= cursor, at most limit; second value is the resume cursor or None."""
        if limit < 1:
            raise ValueError("invalid limit")
        ids = []
        start = max(0, bisect_right(self.runs, (cursor, float("inf"))) - 1)
        for idx in range(start, len(self.runs)):
            lo, hi = self.runs[idx]
            if hi <= cursor:
                continue
            for i in range(max(lo, cursor), hi):
                if len(ids) == limit:
                    return ids, i
                ids.append(i)
        return ids, None

    def digest(self):
        digest = hashlib.sha256()
        for index, (lo, hi) in enumerate(self.runs):
            if index:
                digest.update(b";")
            digest.update(f"{lo}-{hi}".encode())
        return digest.hexdigest()


def plain_bitmap_bytes(universe):
    """Size of a single-Boolean plain bitmap; not a storage claim for IDs, multiple states or DB."""
    return (universe + 7) // 8
