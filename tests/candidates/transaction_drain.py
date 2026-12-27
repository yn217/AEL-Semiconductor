"""EXT-135 candidate: scoped drain view of explicit transaction ledger events."""
import transaction_lifecycle as ledger


def drain_view(events, *, window_closed, drain_required):
    result = ledger.evaluate(events)
    pending, aborted, unreleased = [], [], []
    for tx in result["transactions"]:
        if not tx["accepted"]:
            continue
        key = tx["transactionKey"]
        if tx["state"] == "accepted":
            pending.append(key)
        elif tx["state"] == "aborted":
            aborted.append(key)
        if tx["state"] in ("success", "error", "aborted") and not tx["released"]:
            unreleased.append(key)
    findings = [f for tx in result["transactions"] for f in tx["findings"]]
    if any(f["status"] == "fail" for f in findings):
        status = "fail"
    elif result["invalidEvents"] or not result["counts"]["invariant"] or any(f["status"] == "unknown" for f in findings):
        status = "unknown"
    elif not drain_required:
        status = "not_applicable"
    elif pending or unreleased:
        status = "fail" if window_closed else "pending"
    elif not window_closed:
        status = "pending"
    elif aborted:
        status = "aborted"
    else:
        status = "quiescent_scoped"
    return dict(status=status, pending=pending, aborted=aborted, unreleased=unreleased,
                candidate=True, behaviorVerified=False)
