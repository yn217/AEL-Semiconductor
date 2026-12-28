"""EXT-113 candidate timeline view over the existing lifecycle ledger."""
from collections import Counter, defaultdict
from copy import deepcopy

from sael.combination.interaction_cases import lifecycle_markers
from sael.analysis import transaction_lifecycle as ledger

STAGES = {
    "request": "pre_accept", "accept": "accepted", "start": "holding",
    "allocate": "holding", "transfer": "holding", "response": "response",
    "complete": "terminal", "abort": "cancelled", "release": "released", "reset": "reset",
}


def timeline(events):
    """Return observed markers by origin and structured key without inferring links."""
    ids = Counter(e["id"] for e in events if isinstance(e, dict) and isinstance(e.get("id"), str))
    invalid, groups = [], defaultdict(list)
    for event in events:
        codes = ledger.check_event(event)
        if isinstance(event, dict) and isinstance(event.get("id"), str) and ids[event["id"]] > 1:
            codes.append("duplicate_event_id")
        if codes:
            invalid.append(dict(eventRef=event.get("id") if isinstance(event, dict) else None, codes=codes))
            continue
        key = ledger.key_tuple(event)
        if key[4] is None:
            key = key + (event["id"],)
        groups[(event["origin"], key)].append(event)

    transactions = []
    for (origin, key), group in sorted(groups.items(), key=lambda item: repr(item[0])):
        # Equal order values do not establish a sequence or a composition rule.
        orders = Counter(e["order"] for e in group if "order" in e)
        inputs = deepcopy(group)
        for event in inputs:
            if "order" in event and orders[event["order"]] > 1:
                del event["order"]
        result = lifecycle_markers(inputs)["transactions"][0]
        markers = []
        for event in sorted(group, key=lambda e: ("order" not in e, e.get("order", 0), e["id"])):
            order = event.get("order")
            markers.append(dict(eventId=event["id"], kind=event["kind"], stage=STAGES[event["kind"]],
                                terminalKind=event.get("terminalKind"), order=order,
                                orderKnown=order is not None and orders[order] == 1))
        ordered = all(m["orderKnown"] for m in markers)
        uncertain = (not ordered and len(markers) > 1) or any(
            f["status"] in ("fail", "unknown") for f in result["findings"])
        transactions.append(dict(origin=origin, transactionKey=list(key),
                                 state="unknown" if uncertain else result["state"],
                                 markers=markers, findings=result["findings"],
                                 orderComplete=ordered))
    return dict(transactions=transactions, invalidEvents=invalid, candidate=True, behaviorVerified=False)
