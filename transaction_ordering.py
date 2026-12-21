"""Core analysis of transaction identity/ordering rules (docs/51 section 9.2, proposal stage).

Judgements are structural over a supplied event list. Findings are 'violation',
'legal' or 'unknown'; anything the contract does not state is 'unknown' and never
guessed. This does not establish behavioral correctness of an RTL or a testbench.
"""

_RANK = {"reset": 0, "accept": 1, "complete": 2}
_RELATIONS = {"in_order", "free"}
_RESET_RULES = {"flush", "retain", "resend"}
_RETRY_RULES = {"same_identity", "new_identity"}
_MEASURES = {"settled", "accept_first"}


def _rule(contract, scope):
    for rule in contract.get("orderingRules") or []:
        if rule.get("scope") == scope:
            if rule.get("relation") not in _RELATIONS:
                raise ValueError("Invalid ordering relation")
            return rule
    return None


def _validate(contract, events):
    for key in ("acceptEvent",):
        if not isinstance(contract.get(key), str):
            raise ValueError("Contract requires " + key)
    if not isinstance(contract.get("responseEvent") or contract.get("completionEvent"), str):
        raise ValueError("Contract requires completionEvent or responseEvent")
    for key, allowed in (("resetRule", _RESET_RULES), ("retryRule", _RETRY_RULES),
                         ("outstandingMeasure", _MEASURES)):
        if contract.get(key) is not None and contract[key] not in allowed:
            raise ValueError("Invalid " + key)
    limit = contract.get("outstandingLimit")
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("Invalid outstandingLimit")
    last = -1
    for event in events:
        if not isinstance(event.get("kind"), str):
            raise ValueError("Event kind required")
        if type(event.get("time")) is not int or event["time"] < last:
            raise ValueError("Event times must be non-negative and non-decreasing")
        last = event["time"]
        if event["kind"] != "reset" and not isinstance(event.get("id"), str):
            raise ValueError("Event id required")


def analyze_ordering(contract, events, observation_complete=False):
    """Return instances, findings and outstanding samples; the Core is the only judge."""
    _validate(contract, events)
    accept_kind = contract["acceptEvent"]
    done_kind = contract.get("responseEvent") or contract["completionEvent"]
    kinds = {accept_kind: "accept", done_kind: "complete", "reset": "reset"}
    seq = [(e["time"], _RANK[kinds[e["kind"]]], i, e) for i, e in enumerate(events) if e["kind"] in kinds]
    seq.sort(key=lambda t: t[:3])
    reset_rule, retry_rule = contract.get("resetRule"), contract.get("retryRule")
    same_rule, diff_rule = _rule(contract, "same_id"), _rule(contract, "different_id")
    findings, instances, samples = [], [], []
    outstanding, limbo, unresolved_retry = [], [], set()
    epoch = accept_seq = 0

    def find(code, status, **extra):
        findings.append(dict(code=code, status=status, **extra))

    def rule_status(rule, violating):
        if rule is None:
            return "unknown"
        if rule.get("exceptions"):
            return "unknown"
        return "violation" if rule["relation"] == "in_order" else "legal"

    times = sorted({t for t, _, _, _ in seq})
    for time in times:
        step = [(k, e) for t, k, _, e in seq if t == time]
        if any(k == 0 for k, _ in step) and any(k != 0 for k, _ in step):
            find("simultaneous_reset_boundary", "unknown", time=time)
        accept_first = None
        for rank, e in step:
            if rank == 0:
                epoch += 1
                moved = outstanding if reset_rule != "retain" else []
                for inst in moved:
                    inst["status"] = {"flush": "flushed", "resend": "pending_resend"}.get(reset_rule, "reset_unspecified")
                limbo.extend(moved)
                find("reset", "legal" if reset_rule else "unknown", time=time, epoch=epoch,
                     resetRule=reset_rule, affected=[i["transactionKey"] for i in outstanding])
                if reset_rule != "retain":
                    outstanding = []
            elif rank == 1:
                retry = bool(e.get("retry"))
                if retry and retry_rule == "same_identity":
                    match = [i for i in outstanding if i["id"] == e["id"]]
                    if match:
                        match[-1]["attempts"] += 1
                        match[-1]["events"].append(e)
                        find("retry", "legal", time=time, transactionKey=match[-1]["transactionKey"])
                    else:
                        unresolved_retry.add(e["id"])
                        find("retry_without_original", "unknown", time=time, id=e["id"])
                    continue
                if retry and retry_rule is None:
                    unresolved_retry.add(e["id"])
                    find("retry_identity_unspecified", "unknown", time=time, id=e["id"])
                    continue
                accept_seq += 1
                inst = dict(transactionKey="%s#%d#%d" % (e["id"], epoch, accept_seq), id=e["id"], epoch=epoch,
                            acceptSequence=accept_seq, events=[e], status="outstanding", attempts=1)
                instances.append(inst)
                outstanding.append(inst)
                if retry:
                    find("retry", "legal", time=time, transactionKey=inst["transactionKey"], identity="new")
            else:
                if accept_first is None:
                    accept_first = len(outstanding)
                _complete(e, time, outstanding, limbo, instances, unresolved_retry, reset_rule,
                          same_rule, diff_rule, find, rule_status)
        if accept_first is None:
            accept_first = len(outstanding)
        samples.append(dict(time=time, settled=len(outstanding), acceptFirst=accept_first))

    _check_limit(contract, samples, find)
    for inst in outstanding:
        find("missing_response", "violation" if observation_complete else "unknown",
             transactionKey=inst["transactionKey"], observationComplete=observation_complete)
    for inst in limbo:
        if inst["status"] == "pending_resend":
            find("resend_not_tracked", "unknown", transactionKey=inst["transactionKey"])
        elif inst["status"] == "reset_unspecified":
            find("reset_rule_unspecified", "unknown", transactionKey=inst["transactionKey"])
    return dict(instances=instances, findings=findings, outstanding=samples, behaviorVerified=False)


def _complete(e, time, outstanding, limbo, instances, unresolved_retry, reset_rule,
              same_rule, diff_rule, find, rule_status):
    ident, ref = e["id"], e.get("acceptSequence")
    same = [i for i in outstanding if i["id"] == ident]
    if ref is not None:
        target = next((i for i in same if i["acceptSequence"] == ref), None)
    else:
        target = same[0] if same else None
    if target is None:
        gone = [i for i in limbo if i["id"] == ident and i["status"] in
                ("flushed", "pending_resend", "reset_unspecified")
                and (ref is None or i["acceptSequence"] == ref)]
        if gone:
            inst = gone[0]
            status = "violation" if inst["status"] == "flushed" else "unknown"
            code = "stale_response_after_flush" if inst["status"] == "flushed" else "response_after_reset_unspecified"
            find(code, status, time=time, transactionKey=inst["transactionKey"])
            inst["status"] = "late_response"
        elif ident in unresolved_retry:
            find("response_for_unresolved_retry", "unknown", time=time, id=ident)
        elif any(i["id"] == ident and i["status"] in ("completed", "late_response")
                 and (ref is None or i["acceptSequence"] == ref) for i in instances):
            find("duplicate_response", "violation", time=time, id=ident)
        else:
            find("extra_response", "violation", time=time, id=ident)
        return
    older = [i for i in outstanding if i["acceptSequence"] < target["acceptSequence"]]
    if ref is None and len(same) > 1:
        find("same_id_order_unobservable", "unknown", time=time, id=ident)
    for other in older:
        if other["id"] == ident:
            find("same_id_order_violation" if rule_status(same_rule, True) == "violation" else "same_id_reorder",
                 rule_status(same_rule, True), time=time, transactionKey=target["transactionKey"],
                 overtook=other["transactionKey"])
        else:
            find("different_id_reorder", rule_status(diff_rule, True), time=time,
                 transactionKey=target["transactionKey"], overtook=other["transactionKey"])
    target["events"].append(e)
    target["status"] = "completed"
    outstanding.remove(target)


def _check_limit(contract, samples, find):
    limit, measure = contract.get("outstandingLimit"), contract.get("outstandingMeasure")
    if limit is None:
        return
    for s in samples:
        if s["settled"] > limit:
            find("outstanding_limit_exceeded", "violation", time=s["time"], count=s["settled"])
        elif s["acceptFirst"] > limit:
            status = {"accept_first": "violation", "settled": "legal"}.get(measure, "unknown")
            find("outstanding_boundary_" + ("exceeded" if status == "violation" else "simultaneous"),
                 status, time=s["time"], settled=s["settled"], acceptFirst=s["acceptFirst"])
