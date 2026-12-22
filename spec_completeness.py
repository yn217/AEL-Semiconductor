"""Spec completeness denominators (docs/83 7.1): CoverageScope and per-dimension counts.

Counts of different scopes are never merged. Missing evidence yields rate=None with a reason.
excludedCount is read as approved exclusions only (7.2: unapproved candidates stay in the denominator).
"""
import re
from fractions import Fraction

DIMENSIONS = ("source", "requirement", "condition", "operation", "interaction",
              "state/time", "configuration", "exception", "observation")
UNITS = {
    "source": ("chapter", "paragraph", "table_cell", "figure_caption", "footnote"),
    "requirement": ("leaf_requirement", "acceptance_criterion"),
    "condition": ("axis_partition", "case_output"),
    "operation": ("operation", "phase"),
    "interaction": ("relation", "resource", "transaction", "time_bounded_case"),
    "state/time": ("state_transition", "time_point", "delay_interval"),
    "configuration": ("profile", "legal_configuration"),
    "exception": ("reset", "error", "forbidden_stimulus"),
    "observation": ("checkpoint", "observation_checker"),
}
SCOPE_FIELDS = ("id", "snapshotId", "profileId", "catalogDigest", "partitionDigest",
                "ruleSetDigest", "bounds", "approvalState")
IDENTITY_FIELDS = tuple(f for f in SCOPE_FIELDS if f != "approvalState")
COUNT_FIELDS = ("enumeratedCount", "evaluatedCount", "reviewedCount", "excludedCount",
                "unknownCount", "blockedCount", "failedCount")
_DECIMAL = re.compile(r"0|[1-9][0-9]*")


def _count(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def make_dimension(src):
    if not isinstance(src, dict) or "expectedCount" not in src or set(src) - {"expectedCount", *COUNT_FIELDS}:
        raise ValueError("dimension needs expectedCount and only known count fields")
    expected = src["expectedCount"]
    if expected is not None and not (isinstance(expected, str) and _DECIMAL.fullmatch(expected)):
        raise ValueError("expectedCount must be a decimal string or null")
    row = {"expectedCount": expected}
    for name in COUNT_FIELDS:
        row[name] = _count(src.get(name, 0), name)
    if expected is not None:
        applicable = int(expected) - row["excludedCount"]
        if applicable < 0:
            raise ValueError("excludedCount exceeds expectedCount")
        for name in ("evaluatedCount", "reviewedCount"):
            if row[name] > applicable:
                raise ValueError(f"{name} exceeds applicable targets")
    return row


def make_scope(scope, dimensions):
    """Build a validated CoverageScope. Absent dimensions are kept as unprovided, never zero-filled."""
    if not isinstance(scope, dict) or set(scope) != set(SCOPE_FIELDS):
        raise ValueError("scope must have exactly " + ",".join(SCOPE_FIELDS))
    for field in SCOPE_FIELDS:
        if field == "bounds":
            if not isinstance(scope[field], dict):
                raise ValueError("bounds must be an object")
        elif not isinstance(scope[field], str) or not scope[field]:
            raise ValueError(f"{field} must be a non-empty string")
    unknown = set(dimensions) - set(DIMENSIONS)
    if unknown:
        raise ValueError("unknown dimension: " + ", ".join(sorted(unknown)))
    return {**scope, "dimensions": {d: make_dimension(v) for d, v in dimensions.items()}}


def _rate(numerator, denominator, reason_if_none):
    if denominator is None:
        return {"numerator": numerator, "denominator": None, "rate": None, "reason": reason_if_none}
    if denominator == 0:
        return {"numerator": numerator, "denominator": 0, "rate": None, "reason": "denominator is zero"}
    return {"numerator": numerator, "denominator": denominator,
            "rate": float(Fraction(numerator, denominator)), "reason": None}


def rates(scope, dimension):
    """Enumeration / evaluation / review rates. unknown, blocked and failed never count as evaluated."""
    row = scope["dimensions"].get(dimension)
    if row is None:
        reason = "dimension not provided"
        return {k: _rate(0, None, reason) for k in ("enumeration", "evaluation", "review")} | {
            "denominatorApproved": False}
    expected = None if row["expectedCount"] is None else int(row["expectedCount"])
    applicable = None if expected is None else expected - row["excludedCount"]
    reason = "expectedCount is unknown"
    return {"enumeration": _rate(row["enumeratedCount"], expected, reason),
            "evaluation": _rate(row["evaluatedCount"], applicable, reason),
            "review": _rate(row["reviewedCount"], applicable, reason),
            "denominatorApproved": scope["approvalState"] == "approved"}


def combine(scopes, dimension):
    """Sum a dimension's counts only across entries of one identical scope identity."""
    if dimension not in DIMENSIONS:
        raise ValueError("unknown dimension")
    if not scopes:
        raise ValueError("no scopes")
    first = scopes[0]
    for other in scopes[1:]:
        if any(other[f] != first[f] for f in IDENTITY_FIELDS):
            raise ValueError("refusing to combine counts from different scopes")
    rows = [s["dimensions"].get(dimension) for s in scopes]
    if any(r is None or r["expectedCount"] is None for r in rows):
        raise ValueError("cannot combine unknown or unprovided denominators")
    total = {k: sum(r[k] for r in rows) for k in COUNT_FIELDS}
    total["expectedCount"] = str(sum(int(r["expectedCount"]) for r in rows))
    return total
