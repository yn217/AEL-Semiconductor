"""Scale and anomaly rules for doc 96 section 8.3.

Pure decisions only: nothing here measures, so no budget or goal is invented.
Unknown inputs yield 'unknown' rather than a confirmed value.
"""
import hashlib
import json
from itertools import islice

MAX_PAGE_ITEMS = 1000
MAX_LINE_WINDOW = 5000


def check_transfer(request):
    """Reject whole-file / whole-product transfers; require a bounded window."""
    kind = request.get('kind')
    if kind == 'file_range':
        start, end = request.get('startLine'), request.get('endLine')
        if type(start) is not int or type(end) is not int or start < 1 or end < start:
            return dict(allowed=False, diagnostic='invalid_range')
        if end - start + 1 > MAX_LINE_WINDOW:
            return dict(allowed=False, diagnostic='range_too_large')
        return dict(allowed=True, diagnostic=None)
    if kind in ('list', 'combinations', 'search'):
        limit = request.get('limit')
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE_ITEMS:
            return dict(allowed=False, diagnostic='page_limit_required')
        return dict(allowed=True, diagnostic=None)
    return dict(allowed=False, diagnostic='unsupported_transfer')


def product_size(radices):
    total = 1
    for radix in radices:
        if type(radix) is not int or radix < 0:
            raise ValueError('invalid radix')
        total *= radix
    return total


def combination_page(radices, cursor, limit):
    """One page of the cartesian product by ordinal; only `limit` tuples are built."""
    total = product_size(radices)
    if type(cursor) is not int or not 0 <= cursor <= total:
        raise ValueError('invalid cursor')
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE_ITEMS:
        raise ValueError('invalid limit')
    items = []
    for ordinal in range(cursor, min(total, cursor + limit)):
        digits, rest = [], ordinal
        for radix in reversed(radices):
            rest, digit = divmod(rest, radix)
            digits.append(digit)
        items.append(tuple(reversed(digits)))
    nxt = cursor + len(items)
    return dict(items=items, nextCursor=None if nxt >= total else nxt, total=total)


def resource_decision(budget, measured):
    """Compare a measured value to a ResourceBudget; no limit means unknown."""
    limit = budget.get('limit')
    if limit is None:
        return dict(state='unknown', diagnostic='budget_not_determined')
    if measured is None:
        return dict(state='unknown', diagnostic='not_measured')
    if measured > limit:
        return dict(state='limit_reached', diagnostic='limit_reached', partial=True)
    return dict(state='within_limit', diagnostic=None, partial=False)


def apply_limit(current_snapshot, candidate, limit_reached):
    """A limit hit publishes partial output with a diagnostic and keeps the old snapshot."""
    if limit_reached:
        return dict(active=current_snapshot, partial=True, diagnostic='limit_reached',
                    candidate=candidate)
    return dict(active=candidate, partial=False, diagnostic=None, candidate=None)


def index_digest(entries):
    blob = json.dumps(sorted(entries.items()), sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(blob.encode()).hexdigest()


def incremental_index_check(incremental, full):
    """Performance may only be evaluated once incremental content equals a full reindex."""
    same = index_digest(incremental) == index_digest(full)
    return dict(contentMatch=same, performanceEvaluable=same,
                diagnostic=None if same else 'incremental_mismatch')


def check_measurement_set(measurements):
    """Reject mixing snapshot/profile or cold/warm in one aggregate."""
    for key, code in (('snapshotId', 'snapshot_mismatch'), ('profileId', 'profile_mismatch'),
                      ('cacheMode', 'cache_mode_mixed')):
        if len({m.get(key) for m in measurements}) > 1:
            return dict(ok=False, diagnostic=code)
    return dict(ok=True, diagnostic=None)


def stress_count(iterable_factory, page=MAX_PAGE_ITEMS):
    """Walk a lazy sequence by pages, holding at most one page; returns (count, max_page)."""
    it, count, biggest = iterable_factory(), 0, 0
    while True:
        chunk = list(islice(it, page))
        if not chunk:
            break
        count += len(chunk)
        biggest = max(biggest, len(chunk))
    return count, biggest
