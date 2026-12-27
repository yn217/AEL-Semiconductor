"""EXT-127 bounded two-edge extensions of explicit operation prefixes.

Reuses SEC-022 event descriptions. These are candidate stimuli, not expected
behavior or reachability results. An edge may contain simultaneous events.
"""
from hashlib import sha256
import json

from sael.combination.sequence_plan import event


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def two_cycle_cases(events, scope, first, second, prefixes, *, max_edges=32, cursor=0, limit=100):
    """Enumerate A→B, B→A and A+B for each supplied prefix.

    Prefixes are lists of edges, each an unordered list of event IDs. Empty
    edges are explicit idle cycles. A cursor is an ordinal in this finite set.
    Cross-domain scheduling is left unresolved without an approved schedule.
    """
    if (not isinstance(events, dict) or not isinstance(scope, dict) or
            any(not isinstance(scope.get(k), str) or not scope[k] for k in
                ('planId', 'snapshotId', 'profileId', 'catalogDigest'))):
        raise ValueError('Pinned plan, snapshot, profile and catalog are required')
    if (type(max_edges) is not int or not 2 <= max_edges <= 32 or
            type(limit) is not int or not 1 <= limit <= 500 or type(cursor) is not int or cursor < 0):
        raise ValueError('Invalid finite sequence bound or cursor')
    if (not isinstance(first, str) or not isinstance(second, str) or
            first == second or first not in events or second not in events):
        raise ValueError('Two distinct known events are required')
    if not isinstance(prefixes, list) or not 1 <= len(prefixes) <= 1000:
        raise ValueError('Explicit prefixes are required')
    normalized = []
    for prefix in prefixes:
        if not isinstance(prefix, list) or len(prefix) + 2 > max_edges:
            raise ValueError('Prefix exceeds the edge bound')
        edges = []
        for edge in prefix:
            if (not isinstance(edge, list) or len(edge) > 256 or any(not isinstance(k, str) or k not in events for k in edge)
                    or len(set(edge)) != len(edge)):
                raise ValueError('Invalid prefix edge')
            edges.append(sorted(edge))
        normalized.append(edges)
    if len({_digest(p) for p in normalized}) != len(normalized):
        raise ValueError('Duplicate prefix')
    total = 3 * len(normalized)
    if cursor > total:
        raise ValueError('Cursor outside finite scope')
    used = {first, second} | {k for prefix in normalized for edge in prefix for k in edge}
    if any(not isinstance(events[k], dict) for k in used):
        raise ValueError('Invalid event description')
    for key in used:
        desc = events[key]
        if (any(desc.get(field) is not None and not isinstance(desc[field], str) for field in ('clockDomain', 'edge'))
                or not isinstance(desc.get('evidenceRefs', []), list)
                or any(not isinstance(ref, str) for ref in desc.get('evidenceRefs', []))):
            raise ValueError('Invalid event context')
    domains = {events[k].get('clockDomain') for k in used}
    edges = {events[k].get('edge') for k in used}
    if None in domains or '' in domains or len(domains) != 1 or None in edges or '' in edges or len(edges) != 1:
        return dict(status='unsupported_clock_schedule', cases=[], total=total,
                    nextCursor=cursor, complete=False, reason='single_clock_edge_schedule_required')
    variants = (('A_then_B', [[first], [second]]), ('B_then_A', [[second], [first]]),
                ('same_edge', [sorted([first, second])]))
    end = min(total, cursor + limit)
    cases = []
    for ordinal in range(cursor, end):
        prefix_index, variant_index = divmod(ordinal, len(variants))
        family, suffix = variants[variant_index]
        edges = normalized[prefix_index] + suffix
        history = _digest(['EXT127/1', scope, max_edges])
        digests, occurrences = [], []
        for cycle, edge in enumerate(edges):
            # Include every edge, including idle, before hashing the next one.
            descriptions = [event(k, cycle, events, evidenceRefs=list(events[k].get('evidenceRefs') or []))
                            for k in edge]
            history = _digest([history, descriptions])
            digests.append(history)
            occurrences.extend(descriptions)
        cases.append(dict(id='SEQ-' + history, family=family, prefixIndex=prefix_index,
            prefixDigests=digests, edges=edges, events=occurrences,
            expected=None, reachability='UNTESTED', reviewState='PENDING'))
    return dict(status='ok', cases=cases, total=total,
                nextCursor=end if end < total else None, complete=end == total,
                scope='explicit_prefixes_with_two_edge_extensions')
