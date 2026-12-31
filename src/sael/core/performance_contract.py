"""Performance contract: candidate data-type validation (docs/48 9.1) and bandwidth/latency
analysis rules (docs/48 9.2). Candidates only; insufficient evidence yields unknown."""

from sael.project.resources import RESOURCE_ROOT
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
import math
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = RESOURCE_ROOT / "contracts/schemas/performance-contract-candidate.schema.json"


@lru_cache(maxsize=1)
def validator():
    return Draft202012Validator(json.loads(SCHEMA.read_text("utf8")))


def check_records(records, profile, snapshot_id):
    """Return {id: {"status", "errors"}}. status: valid | invalid | stale | unjudged.

    stale: record profile/snapshot differs from the current one.
    unjudged: Measurement whose metricRef is not a current valid Metric, or
    whose value is not a known quantity.
    """
    out, by_id = {}, {}
    for index, r in enumerate(records):
        rid = r.get("id") if isinstance(r, dict) else None
        errs = sorted(e.message for e in validator().iter_errors(r))
        key = rid if isinstance(rid, str) else "#%d" % index
        if key in out:
            out[key] = {"status": "invalid", "errors": out[key]["errors"] + errs + ["duplicate id"]}
            by_id.pop(key, None)
            continue
        out[key] = {"status": "invalid" if errs else "valid", "errors": errs}
        if not errs:
            by_id[key] = r
            if r["profileId"] != profile or r["baseSnapshotId"] != snapshot_id:
                out[key]["status"] = "stale"
    for rid, r in by_id.items():
        if r["kind"] != "Measurement" or out[rid]["status"] != "valid":
            continue
        metric = by_id.get(r["metricRef"])
        if metric is None or metric["kind"] != "Metric" or out[r["metricRef"]]["status"] != "valid":
            out[rid] = {"status": "unjudged", "errors": ["metricRef unresolved"]}
        elif metric["instancePath"] != r["instancePath"]:
            out[rid] = {"status": "unjudged", "errors": ["metricRef instance mismatch"]}
        elif r["value"]["state"] != "known":
            out[rid] = {"status": "unjudged", "errors": ["value " + r["value"]["state"]]}
    return out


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


def _gbps(result):
    if result["status"] != "ok":
        return dict(result, state="unknown")
    return Decimal(result["gigabytesPerSecond"])


def theoretical_bandwidth_gbps(width_bits, freq_hz, transfers_per_edge):
    """GB/s as Decimal, or an unknown dict (state="unknown")."""
    return _gbps(theoretical_peak(width_bits, freq_hz, transfers_per_edge))


def measured_bandwidth_gbps(accepted_payload_bits, window_ns):
    """GB/s as Decimal, or an unknown dict (state="unknown") when the window or bits are missing/invalid."""
    t = _num(window_ns)
    return _gbps(bandwidth(accepted_payload_bits, None if t is None else t / Decimal(10) ** 9))


def cycles_to_seconds(cycles, domain, clocks):
    """clocks: {domain: frequency_hz}. Cycle counts are meaningless without their domain's clock."""
    c, f = _num(cycles), _num((clocks or {}).get(domain))
    if f is None or f <= 0:
        return unknown("missing-clock")
    if c is None:
        return unknown("missing-input")
    if c < 0:
        return unknown("invalid-input")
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
    if any(n < 0 for n in nums):
        return unknown("invalid-input")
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
    if any(x < 0 for x in xs):
        return unknown("negative-latency")
    if percentiles and method not in PERCENTILE_METHODS:
        return unknown("percentile-method-required")
    return dict(status="ok", mean=str(sum(xs) / len(xs)), max=str(max(xs)), count=len(xs),
                percentiles=[percentile(xs, p, method) for p in percentiles])


INCOMPLETE_POLICY = {"include": True, "exclude": False}


def _warmup_undefined(warmup):
    if warmup is None:
        return False
    if isinstance(warmup, dict):
        warmup = warmup.get("value") if warmup.get("state") == "known" else None
    n = _num(warmup)
    return n is None or n != 0


def window_transactions(transactions, window):
    """transactions: [{start, end|None, bits, accepted, clockRef?}]; window: {start, end, includeIncomplete,
    warmup?, clockRef?}. Only accepted transactions count. Rules docs/48 9.2 does not define (straddling the
    window edge, nonzero warmup, clock mismatch) yield unknown."""
    window = window or {}
    policy = window.get("includeIncomplete")
    inc = INCOMPLETE_POLICY.get(policy) if isinstance(policy, str) else policy
    s, e = _num(window.get("start")), _num(window.get("end"))
    if s is None or e is None or e <= s:
        return unknown("measurement-window-undefined")
    if not isinstance(inc, bool):
        return unknown("incomplete-policy-required")
    if _warmup_undefined(window.get("warmup")):
        return unknown("warmup-rule-undefined")
    clock = window.get("clockRef")
    done, open_ = [], []
    for t in transactions:
        if not isinstance(t, dict):
            return unknown("invalid-transaction")
        start, end, bits = _num(t.get("start")), _num(t.get("end")), _num(t.get("bits"))
        if start is None or bits is None or bits < 0 or (t.get("end") is not None and (end is None or end < start)):
            return unknown("invalid-transaction")
        if not isinstance(t.get("accepted"), bool):
            return unknown("acceptance-unknown")
        if not t["accepted"]:
            continue
        if clock is not None and t.get("clockRef") != clock:
            return unknown("clock-mismatch")
        if start > e or (end is not None and end < s):
            continue
        if end is None:
            if start < s and inc:
                return unknown("window-boundary-rule-undefined")
            open_.append(t)
        elif end > e or start < s:
            return unknown("window-boundary-rule-undefined")
        else:
            done.append(t)
    used = done + (open_ if inc else [])
    bits = sum((_num(t["bits"]) for t in used), Decimal(0))
    return dict(bandwidth(bits, e - s), includeIncomplete=inc, incompleteCount=len(open_), counted=len(used))


def compare_to_peak(measured, peak):
    if measured.get("status") != "ok" or peak.get("status") != "ok":
        return unknown("missing-input")
    actual, ceiling = _num(measured.get("bitsPerSecond")), _num(peak.get("bitsPerSecond"))
    if actual is None or ceiling is None or actual < 0 or ceiling <= 0:
        return unknown("invalid-peak-comparison")
    return dict(status="ok", ratio=str(actual / ceiling))
