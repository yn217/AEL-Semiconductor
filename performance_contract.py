"""Core rules for bandwidth/latency analysis (docs/48 section 9.2). Insufficient evidence yields unknown."""
from decimal import Decimal, InvalidOperation
import math

BYTE_BITS, GB = Decimal(8), Decimal(10) ** 9
LATENCY_BASES = {"request-accept": ("request", "accept"), "request-response": ("request", "response"),
                 "accept-response": ("accept", "response")}
PERCENTILE_METHODS = ("nearest-rank", "linear")


def unknown(*reasons):
    return dict(status="unknown", reasons=list(reasons))


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        return None
    return n if n.is_finite() else None


def _rates(bits_per_s):
    return dict(status="ok", bitsPerSecond=str(bits_per_s), bytesPerSecond=str(bits_per_s / BYTE_BITS),
                gigabytesPerSecond=str(bits_per_s / BYTE_BITS / GB))


def bandwidth(accepted_payload_bits, seconds):
    bits, t = _num(accepted_payload_bits), _num(seconds)
    if bits is None or t is None:
        return unknown("missing-input")
    if bits < 0 or t <= 0:
        return unknown("invalid-input")
    return _rates(bits / t)


def theoretical_peak(width_bits, frequency_hz, transfers_per_edge):
    values = [_num(v) for v in (width_bits, frequency_hz, transfers_per_edge)]
    if None in values:
        return unknown("missing-input")
    if any(v <= 0 for v in values):
        return unknown("invalid-input")
    return dict(_rates(values[0] * values[1] * values[2]), kind="theoretical")


def cycles_to_seconds(cycles, domain, clocks):
    """clocks: {domain: frequency_hz}. Cycle counts are meaningless without their domain's clock."""
    c, f = _num(cycles), _num((clocks or {}).get(domain))
    if f is None or f <= 0:
        return unknown("missing-clock")
    if c is None:
        return unknown("missing-input")
    return dict(status="ok", seconds=str(c / f))


def add_cycles(items, clocks):
    """items: [(cycles, domain)]. Different domains are never added directly."""
    if not items:
        return unknown("missing-input")
    if len({d for _, d in items}) > 1:
        return unknown("cross-domain-cycle-sum")
    nums = [_num(c) for c, _ in items]
    if None in nums:
        return unknown("missing-input")
    return cycles_to_seconds(sum(nums), items[0][1], clocks)


def latency(events, basis):
    """events: {request, accept, response} timestamps in seconds."""
    if basis not in LATENCY_BASES:
        return unknown("unknown-basis")
    start, end = (_num((events or {}).get(k)) for k in LATENCY_BASES[basis])
    if start is None or end is None:
        return unknown("missing-event")
    if end < start:
        return unknown("negative-latency")
    return dict(status="ok", basis=basis, seconds=str(end - start))


def percentile(samples, p, method):
    if method not in PERCENTILE_METHODS:
        return unknown("percentile-method-required")
    xs, p = [_num(s) for s in samples], _num(p)
    if not xs or None in xs:
        return unknown("missing-input")
    if p is None or not 0 <= p <= 100:
        return unknown("invalid-percentile")
    xs.sort()
    if method == "nearest-rank":
        value = xs[max(math.ceil(p / 100 * len(xs)), 1) - 1]
    else:
        pos = p / 100 * (len(xs) - 1)
        lo = int(pos)
        value = xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (pos - lo)
    return dict(status="ok", statistic="percentile", percentile=str(p), method=method, value=str(value))


def latency_summary(samples, percentiles=(), method=None):
    xs = [_num(s) for s in samples]
    if not xs or None in xs:
        return unknown("missing-input")
    return dict(status="ok", mean=str(sum(xs) / len(xs)), max=str(max(xs)), count=len(xs),
                percentiles=[percentile(xs, p, method) for p in percentiles])


def window_transactions(transactions, window):
    """transactions: [{start,end|None,bits}]; window: {start,end,includeIncomplete}. Unfinished handling must be declared."""
    window = window or {}
    inc = window.get("includeIncomplete")
    s, e = _num(window.get("start")), _num(window.get("end"))
    if s is None or e is None or e <= s:
        return unknown("measurement-window-undefined")
    if not isinstance(inc, bool):
        return unknown("incomplete-policy-required")
    done = [t for t in transactions if t.get("end") is not None and s <= _num(t["end"]) <= e]
    open_ = [t for t in transactions if t.get("end") is None and _num(t["start"]) <= e]
    used = done + (open_ if inc else [])
    bits = sum(Decimal(str(t["bits"])) for t in used)
    return dict(bandwidth(bits, e - s), includeIncomplete=inc, incompleteCount=len(open_), counted=len(used))


def compare_to_peak(measured, peak):
    if measured.get("status") != "ok" or peak.get("status") != "ok":
        return unknown("missing-input")
    return dict(status="ok", ratio=str(Decimal(measured["bitsPerSecond"]) / Decimal(peak["bitsPerSecond"])))
