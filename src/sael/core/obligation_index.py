"""Indexed, lazy obligation products for SEC-036. Ordinals are local to the manifest."""
from bisect import bisect_right
import hashlib
import json

from .expected_set import IdSet


class ObligationIndex:
    """Index scope × occurrence × perspective without expanding the product.

    Each partition is (scope_id, occurrences, perspective_keys). Perspective keys
    may be tuples containing pack, revision and perspective identifiers.
    """
    def __init__(self, partitions):
        self.parts = []
        self.starts = []
        self.lookup = {}
        count = 0
        for scope, occurrences, perspectives in partitions:
            if scope in self.lookup:
                raise ValueError("duplicate scope")
            occurrences, perspectives = tuple(occurrences), tuple(perspectives)
            oi = {key: i for i, key in enumerate(occurrences)}
            pi = {key: i for i, key in enumerate(perspectives)}
            if len(oi) != len(occurrences) or len(pi) != len(perspectives):
                raise ValueError("duplicate obligation dimension")
            self.lookup[scope] = (count, oi, pi)
            if not occurrences or not perspectives:
                continue
            self.starts.append(count)
            self.parts.append((scope, occurrences, perspectives))
            count += len(occurrences) * len(perspectives)
        self.count = count

    def ordinal(self, key):
        scope, occurrence, perspective = key
        try:
            start, oi, pi = self.lookup[scope]
            return start + oi[occurrence] * len(pi) + pi[perspective]
        except KeyError:
            return None

    def key(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.count:
            raise IndexError("ordinal outside manifest")
        part = bisect_right(self.starts, ordinal) - 1
        scope, occurrences, perspectives = self.parts[part]
        o, p = divmod(ordinal - self.starts[part], len(perspectives))
        return scope, occurrences[o], perspectives[p]

    def expected(self):
        return IdSet([(0, self.count)])

    def page(self, selected=None, cursor=0, limit=100):
        selected = self.expected() if selected is None else selected.intersection(self.expected())
        ordinals, next_cursor = selected.page(cursor, limit)
        return [(i, self.key(i)) for i in ordinals], next_cursor

    def digest(self):
        # Includes dimension order, since changing it changes ordinal identity.
        # Serialize one partition at a time, preserving the existing canonical
        # JSON bytes without allocating a second copy of the whole manifest.
        digest = hashlib.sha256()
        digest.update(b"[")
        for i, part in enumerate(self.parts):
            if i:
                digest.update(b",")
            data = json.dumps(part, ensure_ascii=False, separators=(",", ":"))
            digest.update(data.encode("utf-8"))
        digest.update(b"]")
        return digest.hexdigest()
