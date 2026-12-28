"""Finite, explicitly reviewed clock-edge schedule for cross-domain event comparisons."""


def compare_events(a, b, relation, schedule, *, min_gap=None, max_gap=None, gap_unit=None):
    """Compare event times on a finite common tick axis.

    A shared tick does not make edges of different clocks the same edge.
    Intervals and unlisted cycles remain unknown.
    """
    def unknown(reason):
        return dict(status='unknown', reason=reason)

    if not all(isinstance(event.get('domain'), str) and event['domain'] for event in (a, b)):
        return unknown('clock-domain-missing')
    if a['domain'] == b['domain']:
        return unknown('cross-domain-required')
    if not isinstance(schedule, dict) or schedule.get('state') != 'approved' or not isinstance(
            schedule.get('reviewRef'), str) or not schedule['reviewRef'].strip():
        return unknown('cross-domain-timebase-required')
    if 'start' in a or 'start' in b or relation not in ('before', 'after', 'same_edge'):
        return unknown('cross-domain-relation-unsupported')
    if any(type(v) is not int or v < 0 for v in (min_gap, max_gap) if v is not None):
        raise ValueError('gap bounds must be non-negative integers')
    if min_gap is not None and max_gap is not None and min_gap > max_gap:
        raise ValueError('minimum gap exceeds maximum')
    if (min_gap is not None or max_gap is not None) and gap_unit != 'tick':
        return unknown('cross-domain-gap-unit-required')
    domains = schedule.get('tickByDomain')
    if not isinstance(domains, dict):
        return unknown('invalid-clock-schedule')
    ticks = []
    for event in (a, b):
        cycle = event.get('cycle')
        if type(cycle) is not int or cycle < 0:
            return unknown('cycle-unspecified')
        entries = domains.get(event.get('domain'))
        if not isinstance(entries, dict):
            return unknown('clock-schedule-domain-missing')
        if len(entries) > 10000:
            return unknown('clock-schedule-limit')
        edges = {}
        for key, tick in entries.items():
            if type(key) is int and key >= 0:
                ordinal = key
            elif (isinstance(key, str) and len(key) <= 18 and key.isascii()
                  and key.isdecimal() and str(int(key)) == key):
                ordinal = int(key)
            else:
                return unknown('invalid-clock-schedule')
            if ordinal in edges or type(tick) is not int or tick < 0:
                return unknown('invalid-clock-schedule')
            edges[ordinal] = tick
        ordered = [tick for _, tick in sorted(edges.items())]
        if any(x >= y for x, y in zip(ordered, ordered[1:])):
            return unknown('invalid-clock-schedule')
        if cycle not in edges:
            return unknown('clock-schedule-edge-missing')
        ticks.append(edges[cycle])
    if relation == 'same_edge':
        return dict(status='violated', reason='different-clock-edges', ticks=ticks)
    gap = ticks[1] - ticks[0] if relation == 'before' else ticks[0] - ticks[1]
    satisfied = gap > 0 and (min_gap is None or gap >= min_gap) and (max_gap is None or gap <= max_gap)
    return dict(status='satisfied' if satisfied else 'violated', ticks=ticks, gapTicks=gap)
