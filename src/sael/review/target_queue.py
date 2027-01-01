"""Bounded review queue for non-trace records in a pinned model."""
from sael.review import reviews

KINDS = ("Requirement", "VerificationObligation", "Waiver")
STATES = ("proposed", "reproposed", "deferred", "stale", "approved", "rejected", "invalid", "all")


def review_target(model, key):
    row = model.records.get(key)
    if not row or row.get("kind") not in KINDS:
        raise KeyError(key)
    return dict(row, **reviews.describe(model, row), targetDigest=model.target_digest(key))


def review_target_page(model, query="", state="proposed", kind="all", start=0, size=20):
    if (len(query) > 128 or state not in STATES or kind not in (*KINDS, "all")
            or not 0 <= start <= 10**9 or not 1 <= size <= 100):
        raise ValueError("Invalid review target page")
    # A model is snapshot-pinned. Cache its compact index, not full source records.
    index = getattr(model, "_nontrace_review_queue", None)
    if index is None:
        index = []
        for key, row in sorted(model.records.items()):
            if (row.get("kind") not in KINDS or model.profile not in row.get("scope", [model.profile])
                    or row.get("profileId", model.profile) != model.profile):
                continue
            state_value = reviews.describe(model, row, include_digest=False)["reviewState"]
            index.append((key, row["kind"], state_value, " ".join(str(row.get(k, "")) for k in
                          ("id", "title", "owner", "statement", "requirementId")).casefold()))
        model._nontrace_review_queue = index
    needle = query.casefold()
    matches = [(key, k, s) for key, k, s, text in index
               if (kind == "all" or kind == k) and (state == "all" or state == s) and needle in text]
    return dict(total=len(matches), start=start, items=[dict(id=key, kind=k, reviewState=s,
                title=model.records[key].get("title", key), owner=model.records[key].get("owner"),
                revision=model.records[key].get("revision")) for key, k, s in matches[start:start+size]])
