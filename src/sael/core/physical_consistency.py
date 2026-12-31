"""Scoped physical measurement comparisons. No EDA commands are executed."""
from decimal import Decimal
from .eda_report import UNITS, number

VERSIONS = ("netlistDigest", "constraintDigest", "libraryDigest", "parasiticDigest", "toolVersion")
SCOPE = ("snapshotId", "profileId", "stage", "modeRef", "cornerRef", "powerStateRef", "clockRef", *VERSIONS)
POWER_CONTEXT = ("profileId", "stage", "modeRef", "cornerRef", "powerStateRef", "clockRef",
                 "scopeRef", "componentRef", "kind", "aggregation", "windowRef", "activityRef", "method", *VERSIONS)


def _context(a, b, fields):
    missing = [k for k in fields if a.get(k) in (None, "") or b.get(k) in (None, "")]
    mismatch = [k for k in fields if k not in missing and a[k] != b[k]]
    if mismatch:
        return dict(status="incomparable", reasons=mismatch)
    if missing:
        return dict(status="unknown", reasons=missing)
    return None


def _convert(value, unit, target):
    a, b = UNITS.get(unit), UNITS.get(target)
    if not a or not b or a[0] != b[0]:
        raise ValueError("incompatible or unsupported units")
    return number(value) * Decimal(a[1]) / Decimal(b[1])


def compare_measurement(constraint, measurement):
    """Compare only the same physical scope and metric, preserving uncertainty."""
    result = _context(constraint, measurement, (*SCOPE, "metric"))
    if result:
        return result
    if any(r.get(k) is None for r in (constraint, measurement) for k in ("value", "unit")):
        return dict(status="unknown", reasons=["value or unit missing"])
    try:
        limit = number(constraint["value"])
        value = _convert(measurement["value"], measurement["unit"], constraint["unit"])
        error = _convert(measurement.get("uncertainty", 0), measurement["unit"], constraint["unit"])
        if error < 0 or constraint.get("operator") not in ("min", "max"):
            raise ValueError("invalid uncertainty or operator")
    except ValueError as exc:
        return dict(status="incomparable", reasons=[str(exc)])
    margin = limit - value if constraint["operator"] == "max" else value - limit
    status = "unknown" if margin - error < 0 <= margin + error else (
        "pass_scoped" if margin - error >= 0 else "fail_candidate")
    return dict(status=status, margin=str(margin), value=str(value), unit=constraint["unit"],
                uncertainty=str(error), reasons=[])


def power_reduction(base, new):
    result = _context(base, new, POWER_CONTEXT)
    if result:
        return result
    if base.get("kind") not in ("dynamic", "leakage", "total"):
        return dict(status="unknown", reasons=["power kind unresolved"])
    try:
        before = _convert(base["value"], base["unit"], "W")
        after = _convert(new["value"], new["unit"], "W")
        before_error = _convert(base.get("uncertainty", 0), base["unit"], "W")
        after_error = _convert(new.get("uncertainty", 0), new["unit"], "W")
        if before_error < 0 or after_error < 0 or before - before_error <= 0 or after - after_error < 0:
            raise ValueError("positive baseline and nonnegative new power required")
    except (KeyError, ValueError) as exc:
        return dict(status="unknown", reasons=[str(exc)])
    result = dict(status="comparable_scoped", reduction=str((before - after) / before),
                  baselineW=str(before), newW=str(after), reasons=[])
    if before_error or after_error:
        result["reductionInterval"] = [str(1 - (after + after_error) / (before - before_error)),
                                       str(1 - (after - after_error) / (before + before_error))]
    return result
