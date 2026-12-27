"""EXT-142 candidate history classification. Does not change review records."""


def classify_reproposal(previous, proposal):
    if not isinstance(previous, dict) or not isinstance(proposal, dict):
        return "unknown"
    fields = ("id", "scope", "semanticDigest", "reason")
    if any(not isinstance(x.get(k), str) or not x[k].strip() for x in (previous, proposal) for k in fields):
        return "unknown"
    if previous.get("disposition") not in ("rejected", "deferred") or previous["scope"] != proposal["scope"]:
        return "unknown"
    if proposal["id"] == previous["id"]:
        return "history_conflict"
    if proposal["semanticDigest"] == previous["semanticDigest"]:
        return "repeat"
    if proposal.get("supersedesRef") != previous["id"] or not proposal.get("evidenceRefs"):
        return "needs_context"
    return "reproposal_pending_review"
