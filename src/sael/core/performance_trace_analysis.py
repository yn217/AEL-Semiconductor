"""Scoped transaction measurements for docs/48 §9.2 candidate analysis."""
from decimal import Decimal

from sael.core import performance_contract as perf


def event_seconds(event, clocks, timebase):
    """Convert an explicitly aligned timestamp to the requested timebase.

    Cycle timestamps require a clock frequency and an offset in the common
    timebase. Frequency alone does not establish alignment between domains.
    """
    if not isinstance(event, dict) or not timebase:
        return perf.unknown("event-timebase-unknown")
    if "seconds" in event:
        seconds = perf._num(event["seconds"])
        if event.get("timebase") != timebase or seconds is None:
            return perf.unknown("event-timebase-unknown")
        return dict(status="ok", seconds=str(seconds))
    domain = event.get("clockRef")
    if not isinstance(domain, str) or not domain:
        return perf.unknown("clock-alignment-unknown")
    clock = (clocks if isinstance(clocks, dict) else {}).get(domain) or {}
    if not isinstance(clock, dict):
        return perf.unknown("clock-alignment-unknown")
    offset = perf._num(clock.get("offsetSeconds"))
    if not domain or clock.get("timebase") != timebase or offset is None:
        return perf.unknown("clock-alignment-unknown")
    converted = perf.cycles_to_seconds(event.get("cycles"), domain, {domain: clock.get("frequencyHz")})
    if converted["status"] != "ok":
        return converted
    return dict(status="ok", seconds=str(Decimal(converted["seconds"]) + offset))


def analyze_transactions(transactions, window, clocks, *, profile, snapshot, basis, percentiles=(), method=None):
    """Analyze accepted payload and latency separately in an explicit [start,end) window.

    Window and transactions must name the same snapshot/profile. The caller
    supplies the boundary convention and incomplete policy. An incomplete
    transaction has no response before the window end.
    """
    if not isinstance(window, dict) or not profile or not snapshot:
        return perf.unknown("measurement-scope-unknown")
    if (window.get("profile"), window.get("snapshot")) != (profile, snapshot):
        return perf.unknown("measurement-scope-stale")
    if window.get("boundary") != "[start,end)" or window.get("includeIncomplete") not in ("include", "exclude"):
        return perf.unknown("window-policy-required")
    if window.get("warmupComplete") is not True:
        return perf.unknown("warmup-rule-undefined")
    start, end = perf._num(window.get("start")), perf._num(window.get("end"))
    timebase = window.get("timebase")
    if start is None or end is None or end <= start or not timebase:
        return perf.unknown("measurement-window-undefined")
    if not isinstance(basis, str) or basis not in perf.LATENCY_BASES:
        return perf.unknown("unknown-basis")
    seen, bits, samples, missing, excluded = set(), Decimal(0), [], [], []
    for transaction in transactions:
        if (not isinstance(transaction, dict) or not isinstance(transaction.get("id"), str)
                or not transaction["id"] or transaction["id"] in seen):
            return perf.unknown("transaction-identity-invalid")
        seen.add(transaction["id"])
        if (transaction.get("profile"), transaction.get("snapshot")) != (profile, snapshot):
            return perf.unknown("transaction-scope-stale")
        accepted = transaction.get("accepted")
        if type(accepted) is not bool:
            return perf.unknown("acceptance-unknown")
        if not accepted:
            excluded.append(transaction["id"])
            continue
        events = {}
        for name in ("request", "accept", "response"):
            if transaction.get(name) is not None:
                converted = event_seconds(transaction[name], clocks, timebase)
                if converted["status"] == "ok":
                    events[name] = Decimal(converted["seconds"])
                elif name == "response":
                    return perf.unknown("response-time-unknown")
        if "accept" not in events:
            return perf.unknown("accept-time-unknown")
        if "response" not in events and transaction.get("completed") is not False:
            return perf.unknown("completion-state-unknown")
        if "response" in events and transaction.get("completed") is False:
            return perf.unknown("completion-state-conflict")
        accept = events["accept"]
        if not start <= accept < end:
            excluded.append(transaction["id"])
            continue
        if ("request" in events and events["request"] > accept or
                "response" in events and events["response"] < accept):
            return perf.unknown("event-order-invalid")
        incomplete = "response" not in events or events["response"] >= end
        if incomplete and window["includeIncomplete"] == "exclude":
            excluded.append(transaction["id"])
            continue
        payload = perf._num(transaction.get("payloadBits"))
        if payload is None or payload < 0:
            return perf.unknown("payload-size-unknown")
        bits += payload
        measured = perf.latency(events, basis)
        if measured["status"] == "ok" and not incomplete:
            samples.append(measured["seconds"])
        else:
            missing.append(transaction["id"])
    summary = perf.latency_summary(samples, percentiles, method)
    return dict(status="ok", bandwidth=perf.bandwidth(bits, end - start), latency=summary,
                latencyBasis=basis, latencyUnjudged=missing, latencyComplete=not missing, excluded=excluded,
                acceptedPayloadBits=str(bits), snapshot=snapshot, profile=profile)
