"""Functional-coverage bin -> obligation mapping rules (docs/57 9.3).

A bin hit only observes a stimulus condition; it never proves expected-value
correctness. Links count only when approved for the same profile and definition
digest. Unobserved is never unreachable. Missing required combinations are
plan-gap candidates, not confirmed gaps. Insufficient grounds yield "unknown".
"""


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool)


def observation(bin_def, measurement):
    """Observation of one bin; never returns 'unreachable'."""
    if bin_def is None:
        return "undefined"
    if bin_def.get("kind", "normal") != "normal":
        return "excluded"
    if measurement is None:
        return "unmeasured"
    status = measurement.get("status")
    if status in {"not_collected", "unsupported"}:
        return status
    if status != "measured":
        return "unknown"
    hits = measurement.get("hitCount")
    at_least = bin_def.get("atLeast", 1)
    if not _is_count(hits) or hits < 0 or not _is_count(at_least) or at_least < 1:
        return "unknown"
    return "hit" if hits >= at_least else "zero"


def link_state(link, review, *, profile, definition_digest):
    """'approved' only for an approved review matching profile and digest."""
    if review is None or review.get("decision") != "approved":
        return "unapproved"
    if link.get("profileId") != profile or link.get("definitionDigest") != definition_digest:
        return "stale"
    return "approved"


def map_obligations(links, bins, measurements, reviews, *, profile, definition_digest):
    """Per-obligation result. 'stimulusObserved' is never a verification verdict."""
    bins_by_id = {b["id"]: b for b in bins}
    meas = {m["binRef"]: m for m in measurements
            if m.get("definitionDigest", definition_digest) == definition_digest}
    out = {}
    for link in links:
        state = link_state(link, reviews.get(link["id"]), profile=profile,
                           definition_digest=definition_digest)
        obs = observation(bins_by_id.get(link["binRef"]), meas.get(link["binRef"]))
        row = out.setdefault(link["obligationId"], dict(
            obligationId=link["obligationId"], bins=[], stimulusObserved="unknown",
            verified=False, expectedValueEvidence="not_established"))
        row["bins"].append(dict(binRef=link["binRef"], linkState=state, observation=obs))
    for row in out.values():
        counted = [b["observation"] for b in row["bins"] if b["linkState"] == "approved"]
        if counted and all(o == "hit" for o in counted):
            row["stimulusObserved"] = "observed"
        elif counted and all(o == "zero" for o in counted):
            row["stimulusObserved"] = "unobserved"
        else:
            row["stimulusObserved"] = "unknown"
    return out


def plan_gap_candidates(required, definition_bin_ids):
    """Required combinations absent from the covergroup -> candidates (not confirmed).

    definition_bin_ids=None means the definition is unavailable -> unknown.
    """
    out = []
    for req in required:
        if definition_bin_ids is None:
            state = "unknown"
        elif req["binId"] in definition_bin_ids:
            continue
        else:
            state = "plan_gap_candidate"
        out.append(dict(obligationId=req["obligationId"], binId=req["binId"], state=state,
                        approved=False))
    return out
