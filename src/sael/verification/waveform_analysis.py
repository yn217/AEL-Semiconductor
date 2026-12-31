"""61章 9.3 時点評価: 証跡の情報範囲だけで値と対応を返す。根拠がなければ unknown。"""
from fractions import Fraction
import re

UNITS_FS = {"fs": 1, "ps": 10**3, "ns": 10**6, "us": 10**9, "ms": 10**12, "s": 10**15}
MODES = ("pre", "post", "region")


def unit_fs(tick_unit):
    """'1ns' / '1000 ps' 等を厳密なfs倍率(Fraction)にする。不正は ValueError。"""
    m = re.fullmatch(r"\s*(\d+)\s*(fs|ps|ns|us|ms|s)\s*", str(tick_unit))
    if not m or int(m.group(1)) == 0:
        raise ValueError(f"invalid tickUnit: {tick_unit!r}")
    return Fraction(int(m.group(1)) * UNITS_FS[m.group(2)])


def absolute_fs(tick, tick_unit):
    if isinstance(tick, bool) or not isinstance(tick, int) or tick < 0:
        raise ValueError(f"invalid tick: {tick!r}")
    return tick * unit_fs(tick_unit)


def convert_tick(tick, from_unit, to_unit):
    """絶対時刻が相手domainの整数tickに一致する場合のみ int、それ以外は None。"""
    value = absolute_fs(tick, from_unit) / unit_fs(to_unit)
    return int(value) if value.denominator == 1 else None


def unknown(reason, **extra):
    return {"status": "unknown", "reason": reason, "value": None, **extra}


def _in_ranges(tick, ranges):
    return any(a <= tick < b for a, b in ranges)


def _changes(events, signal):
    rows = [(i, e) for i, e in enumerate(events) if e["signalId"] == signal]
    rows.sort(key=lambda r: r[1]["tick"])
    return [e for _, e in rows]


def _last_value(events):
    """Resolve a single tick only when its final value is evidenced."""
    if not events:
        return False, None
    if all(e["value"] == events[0]["value"] for e in events):
        return True, events[0]["value"]
    seq = [e.get("sequenceWithinTick") for e in events]
    if any(type(n) is not int or n < 0 for n in seq) or len(set(seq)) != len(seq):
        return False, None
    return True, max(events, key=lambda e: e["sequenceWithinTick"])["value"]


def evaluate(events, signal, tick, *, mode, covered_ranges, region=None):
    """mode: pre=tickより前の既知値 / post=tickの全変化後 / region=指定regionのevent値。
    値(0/1/X/Z/ベクタ文字列等)は変換せずそのまま返す。"""
    if mode not in MODES:
        raise ValueError(f"invalid mode: {mode!r}")
    if type(tick) is not int or tick < 0:
        raise ValueError("tick must be a non-negative integer")
    _check_events(events)
    _check_ranges(covered_ranges)
    rows = _changes(events, signal)
    same = [e for e in rows if e["tick"] == tick]
    sequence = [e.get("sequenceWithinTick") for e in same]
    order_known = (len(same) <= 1 or all(type(n) is int and n >= 0 for n in sequence)
                   and len(set(sequence)) == len(sequence))
    if order_known and len(same) > 1:
        same.sort(key=lambda e: e["sequenceWithinTick"])
    ordered = [{"value": e["value"], "sequenceWithinTick": e.get("sequenceWithinTick"),
                "region": e.get("region")} for e in same]
    base = {"signalId": signal, "tick": tick, "mode": mode,
            "changesAtTick": ordered, "changeOrderEvidenced": order_known, "regionInferred": False}
    if mode == "region":
        if not region:
            return {**base, **unknown("region-not-specified")}
        if not _in_ranges(tick, covered_ranges):
            return {**base, **unknown("dump-gap")}
        hit = [e for e in same if e.get("region") == region]
        if not hit:
            return {**base, **unknown("region-not-evidenced")}
        known, value = _last_value(hit)
        if not known:
            return {**base, **unknown("ambiguous-order")}
        return {**base, "status": "known", "value": value, "region": region}
    if mode == "pre" and tick == 0:
        return {**base, **unknown("no-prior-observation")}
    ref = tick - 1 if mode == "pre" else tick
    if not _in_ranges(ref, covered_ranges):
        return {**base, **unknown("dump-gap")}
    limit = (lambda e: e["tick"] < tick) if mode == "pre" else (lambda e: e["tick"] <= tick)
    # 直前値は同じcovered range内に限る。dump gapを跨いで値を持ち越さない
    own = start = next(a for a, b in covered_ranges if a <= ref < b)
    for a, b in reversed(covered_ranges):
        if b == start:
            start = a
    prior = [e for e in rows if limit(e) and e["tick"] >= start]
    if not prior:
        return {**base, **unknown("uninitialized")}
    last_tick = prior[-1]["tick"]
    # docs/61 9.1 gives no rule for carrying a value across adjacent ranges.
    if last_tick < own:
        return {**base, **unknown("unverified-carry")}
    known, value = _last_value([e for e in prior if e["tick"] == last_tick])
    if not known:
        return {**base, **unknown("ambiguous-order")}
    return {**base, "status": "known", "value": value}


VERSION_KEYS = ("runId", "sourceDigest", "profile", "snapshot")


def correspond(tick, unit_a, unit_b, *, causal_links=(), source=None, target=None):
    """異domainは絶対時刻の厳密一致か、source/target の artifact 組と版に結び付いた因果リンクでのみ対応づける。"""
    if causal_links and (source is None or target is None):
        raise ValueError("causal links need the source and target artifacts")
    try:
        absolute = convert_tick(tick, unit_a, unit_b)
    except ValueError:
        return unknown("tick-unit-unknown")
    at_tick = [link for link in causal_links if link.get("from") == tick]
    if any(not _valid_link(link) for link in at_tick):
        return unknown("invalid-causal-link")
    links = [link for link in at_tick if _in_scope(link, source, target)]
    version = {k: source.get(k) for k in VERSION_KEYS} if source is not None else None
    if any(link["version"] != version for link in links):
        return unknown("causal-link-version-mismatch")
    if len({link["to"] for link in links}) > 1:
        return unknown("conflicting-causal-links")
    if links:
        link = links[0]
        if absolute is not None and absolute != link["to"]:
            return unknown("conflicting-correspondence")
        return {"status": "known", "tick": link["to"], "basis": "causal-link", "evidence": link["evidence"]}
    if absolute is None:
        return unknown("not-aligned-to-target-tick")
    return {"status": "known", "tick": absolute, "basis": "absolute-time"}


def _in_scope(link, source, target):
    return link.get("fromArtifact") == source.get("artifactRef") and link.get("toArtifact") == target.get("artifactRef")


def _valid_link(link):
    to, evidence = link.get("to"), link.get("evidence")
    return (type(to) is int and to >= 0 and isinstance(evidence, str) and bool(evidence)
            and isinstance(link.get("fromArtifact"), str) and isinstance(link.get("toArtifact"), str)
            and isinstance(link.get("version"), dict))


def _check_ranges(ranges):
    previous = None
    for start, end in ranges:
        if type(start) is not int or type(end) is not int or not 0 <= start < end \
                or (previous is not None and start < previous):
            raise ValueError("covered ranges must be sorted, non-overlapping [start,end) integers")
        previous = end


def _check_events(events):
    for e in events:
        if not isinstance(e, dict) or not isinstance(e.get("signalId"), str) or type(e.get("tick")) is not int \
                or e["tick"] < 0 or e.get("value") is None:
            raise ValueError("invalid WaveEvent")


EDGES = ("rise", "fall")


def verify_clock_edge(events, clock_signal, edge_tick, edge, clock_ranges):
    """edge_tick に clock の指定方向の変化が証跡にあるときだけ known。
    同tick複数変化・0/1以外の値・変化なし・向き不一致・dump gapは unknown。"""
    if edge not in EDGES:
        raise ValueError(f"invalid edge: {edge!r}")
    pre = evaluate(events, clock_signal, edge_tick, mode="pre", covered_ranges=clock_ranges)
    if pre["status"] != "known":
        return unknown("clock-" + pre["reason"], signalId=clock_signal)
    post = evaluate(events, clock_signal, edge_tick, mode="post", covered_ranges=clock_ranges)
    if post["status"] != "known":
        return unknown("clock-" + post["reason"], signalId=clock_signal)
    changes = post["changesAtTick"]
    if not changes:
        return unknown("no-clock-edge", signalId=clock_signal)
    if len(changes) > 1:
        return unknown("ambiguous-clock-edge", signalId=clock_signal)
    before, after = pre["value"], post["value"]
    if before not in ("0", "1") or after not in ("0", "1"):
        return unknown("clock-value-not-binary", signalId=clock_signal)
    if before == after:
        return unknown("no-clock-edge", signalId=clock_signal)
    if (before, after) != (("0", "1") if edge == "rise" else ("1", "0")):
        return unknown("clock-edge-direction-mismatch", signalId=clock_signal)
    return {"status": "known", "value": None, "signalId": clock_signal, "edge": edge}


def evaluate_at_edge(events, clock_artifact, data_artifact, signal, edge_tick, *,
                     mode, covered_ranges, clock_signal, edge, clock_ranges=None,
                     region=None, causal_links=(), clock_events=None):
    """clock edge に対する data の sample/post。run/digestが異なる証跡は混用せず unknown。
    edge_tick に clock の edge(rise/fall) が実在しなければ unknown。"""
    if clock_artifact["runId"] != data_artifact["runId"] or \
            clock_artifact["sourceDigest"] != data_artifact["sourceDigest"] or \
            any(clock_artifact.get(k) != data_artifact.get(k) for k in ("profile", "snapshot")):
        return unknown("artifact-mismatch", signalId=signal)
    # Separate streams may reuse signal names and have different tick units.
    checked = verify_clock_edge(events if clock_events is None else clock_events, clock_signal, edge_tick, edge,
                                covered_ranges if clock_ranges is None else clock_ranges)
    if checked["status"] != "known":
        return checked
    mapped = correspond(edge_tick, clock_artifact["tickUnit"], data_artifact["tickUnit"],
                        causal_links=causal_links, source=clock_artifact, target=data_artifact)
    if mapped["status"] != "known":
        return {**mapped, "signalId": signal}
    out = evaluate(events, signal, mapped["tick"], mode=mode,
                   covered_ranges=covered_ranges, region=region)
    return {**out, "edgeTick": edge_tick, "correspondence": mapped["basis"]}
