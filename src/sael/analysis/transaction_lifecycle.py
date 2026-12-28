"""Transaction lifecycle ledger (docs/transaction-lifecycle-contract.md EXT-113, sec 2-4, 7). CANDIDATE: no schema/API/DB/GUI link.

Accept, abort (cancel), terminal completion and release are separate events. A transaction is keyed by the structured
tuple (instanceRef, channel, identityScope, epoch, acceptOrdinal); an external ID alone never merges histories. Ordering
comes only from an explicit integer 'order' within one key; input array order is never used (unknown instead).
"""
from collections import Counter

KINDS = ("request", "accept", "start", "allocate", "transfer", "complete", "response", "abort", "release", "reset")
ORIGINS = ("expected", "observed", "solver_candidate")
KEY_FIELDS = ("instanceRef", "channel", "identityScope", "epoch", "acceptOrdinal")
TERMINAL_KINDS = ("success", "aborted", "error")


def _text(v):
    return isinstance(v, str) and bool(v)


def _int(v):
    return type(v) is int and v >= 0


def check_event(event):
    if not isinstance(event, dict):
        return ["event_not_object"]
    codes = [f"{k}_missing" for k in ("id", "kind", "origin") if not _text(event.get(k))]
    if _text(event.get("kind")) and event["kind"] not in KINDS:
        codes.append("kind_unknown")
    if _text(event.get("origin")) and event["origin"] not in ORIGINS:
        codes.append("origin_unknown")
    key = event.get("key")
    if not isinstance(key, dict):
        codes.append("key_missing")
    else:
        for f in KEY_FIELDS:
            if f == "acceptOrdinal" and key.get(f) is None and event.get("kind") == "request":
                continue  # a request that was never accepted has no ordinal yet
            ok = _int(key.get(f)) if f in ("epoch", "acceptOrdinal") else _text(key.get(f))
            if not ok:
                codes.append(f"key.{f}_invalid")
    if "order" in event and not _int(event["order"]):
        codes.append("order_not_nonnegative_integer")
    if event.get("kind") in ("complete", "abort"):
        if event.get("terminalKind") not in TERMINAL_KINDS:
            codes.append("terminalKind_invalid")
        elif event["kind"] == "abort" and event["terminalKind"] != "aborted":
            codes.append("abort_terminalKind_not_aborted")
    elif "terminalKind" in event:
        codes.append("terminalKind_on_non_terminal")
    return codes


def key_tuple(event):
    return tuple(event["key"].get(f) for f in KEY_FIELDS)


def _finding(key, obligation, status, reason, refs):
    return dict(transactionKey=list(key), obligationRef=obligation, status=status, reason=reason, eventRefs=refs)


def _before(a, b):
    """True/False when both carry distinct orders; None (unknown) when missing or tied."""
    if "order" not in a or "order" not in b or a["order"] == b["order"]:
        return None
    return a["order"] < b["order"]


def evaluate_transaction(key, events):
    kinds = {}
    for e in events:
        kinds.setdefault(e["kind"], []).append(e)
    findings = []

    def ids(es):
        return [e["id"] for e in es]

    accepts = kinds.get("accept", [])
    terminals = kinds.get("complete", []) + kinds.get("abort", [])
    releases = kinds.get("release", [])
    others = [e for e in events if e["kind"] not in ("request", "accept", "reset")]
    if len(accepts) > 1:
        findings.append(_finding(key, "duplicate_accept", "fail", "accept_seen_more_than_once", ids(accepts)))
    if not accepts:
        if others:
            findings.append(_finding(key, "event_without_accept", "fail", "non_request_event_before_accept", ids(others)))
        state = "pre_accept"
    else:
        for e in others:
            b = _before(accepts[0], e)
            if b is False:
                findings.append(_finding(key, "event_before_accept", "fail", "event_ordered_before_accept", [e["id"]]))
            elif b is None:
                findings.append(_finding(key, "event_before_accept", "unknown", "order_missing_or_tied", [e["id"]]))
        state = "accepted"
    if len(terminals) > 1:
        findings.append(_finding(key, "duplicate_terminal", "fail", "more_than_one_terminal", ids(terminals)))
    terminal = terminals[0] if terminals else None
    if terminal and accepts:
        state = terminal["terminalKind"]
    if releases:
        if len(releases) > 1:
            findings.append(_finding(key, "duplicate_release", "fail", "more_than_one_release", ids(releases)))
        if terminal is None:
            findings.append(_finding(key, "release_before_terminal", "fail", "release_without_terminal", ids(releases)))
        else:
            b = _before(terminal, releases[0])
            if b is False:
                findings.append(_finding(key, "release_before_terminal", "fail", "release_ordered_before_terminal",
                                         [terminal["id"], releases[0]["id"]]))
            elif b is None:
                findings.append(_finding(key, "release_before_terminal", "unknown", "order_missing_or_tied",
                                         [terminal["id"], releases[0]["id"]]))
    if accepts and terminal is None:
        findings.append(_finding(key, "termination", "pending", "no_terminal_in_trace", ids(accepts)))
    elif terminal and not releases:
        findings.append(_finding(key, "release", "pending", "terminal_without_release_in_trace", [terminal["id"]]))
    return dict(transactionKey=list(key), state=state, accepted=bool(accepts), released=bool(releases),
                events=[e["id"] for e in sorted(events, key=lambda e: e.get("order", 1 << 60))],
                findings=findings)


def evaluate(events):
    """Group by structured key, evaluate each transaction separately, and check
    accepted = pending + success + aborted + error (docs sec 4). Invalid events are reported, not used."""
    id_counts = Counter(e["id"] for e in events if isinstance(e, dict) and _text(e.get("id")))
    invalid, groups, unaccepted = [], {}, []
    for e in events:
        codes = check_event(e)
        if isinstance(e, dict) and id_counts.get(e.get("id"), 0) > 1:
            codes.append("duplicate_event_id")
        if codes:
            invalid.append(dict(eventRef=e.get("id") if isinstance(e, dict) else None, codes=codes))
            continue
        k = key_tuple(e)
        if k[4] is None:
            unaccepted.append(k)
            k = k + (e["id"],)
        groups.setdefault(k, []).append(e)
    results = [evaluate_transaction(k, es) for k, es in sorted(groups.items(), key=lambda kv: repr(kv[0]))]
    ambiguous = {k for k, n in Counter(unaccepted).items() if n > 1}
    for r in results:
        if r["transactionKey"][4] is None and tuple(r["transactionKey"][:5]) in ambiguous:
            r["findings"].append(_finding(r["transactionKey"], "request_identity", "unknown",
                                          "unaccepted_request_identity_ambiguous", r["events"]))
    counts = dict(pending=0, success=0, aborted=0, error=0)
    for r in results:
        if r["accepted"]:
            counts["pending" if r["state"] == "accepted" else r["state"]] += 1
    counts["accepted"] = sum(1 for r in results if r["accepted"])
    counts["invariant"] = counts["accepted"] == sum(counts[k] for k in ("pending", "success", "aborted", "error"))
    return dict(transactions=results, counts=counts, invalidEvents=invalid)
