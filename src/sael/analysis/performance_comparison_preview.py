"""Pinned, read-only comparison of declared bandwidth and latency measurements."""
from fractions import Fraction

from sael.analysis.performance_comparability import UNITS, compare
from sael.core.performance_contract import check_records

DIMENSIONS = {
    **UNITS,
    "ps": ("time", Fraction(1, 1000)),
    "kB/s": ("bandwidth", Fraction(8 * 10**3)),
    "KiB/s": ("bandwidth", Fraction(8 * 2**10)),
    "Tbit/s": ("bandwidth", Fraction(10**12)),
    "TB/s": ("bandwidth", Fraction(8 * 10**12)),
    "TiB/s": ("bandwidth", Fraction(8 * 2**40)),
}


def compare_pinned(a, b, scope_a, scope_b, bases=None, cycle_domains=None):
    """Compare two explicitly associated record sets at their pinned scopes.

    Each side contains metric, workload, window and measurement records.
    Scopes are (snapshot, profile) pairs. Different design snapshots are allowed.
    Cycle comparisons require explicit clock-domain identities for both sides.
    """
    def result(status, *reasons):
        return dict(status=status, reasons=list(reasons), ratio=None)

    for label, side, scope in (("a", a, scope_a), ("b", b, scope_b)):
        if (not isinstance(scope, (list, tuple)) or len(scope) != 2 or not all(scope)
                or not isinstance(side, dict)):
            return result("unjudged", label + " scope or records missing")
        names = ("metric", "workload", "window", "measurement")
        if any(not isinstance(side.get(k), dict) for k in names):
            return result("unjudged", label + " record missing")
        records = [side[k] for k in names]
        if [r.get("kind") for r in records] != ["Metric", "Workload", "MeasurementWindow", "Measurement"]:
            return result("unjudged", label + " record kind invalid")
        checked = check_records(records, scope[1], scope[0])
        if len(checked) != 4 or any(v["status"] != "valid" for v in checked.values()):
            return result("unjudged", label + " records invalid, stale or unresolved")
        if side["measurement"]["metricRef"] != side["metric"]["id"]:
            return result("unjudged", label + " metric reference differs")
        if side["measurement"]["instancePath"] != side["metric"]["instancePath"]:
            return result("unjudged", label + " measurement and metric instance differ")
        if side["window"]["includeIncomplete"] == "unspecified":
            return result("unjudged", label + " incomplete-sample policy unknown")
        if int(side["measurement"]["sampleCount"]) == 0:
            return result("unjudged", label + " no samples")
        try:
            value = side["measurement"]["value"]["value"]
            if isinstance(value, bool) or Fraction(value) < 0:
                return result("unjudged", label + " invalid magnitude")
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
            return result("unjudged", label + " invalid magnitude")

    ka, kb = a["metric"]["metricKind"], b["metric"]["metricKind"]
    if ka != kb:
        return result("not_comparable", "metric kinds differ")
    if ka not in ("bandwidth", "latency"):
        return result("unjudged", "metric kind unsupported")
    ua, ub = a["metric"]["unit"], b["metric"]["unit"]
    expected = "bandwidth" if ka == "bandwidth" else "time"
    for unit in (ua, ub):
        if unit in DIMENSIONS and DIMENSIONS[unit][0] != expected:
            return result("not_comparable", "unit dimension differs from metric kind")
    if "cycles" in (ua, ub):
        if (ka != "latency" or not isinstance(cycle_domains, (tuple, list)) or
                len(cycle_domains) != 2 or not all(cycle_domains) or cycle_domains[0] != cycle_domains[1]):
            return result("unjudged", "cycle clock domain unconfirmed")
    for unit in (ua, ub):
        if unit not in DIMENSIONS and unit != "cycles":
            if not isinstance((bases or {}).get("unit"), dict):
                return result("not_comparable", "unit conversion basis missing")
            if ua == ub:
                return result("unjudged", "unknown identical unit requires a defined unit")
    if ua in DIMENSIONS and ub in DIMENSIONS and ua != ub:
        factor = DIMENSIONS[ua][1] / DIMENSIONS[ub][1]
        bases = {**(bases or {}), "unit": {"factor": str(factor), "basis": "defined SI/IEC units"}}
    return compare(a, b, bases)
