"""Finite enumeration skeletons, counts and cursors (D15 / docs/35 §4, §10, EXP-D01/D05/D06).

Pure functions, no persistence. A skeleton is an Operation tuple before phase, resource and time
expansion. Simultaneous (same-edge) relations are symmetric and use multisets; directional relations
keep their order. Counts and ordinals are Python integers, never floats, and pages are generated
lazily from the ordinal, so a 2^54 product is counted without being expanded. maxCases is an
execution budget, never the denominator. Nothing here says a skeleton is executable or approved.
"""
from fractions import Fraction
from math import comb
from math import nextafter

PAGE_MAX = 200
KINDS = ('simultaneous_pair', 'ordered_pair', 'simultaneous_triple')


def skeleton_count(kind, n):
    if type(n) is not int or n < 0:
        raise ValueError('Invalid operation count')
    if kind == 'simultaneous_pair':
        return n * (n + 1) // 2          # multiset of size 2: the diagonal is included
    if kind == 'ordered_pair':
        return n * n
    if kind == 'simultaneous_triple':
        return n * (n + 1) * (n + 2) // 6  # multiset of size 3; repetition allowed
    raise ValueError('Unknown skeleton kind')


def scope_statement(n):
    """What the manual M2 enumeration covers for n operations, and what it explicitly does NOT.

    Enumerated: the three skeleton kinds above - skeletons only, before phase / resource / time expansion; none is
    evaluated, reviewed or approved by being listed. maxArity=3 is the manual-M2 assumption of this module (docs/35
    makes maxArity a plan parameter). Not enumerated (never merged into the enumerated counts): ordered
    triples, which keep the order that the simultaneous triple discards, simultaneous groups of four, and
    anything larger. The unexplored list is a statement of scope, not a claim that those cases are impossible.
    """
    if type(n) is not int or n < 0:
        raise ValueError('Invalid operation count')
    enumerated = [dict(kind=kind, count=skeleton_count(kind, n)) for kind in KINDS]
    not_enumerated = [dict(kind='ordered_triple', count=n ** 3, reason='order_not_enumerated_for_three_or_more'),
                  dict(kind='simultaneous_quad', count=comb(n + 3, 4), reason='arity_above_m2_limit'),
                  dict(kind='arity_five_or_more', count=None, reason='arity_above_m2_limit')]
    return dict(operations=n, maxArity=3, enumerated=enumerated, notEnumerated=not_enumerated,
                note='skeleton counts before phase/resource/time expansion; nothing listed is evaluated or approved; '
                     'the notEnumerated list states scope and is not a completeness claim; the two groups must not be added')


def _multiset(n, size, ordinal):
    """Unrank the `ordinal`-th non-decreasing index tuple of the given size over range(n)."""
    result, low = [], 0
    for position in range(size):
        remaining = size - position - 1
        # The hockey-stick identity gives the number of tuples skipped
        # before value without walking every operation in the catalog.
        base = comb(n - low + remaining, remaining + 1)

        def skipped(value):
            return base - comb(n - value + remaining, remaining + 1)

        left, right = low, n
        while left + 1 < right:
            middle = (left + right) // 2
            if skipped(middle) <= ordinal:
                left = middle
            else:
                right = middle
        if left >= n or skipped(left) > ordinal:
            raise ValueError('Ordinal out of range')
        ordinal -= skipped(left)
        result.append(left)
        low = left
    return tuple(result)


def skeleton_at(kind, operations, ordinal):
    """The skeleton with this ordinal. Ordered pairs are (first, second); multisets are sorted tuples."""
    n = len(operations)
    if type(ordinal) is not int or not 0 <= ordinal < skeleton_count(kind, n):
        raise ValueError('Ordinal out of range')
    if kind == 'ordered_pair':
        return tuple(operations[i] for i in divmod(ordinal, n))
    return tuple(operations[i] for i in _multiset(n, 2 if kind == 'simultaneous_pair' else 3, ordinal))


def mixed_radix(ordinal, sizes):
    """Axis indexes of a Cartesian product ordinal (first axis varies slowest)."""
    sizes = tuple(sizes)
    total = product_count(sizes)
    if type(ordinal) is not int or not 0 <= ordinal < total:
        raise ValueError('Ordinal out of range')
    indexes = []
    for size in reversed(sizes):
        ordinal, index = divmod(ordinal, size)
        indexes.append(index)
    return tuple(reversed(indexes))


def product_count(sizes):
    total = 1
    for size in sizes:
        if type(size) is not int or size < 0:
            raise ValueError('Invalid axis size')
        total *= size
    return total


def _count(value, name, allow_none=False):
    if value is None and allow_none:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f'{name} must be a non-negative integer' + (' or None' if allow_none else ''))
    return value


def new_cursor(plan_id, revision):
    return dict(planId=plan_id, revision=revision, nextOrdinal='0', exhausted=False)


def _ordinal(cursor):
    text = cursor.get('nextOrdinal')
    if not isinstance(text, str) or not text.isascii() or not text.isdecimal() or (len(text) > 1 and text[0] == '0'):
        raise ValueError('Invalid cursor ordinal')
    return int(text)


def page(plan, cursor, total, produce, size=100):
    """Take up to `size` items starting at the cursor and return (items, next_cursor).

    `total` is the exact count or None (unknown); an unknown total never reports exhausted
    unless `produce` itself runs out. A cursor of another plan id or revision is rejected.
    """
    if (cursor.get('planId'), cursor.get('revision')) != (plan['id'], plan['revision']):
        raise ValueError('Cursor belongs to another plan revision')
    if type(size) is not int or not 1 <= size <= PAGE_MAX:
        raise ValueError('Invalid page size')
    total = _count(total, 'total', allow_none=True)
    exhausted = cursor.get('exhausted')
    if type(exhausted) is not bool:
        raise ValueError('Invalid cursor state')
    start = _ordinal(cursor)
    if total is not None and start > total:
        raise ValueError('Cursor exceeds the total')
    if exhausted and total is not None and start < total:
        raise ValueError('Cursor claims exhaustion before the total')  # never accept an unprocessed remainder
    if exhausted or (total is not None and start >= total):
        return [], dict(cursor, nextOrdinal=str(start), exhausted=True)
    stop = start + size if total is None else min(start + size, total)
    items = []
    for ordinal in range(start, stop):
        item = produce(ordinal)
        if item is None:
            if total is not None:
                raise ValueError(f'Producer stopped at {ordinal} before the known total {total}')
            return items, dict(cursor, nextOrdinal=str(ordinal), exhausted=True)
        items.append(dict(ordinal=str(ordinal), value=item))
    return items, dict(cursor, nextOrdinal=str(stop), exhausted=total is not None and stop >= total)


def progress(total, enumerated):
    """Completion rate is null for an unknown or empty denominator (never 0/0 or 100%)."""
    total = _count(total, 'total', allow_none=True)
    enumerated = _count(enumerated, 'enumerated')
    if total is not None and enumerated > total:
        raise ValueError('Enumerated exceeds the total')
    if total is None or total == 0:
        return dict(total=None if total is None else str(total), enumerated=str(enumerated), rate=None)
    rate = float(Fraction(enumerated, total))
    if enumerated < total and rate == 1.0:
        rate = nextafter(1.0, 0.0)
    return dict(total=str(total), enumerated=str(enumerated), rate=rate)
