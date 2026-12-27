"""Paged Cartesian exploration of explicitly selected approved integer partitions."""
import re

from exploration_plan import mixed_radix, product_count
from integer_partitions import digest
from partition_drafts import approved


def page(model, body):
    if set(body) != {"snapshotId", "requirementId", "acceptanceId", "viewpoint", "scopeDigests", "start", "limit"}:
        raise ValueError("Invalid exploration request")
    if body["snapshotId"] != model.snapshot_id:
        raise ValueError("Snapshot changed")
    start, limit = body["start"], body["limit"]
    if (not isinstance(start, str) or not re.fullmatch(r"0|[1-9][0-9]{0,255}", start)
            or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError("Invalid page")
    axes = approved(model, body["requirementId"], body["acceptanceId"], body["viewpoint"], body["scopeDigests"])
    sizes = [len(axis["partitions"]) for axis in axes]
    total = product_count(sizes)
    offset = int(start)
    if offset > total:
        raise ValueError("Page outside declared scope")
    scope = digest([model.snapshot_id, model.profile, body["requirementId"], body["acceptanceId"],
                    body["viewpoint"], body["scopeDigests"]])
    end = min(total, offset + limit)
    rows = []
    for ordinal in range(offset, end):
        indexes = mixed_radix(ordinal, sizes)
        rows.append(dict(ordinal=str(ordinal), selections=[
            dict(axis=axis["axis"], **axis["partitions"][index]) for axis, index in zip(axes, indexes)]))
    return dict(scopeDigest=scope, total=str(total), start=start, next=str(end) if end < total else None,
                rows=rows, status="enumerated_intervals_only")
