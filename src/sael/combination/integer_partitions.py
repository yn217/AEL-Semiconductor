"""Deterministic integer partition proposals (docs/condition-partition-exploration-contract §2).

Only comparisons against integer constants are supported. A partition proves
coverage of the supplied interval, not correctness of the supplied specification.
"""
import hashlib
import json
import re

VERSION = "integer-cuts-1"
OPS = ("<", "<=", ">", ">=", "==", "!=")


def integer(text):
    if not isinstance(text, str) or not re.fullmatch(r"-?(0|[1-9][0-9]{0,255})", text) or text == "-0":
        raise ValueError("Expected a canonical decimal integer (up to 256 digits)")
    return int(text)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


class UnsupportedInput(ValueError):
    pass


def propose_contract(**kwargs):
    try:
        return propose(**kwargs)
    except UnsupportedInput as exc:
        return dict(version=VERSION, status="unknown", reason=str(exc), partitions=[],
                    intervalCoverage="not_computed")


def propose(*, axis, lower, upper, comparisons, boundaries, context):
    if not isinstance(axis, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,99}", axis):
        raise ValueError("Invalid axis")
    lo, hi = integer(lower), integer(upper)
    if lo > hi or not isinstance(comparisons, list) or not isinstance(boundaries, list):
        raise ValueError("Invalid domain or cuts")
    if len(comparisons) > 256 or len(boundaries) > 256:
        raise ValueError("Too many cuts")
    cuts = {lo, hi + 1}
    for item in comparisons:
        if not isinstance(item, dict) or set(item) != {"operator", "constant"} or item["operator"] not in OPS:
            raise UnsupportedInput("Unsupported comparison")
        try:
            value = integer(item["constant"])
        except ValueError:
            raise UnsupportedInput("Non-integer constant (arithmetic, X/Z or cast) needs typed analysis")
        if item["operator"] in ("<", ">="):
            cuts.add(value)
        elif item["operator"] in ("<=", ">"):
            cuts.add(value + 1)
        else:
            cuts.update((value, value + 1))
    for boundary in boundaries:
        value = integer(boundary)
        cuts.update((value, value + 1))
    for endpoint in (lo, lo + 1, hi - 1, hi):
        if lo <= endpoint <= hi:
            cuts.update((endpoint, endpoint + 1))
    cuts = sorted(c for c in cuts if lo <= c <= hi + 1)
    scope = digest(dict(version=VERSION, axis=axis, lower=lower, upper=upper,
                        comparisons=comparisons, boundaries=boundaries, context=context))
    parts = []
    for a, b in zip(cuts, cuts[1:]):
        parts.append(dict(id="PART-" + digest([scope, str(a), str(b - 1)])[:24],
                          lower=str(a), upper=str(b - 1),
                          predicate=f"{a} <= {axis} <= {b - 1}",
                          representatives=list(dict.fromkeys((str(a), str(b - 1))))))
    # Sorted adjacent closed intervals cover the entire declared domain.
    assert parts and int(parts[0]["lower"]) == lo and int(parts[-1]["upper"]) == hi
    assert all(int(a["upper"]) + 1 == int(b["lower"]) for a, b in zip(parts, parts[1:]))
    return dict(version=VERSION, scopeDigest=scope, axis=axis, lower=lower, upper=upper,
                domainPredicate=f"{lower} <= {axis} <= {upper}",
                partitions=parts, domainSize=str(hi - lo + 1), status="draft",
                intervalCoverage="complete_for_declared_integer_domain")


def diagnose(lower, upper, partitions):
    lo, hi = integer(lower), integer(upper)
    found = []
    spans = []
    for part in partitions:
        a, b = integer(part["lower"]), integer(part["upper"])
        if a > b:
            found.append(dict(kind="empty", lower=part["lower"], upper=part["upper"]))
        elif a < lo or b > hi:
            found.append(dict(kind="outside", lower=part["lower"], upper=part["upper"]))
        else:
            spans.append((a, b))
    cursor = lo
    for a, b in sorted(spans):
        if a < cursor:
            found.append(dict(kind="overlap", lower=str(a), upper=str(min(b, cursor - 1))))
        elif a > cursor:
            found.append(dict(kind="gap", lower=str(cursor), upper=str(a - 1)))
        cursor = max(cursor, b + 1)
    if cursor <= hi:
        found.append(dict(kind="gap", lower=str(cursor), upper=str(hi)))
    return found


def preview(model, body):
    from plan_assessments import _key
    required = {"snapshotId", "requirementId", "acceptanceId", "viewpoint", "sourceAnchorRefs",
                "axis", "lower", "upper", "comparisons", "boundaries"}
    if set(body) != required or body["snapshotId"] != model.snapshot_id:
        raise ValueError("Invalid or stale partition context")
    _key(model, body["requirementId"], body["acceptanceId"], body["viewpoint"])
    refs = body["sourceAnchorRefs"]
    # Only this requirement's anchors can be selected. Avoid copying the
    # snapshot-wide resolved set for every axis and every exploration page.
    allowed = {anchor for anchor in model.records[body["requirementId"]]["sourceAnchors"] if anchor in model.resolved}
    if (not isinstance(refs, list) or not refs or any(not isinstance(r, str) or r not in allowed for r in refs)
            or len(set(refs)) != len(refs)):
        raise ValueError("Resolved requirement anchors are required")
    context = {key: body[key] for key in ("snapshotId", "requirementId", "acceptanceId", "viewpoint")}
    context.update(profileId=model.profile, sourceAnchorRefs=sorted(refs))
    return propose(axis=body["axis"], lower=body["lower"], upper=body["upper"],
                   comparisons=body["comparisons"], boundaries=body["boundaries"], context=context)
