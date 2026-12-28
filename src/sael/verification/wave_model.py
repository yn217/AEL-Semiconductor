"""Candidate data model for docs/61 9.1 (WaveArtifact, SignalBinding, WaveEvent)."""

from sael.project.resources import RESOURCE_ROOT
import json
import re
from fractions import Fraction
from pathlib import Path

UNIT_FS = {"fs": 1, "ps": 10**3, "ns": 10**6, "us": 10**9, "ms": 10**12, "s": 10**15}
UNIT_RE = re.compile(r"(1|10|100)(fs|ps|ns|us|ms|s)")
SCHEMA = RESOURCE_ROOT / "contracts" / "schemas" / "waveform-analysis-candidate.schema.json"

SUPPORTED_FORMATS = {"vcd"}

ARTIFACT_KEYS = {"artifactRef", "runId", "format", "tickUnit", "sourceDigest", "signalTableRef", "coveredRanges"}
BINDING_KEYS = {"waveSignalId", "instancePath", "declaredRange", "type", "aliasGroup", "rtlSignalRef", "quality"}
EVENT_KEYS = {"signalId", "tick", "value", "region", "sequenceWithinTick"}
MARKER_KEYS = {"markerId", "snapshotId", "profile", "instancePath", "tick", "sourceAnchor", "sourceDigest", "origin", "approval"}
MARKER_ORIGINS = ("definition", "candidate", "execution")
MARKER_APPROVALS = ("approved", "unapproved", "unknown")


def _tick(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _keys(obj, allowed, required, name):
    if not isinstance(obj, dict):
        raise ValueError(f"{name} must be an object")
    extra = set(obj) - allowed
    missing = required - set(obj)
    if extra or missing:
        raise ValueError(f"{name}: unexpected {sorted(extra)} missing {sorted(missing)}")


def _text(obj, key):
    if not isinstance(obj[key], str) or not obj[key]:
        raise ValueError(f"{key} must be a non-empty string")


def unit_femtoseconds(tick_unit):
    match = UNIT_RE.fullmatch(tick_unit) if isinstance(tick_unit, str) else None
    if not match:
        raise ValueError(f"unsupported tickUnit {tick_unit!r}")
    return int(match.group(1)) * UNIT_FS[match.group(2)]


def ticks_to_femtoseconds(tick, tick_unit):
    return _tick(tick, "tick") * unit_femtoseconds(tick_unit)


def convert_tick(tick, from_unit, to_unit):
    """Exact conversion; the result is a Fraction, never rounded."""
    return Fraction(ticks_to_femtoseconds(tick, from_unit), unit_femtoseconds(to_unit))


def check_ranges(ranges):
    """Half-open [start,end) ranges, sorted and non-overlapping. Ticks between them are dump gaps."""
    previous_end = None
    for item in ranges:
        _keys(item, {"start", "end"}, {"start", "end"}, "range")
        start, end = _tick(item["start"], "start"), _tick(item["end"], "end")
        if start >= end:
            raise ValueError("range must have start < end")
        if previous_end is not None and start < previous_end:
            raise ValueError("ranges must be sorted and non-overlapping")
        previous_end = end


def check_time_range(obj):
    """TimeRange is the half-open [start,end) shape used by coveredRanges."""
    check_ranges([obj])
    return obj


def gaps(ranges):
    check_ranges(ranges)
    return [{"start": a["end"], "end": b["start"]} for a, b in zip(ranges, ranges[1:]) if a["end"] < b["start"]]


def check_value(value):
    if not isinstance(value, dict) or value.get("kind") not in ("logic", "real"):
        raise ValueError("value.kind must be logic or real")
    if value["kind"] == "logic":
        _keys(value, {"kind", "bits"}, {"kind", "bits"}, "value")
        if not isinstance(value["bits"], str) or not re.fullmatch(r"[01XZxz]+", value["bits"]):
            raise ValueError("logic bits must be 0/1/X/Z")
    else:
        _keys(value, {"kind", "value"}, {"kind", "value"}, "value")
        if not isinstance(value["value"], str) or not value["value"]:
            raise ValueError("real value must be a non-empty string")
        try:
            Fraction(value["value"])
        except (ValueError, ZeroDivisionError):
            raise ValueError("real value must be an exact decimal or fraction string") from None


def check_artifact(obj):
    _keys(obj, ARTIFACT_KEYS, ARTIFACT_KEYS, "WaveArtifact")
    for key in ("artifactRef", "runId", "format", "signalTableRef"):
        _text(obj, key)
    unit_femtoseconds(obj["tickUnit"])
    if not isinstance(obj["sourceDigest"], str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", obj["sourceDigest"]):
        raise ValueError("sourceDigest must be sha256:<64 hex>")
    if not isinstance(obj["coveredRanges"], list):
        raise ValueError("coveredRanges must be an array")
    check_ranges(obj["coveredRanges"])
    return obj


def check_binding(obj):
    _keys(obj, BINDING_KEYS, BINDING_KEYS - {"aliasGroup", "rtlSignalRef"}, "SignalBinding")
    for key in ("waveSignalId", "instancePath", "aliasGroup", "rtlSignalRef"):
        if key in obj:
            _text(obj, key)
    declared = obj["declaredRange"]
    if declared is not None:
        _keys(declared, {"msb", "lsb"}, {"msb", "lsb"}, "declaredRange")
        if any(type(declared[k]) is not int for k in declared):
            raise ValueError("declaredRange msb/lsb must be integers")
    if obj["type"] not in ("logic", "real", "unknown"):
        raise ValueError("type must be logic, real or unknown")
    if obj["quality"] not in ("exact", "inferred", "unknown"):
        raise ValueError("quality must be exact, inferred or unknown")
    return obj


def check_sample_marker(obj):
    _keys(obj, MARKER_KEYS, MARKER_KEYS, "SampleMarker")
    for key in ("markerId", "snapshotId", "profile", "instancePath", "sourceAnchor"):
        _text(obj, key)
    _tick(obj["tick"], "tick")
    if not isinstance(obj["sourceDigest"], str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", obj["sourceDigest"]):
        raise ValueError("sourceDigest must be sha256:<64 hex>")
    if obj["origin"] not in MARKER_ORIGINS:
        raise ValueError("origin must be definition, candidate or execution")
    if obj["approval"] not in MARKER_APPROVALS:
        raise ValueError("approval must be approved, unapproved or unknown")
    return obj


def check_event(obj):
    _keys(obj, EVENT_KEYS, {"signalId", "tick", "value"}, "WaveEvent")
    _text(obj, "signalId")
    _tick(obj["tick"], "tick")
    check_value(obj["value"])
    if "region" in obj:
        _text(obj, "region")
    if "sequenceWithinTick" in obj:
        _tick(obj["sequenceWithinTick"], "sequenceWithinTick")
    return obj


def value_at(artifact, events, signal_id, tick):
    """Value of a signal at `tick`. Ticks in a dump gap, or whose latest value lies
    before the covering range, are unknown; gaps are never filled from earlier values."""
    _tick(tick, "tick")
    if artifact["format"] not in SUPPORTED_FORMATS:
        return {"state": "unknown", "reason": "unsupported-format"}
    covering = next((r for r in artifact["coveredRanges"] if r["start"] <= tick < r["end"]), None)
    if covering is None:
        return {"state": "unknown", "reason": "dump-gap"}
    candidates = [e for e in events if e["signalId"] == signal_id and e["tick"] <= tick]
    if not candidates:
        return {"state": "unknown", "reason": "no-prior-value"}
    last_tick = max(e["tick"] for e in candidates)
    # Adjacent ranges (end == next start) have no dump gap between them (see gaps()).
    chain_start = covering["start"]
    for r in reversed(artifact["coveredRanges"]):
        if r["end"] == chain_start:
            chain_start = r["start"]
    if last_tick < chain_start:
        return {"state": "unknown", "reason": "dump-gap"}
    if last_tick < covering["start"]:
        # docs/61 9.1 gives no rule for carrying a value across adjacent ranges.
        return {"state": "unknown", "reason": "unverified-carry"}
    latest = [e for e in candidates if e["tick"] == last_tick]
    if any(e["value"] != latest[0]["value"] for e in latest):
        # docs/61 9.1 gives no rule for ordering events within one tick except
        # sequenceWithinTick; without a complete, distinct sequence the value is not decided.
        sequences = [e.get("sequenceWithinTick") for e in latest]
        if None in sequences or len(set(sequences)) != len(sequences):
            return {"state": "unknown", "reason": "ambiguous-order"}
        latest = [max(latest, key=lambda e: e["sequenceWithinTick"])]
    return {"state": "known", "value": latest[0]["value"], "tick": last_tick}


def rtl_for_signal(bindings, wave_signal_id):
    """RTL ref of a wave signal, or None when unbound or the binding quality is unknown."""
    refs = {b["rtlSignalRef"] for b in bindings if b["waveSignalId"] == wave_signal_id
            and b.get("rtlSignalRef") and b["quality"] == "exact"}
    return next(iter(refs)) if len(refs) == 1 else None


def signals_for_rtl(bindings, rtl_ref):
    return [b["waveSignalId"] for b in bindings
            if b.get("rtlSignalRef") == rtl_ref and b["quality"] == "exact"]


def compare_expected(expected, artifact, events):
    """Per signal: match / mismatch / unknown. Expected lane values are never merged into
    measured data. X/Z, a width difference, or an unobserved tick is unknown, not a verdict."""
    result = {}
    for signal_id, want in expected.items():
        got = value_at(artifact, events, signal_id, want["tick"])
        if got["state"] != "known":
            result[signal_id] = {"state": "unknown", "reason": got["reason"]}
            continue
        value = got["value"]
        bits = value.get("bits") if value["kind"] == "logic" else None
        want_bits = want.get("bits")
        if not isinstance(want_bits, str) or not re.fullmatch(r"[01]+", want_bits):
            result[signal_id] = {"state": "unknown", "reason": "expected-not-binary"}
        elif bits is None or re.search(r"[xz]", bits, re.I):
            result[signal_id] = {"state": "unknown", "reason": "measured-not-binary"}
        elif len(bits) != len(want["bits"]):
            result[signal_id] = {"state": "unknown", "reason": "width-differs"}
        else:
            result[signal_id] = {"state": "match" if bits == want["bits"] else "mismatch"}
    return result


def schema():
    return json.loads(SCHEMA.read_text(encoding="utf-8"))
