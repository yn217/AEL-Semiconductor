"""Review a bounded page of §9.3 arbitration vectors without claiming coverage."""
from sael.analysis.arbitration_exploration import decision_vector_page
from sael.combination.decision_table import case_id
from sael.verification.coverage_report import map_arbitration_candidates_to_obligations


def review_vector_page(snapshot, profile, requester_count, pointers, *, table_id, start=0, size=100,
                       reviews=None, mapping=None, obligations=(), instance_id=None, requester_ids=None):
    """Attach explicit per-vector reviews and register outstanding rows in 33/09.

    Reviews and mappings refer to IDs on this page. A reviewed exclusion needs
    a basis and matching scope. Neither registration nor mapping is execution.
    """
    if not isinstance(table_id, str) or not table_id.strip():
        raise ValueError("Table ID is required")
    page = decision_vector_page(snapshot, profile, requester_count, pointers, start=start, size=size,
                                instance_id=instance_id, requester_ids=requester_ids)
    reviews, mapping = reviews or {}, mapping or {}
    ids = {row["id"] for row in page["rows"]}
    if not isinstance(reviews, dict) or not isinstance(mapping, dict) or (set(reviews) | set(mapping)) - ids:
        raise ValueError("Review or mapping names a vector outside this page")
    registered, registrations, counts = [], {}, dict.fromkeys(
        ("unexplored", "explored", "not_applicable", "unknown", "stale"), 0)
    for row in page["rows"]:
        review = reviews.get(row["id"])
        state, basis = "unexplored", None
        if review is not None:
            if not isinstance(review, dict) or review.get("state") not in counts:
                raise ValueError("Invalid vector review")
            state, basis = review["state"], review.get("basis")
            if (review.get("snapshotId"), review.get("profileId")) != (snapshot, profile):
                state = "stale"
            elif instance_id is not None and review.get("scopeDigest") != page["scopeDigest"]:
                state = "stale"
            elif state in ("explored", "not_applicable") and not (isinstance(basis, str) and basis.strip()):
                state = "unknown"
        row.update(state=state, basis=basis)
        counts[state] += 1
        if state in ("unexplored", "stale"):
            selection = dict(arbitrationVector=row["id"])
            rid = case_id(table_id, profile, selection)
            registrations[row["id"]] = rid
            registered.append(dict(id=rid, candidateId=row["id"], selections=selection,
                                   specificationState="unknown", candidateValue=None, verified=False,
                                   obligationRefs=[], traceRefs=[], evidenceRefs=[]))
    # Only outstanding vectors are registered. Mapping other rows is an error.
    links = map_arbitration_candidates_to_obligations(registrations, mapping, obligations, profile)
    return dict(page, counts=counts, registered=registered, registrations=registrations,
                obligationLinks=links, verified=False)
