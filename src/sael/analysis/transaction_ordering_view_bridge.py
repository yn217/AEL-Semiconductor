"""Project the §9.2 ordering analysis into the existing view payload."""
from . import transaction_ordering


def analyze_ordering_view(contract, events, *, observation_complete=False):
    """Adapt the view's event vocabulary, then use the single §9.2 judge.

    The original event labels and sequence values are retained for display.
    No absent ordering, reset, retry or boundary rule is supplied by the adapter.
    """
    events = list(events)
    rules = []
    for rule in contract.get("orderingRules") or []:
        if not isinstance(rule, dict):
            raise ValueError("Invalid ordering rule")
        scope = {"same-id": "same_id", "different-id": "different_id",
                 "same_id": "same_id", "different_id": "different_id"}.get(rule.get("scope"))
        relation = {"in-order": "in_order", "in_order": "in_order", "free": "free"}.get(rule.get("relation"))
        if scope:
            # An omitted or non-empty exceptions list cannot establish a rule.
            exceptions = rule.get("exceptions")
            rules.append(dict(rule, scope=scope, relation=relation or "free",
                              exceptions=exceptions if relation and exceptions == [] else ["unknown"]))
    accept = contract.get("acceptEvent") or "accept"
    done = contract.get("responseEvent") or contract.get("completionEvent") or "complete"
    if accept == done or accept == "reset" or done == "reset":
        raise ValueError("Event names must be distinct")
    normalized, timeline, extra = [], {}, []
    last_seq = -1
    for ev in events:
        if not isinstance(ev, dict) or type(ev.get("seq")) is not int or ev["seq"] < 0:
            raise ValueError("Nonnegative integer event sequence required")
        if ev["seq"] < last_seq:
            raise ValueError("Event sequences must be non-decreasing")
        last_seq = ev["seq"]
        kind, tid = ev.get("kind"), ev.get("id")
        if tid is not None and not isinstance(tid, str):
            raise ValueError("Event id must be a string")
        timeline.setdefault(tid, []).append(dict(seq=ev["seq"], kind=kind))
        canonical = ("accept" if kind == accept else "complete" if kind == done or
                     (done == "complete" and kind == "response") else kind if kind in ("reset", "abort") else None)
        if canonical is None:
            extra.append(dict(kind="unknown", seq=ev["seq"], id=tid, reason="unrecognized event kind"))
            continue
        normalized.append(dict(ev, kind=canonical, time=ev["seq"]))
    measure = contract.get("outstandingMeasure") or {
        "complete-first": "settled", "accept-first": "accept_first"}.get(contract.get("simultaneousRule"))
    canonical_contract = dict(contract, acceptEvent="accept", responseEvent="complete", orderingRules=rules,
                              outstandingMeasure=measure if measure in ("settled", "accept_first") else None,
                              snapshotId=contract.get("snapshot"), profileId=contract.get("profile"))
    result = transaction_ordering.analyze_ordering(canonical_contract, normalized, observation_complete)
    by_key = {i["transactionKey"]: i for i in result["instances"]}
    def view_key(key):
        inst = by_key.get(key)
        return "%s#%d.%d" % (inst["id"], inst["epoch"], inst["acceptSequence"]) if inst else key
    findings = list(extra)
    for finding in result["findings"]:
        code, status = finding["code"], finding["status"]
        if status == "legal" and code not in ("different_id_reorder", "same_id_reorder"):
            continue
        kind = "unknown" if status == "unknown" else {
            "outstanding_limit_exceeded": "outstanding-exceeded",
            "different_id_reorder": "different-id-order-legal" if status == "legal" else "different-id-order-violation",
            "same_id_reorder": "same-id-order-legal" if status == "legal" else "same-id-order-violation",
            "same_id_order_violation": "same-id-order-violation",
        }.get(code, code.replace("_", "-"))
        inst = by_key.get(finding.get("transactionKey"), {})
        findings.append(dict(finding, kind=kind, seq=finding.get("time"), id=finding.get("id", inst.get("id")),
                             reason=finding.get("reason", code.replace("_", " "))))
    outstanding = [dict(seq=s["time"], count=s["acceptFirst"] if measure == "accept_first" else s["settled"],
                        known=not s["simultaneous"] or measure in ("settled", "accept_first"))
                   for s in result["outstanding"]]
    for sample in outstanding:
        if not sample["known"]:
            findings.append(dict(kind="unknown", seq=sample["seq"], id=None,
                                 reason="simultaneous outstanding measurement is unspecified"))
    return dict(snapshot=contract.get("snapshot"), profile=contract.get("profile"), timeline=timeline,
                instances=[dict(i, transactionKey=view_key(i["transactionKey"])) for i in result["instances"]],
                outstandingSet=[view_key(i["transactionKey"]) for i in result["instances"] if i["status"] == "outstanding"],
                outstanding=outstanding, findings=findings, orderingAnalysis=result, behaviorVerified=False)
