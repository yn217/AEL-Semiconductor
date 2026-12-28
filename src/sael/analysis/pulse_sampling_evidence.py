"""Evaluate finite digital pulse observations (§8.2–8.3). No CDC safety proof.

Times are integer ticks in one declared unit. Pulses are high/active intervals
with inclusive start and exclusive end. Interval means start-to-start.
Complete edge and pulse inventories must be explicitly asserted by the caller.
"""

from bisect import bisect_left


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def evaluate_pulse_sampling(observation, limits=None):
    """Return observed sampling and anchored limit comparisons within a window.

    `observation` has unit, edge (posedge/negedge), window [start,end],
    pulses [[start,end],...], targetEdges, pulsesComplete and edgesComplete.
    `limits` optionally contains widthMinimum and intervalMinimum, each with
    value, unit and sourceAnchors. Missing limits remain unknown. These digital
    observations cannot establish setup/hold, metastability or transfer safety.
    """
    if not isinstance(observation, dict):
        raise ValueError('observation must be a mapping')
    unit, edge = observation.get('unit'), observation.get('edge')
    window = observation.get('window')
    pulses, edges = observation.get('pulses'), observation.get('targetEdges')
    if (not _text(unit) or edge not in ('posedge', 'negedge') or not isinstance(window, (list, tuple))
            or len(window) != 2 or not all(type(t) is int for t in window) or window[0] >= window[1]):
        raise ValueError('unit, edge and increasing observation window required')
    if (not isinstance(pulses, (list, tuple)) or not isinstance(edges, (list, tuple))
            or len(pulses) > 100000 or len(edges) > 100000):
        raise ValueError('bounded pulse and target edge lists required')
    lo, hi = window
    previous_end = None
    for pulse in pulses:
        if (not isinstance(pulse, (list, tuple)) or len(pulse) != 2 or not all(type(t) is int for t in pulse)
                or pulse[0] >= pulse[1] or pulse[1] <= lo or pulse[0] >= hi
                or (previous_end is not None and pulse[0] <= previous_end)):
            raise ValueError('pulses must be ordered, separated and intersect the window')
        previous_end = pulse[1]
    if any(type(t) is not int or not lo <= t < hi for t in edges) or any(a >= b for a, b in zip(edges, edges[1:])):
        raise ValueError('target edges must be strictly ordered within the window')
    limits = {} if limits is None else limits
    if not isinstance(limits, dict) or set(limits) - {'widthMinimum', 'intervalMinimum'}:
        raise ValueError('invalid limit names')
    for limit in limits.values():
        if (not isinstance(limit, dict) or type(limit.get('value')) is not int or limit['value'] <= 0
                or limit.get('unit') != unit or not isinstance(limit.get('sourceAnchors'), list)
                or not limit['sourceAnchors'] or not all(_text(a) for a in limit['sourceAnchors'])):
            raise ValueError('limits require positive integer value, matching unit and source anchors')

    def compare(value, name):
        limit = limits.get(name)
        if value is None or limit is None:
            return 'unknown'
        return 'meets_minimum' if value >= limit['value'] else 'below_minimum'

    rows, intervals = [], []
    for start, end in pulses:
        first = bisect_left(edges, max(start, lo))
        last = bisect_left(edges, min(end, hi))
        complete = lo <= start and end <= hi
        width = end - start if complete else None
        sampled = ('observed' if first < last else 'not_observed'
                   if complete and observation.get('edgesComplete') is True else 'unknown')
        rows.append(dict(start=start, end=end, width=width, widthComparison=compare(width, 'widthMinimum'),
                         sampling=sampled, observedEdgeCount=last-first))
    for a, b in zip(pulses, pulses[1:]):
        interval = b[0] - a[0] if (observation.get('pulsesComplete') is True and lo <= a[0] < b[0] < hi) else None
        intervals.append(dict(fromStart=a[0], toStart=b[0], interval=interval,
                              comparison=compare(interval, 'intervalMinimum')))
    return dict(unit=unit, edge=edge, window=list(window), pulses=rows, intervals=intervals,
                limits=limits, safety='not_proven')
