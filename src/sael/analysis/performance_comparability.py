"""Judge whether two performance Measurements may be compared (docs/48 9.2,
EXT-122 candidate). Additive; never infers a conversion that is not stated."""
from fractions import Fraction

# unit -> (dimension, factor to the dimension base); docs/48 9.2: byte/s = bit/s / 8, GB = 10^9 byte.
UNITS = {
    "bit/s": ("bandwidth", Fraction(1)), "kbit/s": ("bandwidth", Fraction(10**3)),
    "Mbit/s": ("bandwidth", Fraction(10**6)), "Gbit/s": ("bandwidth", Fraction(10**9)),
    "B/s": ("bandwidth", Fraction(8)), "MB/s": ("bandwidth", Fraction(8 * 10**6)),
    "GB/s": ("bandwidth", Fraction(8 * 10**9)),
    "MiB/s": ("bandwidth", Fraction(8 * 2**20)), "GiB/s": ("bandwidth", Fraction(8 * 2**30)),
    "ns": ("time", Fraction(1)), "us": ("time", Fraction(10**3)),
    "ps": ("time", Fraction(1, 1000)), "kB/s": ("bandwidth", Fraction(8 * 10**3)),
    "KiB/s": ("bandwidth", Fraction(8 * 2**10)), "Tbit/s": ("bandwidth", Fraction(10**12)),
    "TB/s": ("bandwidth", Fraction(8 * 10**12)), "TiB/s": ("bandwidth", Fraction(8 * 2**40)),
    "ms": ("time", Fraction(10**6)), "s": ("time", Fraction(10**9)),
}
WORKLOAD_FIELDS = ("trafficPattern", "requestSize", "concurrency", "backpressure", "workloadProfile")
OBSERVATION_FIELDS = ("eventStart", "eventEnd", "aggregation", "scope")
WINDOW_FIELDS = ("warmup", "start", "end", "includeIncomplete", "clockRef")


def _basis(bases, key):
    b = (bases or {}).get(key)
    return b if isinstance(b, str) and b.strip() else None


def compare(a, b, bases=None):
    """a/b: {"metric","workload","window","measurement"} records.

    bases: optional {"unit": {"factor": "<a-unit per b-unit>", "basis": text},
    "workload": text, "window": text, "observation": text}. Without a basis a
    difference makes the pair "not_comparable". Unknown values give "unjudged".
    Returns {"status": comparable|not_comparable|unjudged, "reasons": [...],
    "ratio": "n/d" or None} where ratio = a / b in b's unit.
    """
    reasons, unjudged = [], []
    for side, rec in (("a", a), ("b", b)):
        for section, fields in (("metric", ("metricKind", "unit", *OBSERVATION_FIELDS)),
                                ("workload", WORKLOAD_FIELDS), ("window", WINDOW_FIELDS)):
            data = rec.get(section) or {}
            for field in fields:
                value = data.get(field)
                if value is None or value == "" or (isinstance(value, dict) and value.get("state") != "known"):
                    unjudged.append("%s %s.%s unknown" % (side, section, field))
    if unjudged:
        return {"status": "unjudged", "reasons": unjudged, "ratio": None}
    ma, mb = a["metric"], b["metric"]
    for side, rec in (("a", a), ("b", b)):
        v = (rec.get("measurement") or {}).get("value") or {}
        if not isinstance(v, dict) or v.get("state") != "known":
            unjudged.append("%s value not known" % side)
        else:
            try:
                Fraction(v["value"])
            except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
                unjudged.append("%s value invalid" % side)
    if ma["metricKind"] != mb["metricKind"]:
        reasons.append("metricKind differs: %s vs %s" % (ma["metricKind"], mb["metricKind"]))

    ua, ub = ma["unit"], mb["unit"]
    factor = None
    if ua == ub and ua not in UNITS and ua != "cycles":
        reasons.append("unknown identical unit")
    elif ua == ub and (ua in UNITS or ua == "cycles"):
        factor = Fraction(1)
    elif ua in UNITS and ub in UNITS and UNITS[ua][0] == UNITS[ub][0]:
        factor = UNITS[ua][1] / UNITS[ub][1]
    elif ua in UNITS and ub in UNITS:
        reasons.append("unit dimensions differ")
    else:
        given = (bases or {}).get("unit")
        if isinstance(given, dict) and _basis(given, "basis"):
            try:
                factor = Fraction(given["factor"])
            except (KeyError, ValueError, ZeroDivisionError, TypeError, OverflowError):
                factor = None
            if factor is None or factor <= 0:
                factor = None
                reasons.append("unit conversion factor invalid")
        else:
            reasons.append("unit %s vs %s has no conversion basis" % (ua, ub))

    for label, fields, ra, rb in (
            ("workload", WORKLOAD_FIELDS, a["workload"], b["workload"]),
            ("observation", OBSERVATION_FIELDS, ma, mb),
            ("window", WINDOW_FIELDS, a["window"], b["window"])):
        diff = [f for f in fields if ra[f] != rb[f]]
        if diff and not _basis(bases, label):
            reasons.append("%s differs without basis: %s" % (label, ", ".join(diff)))

    if reasons:
        return {"status": "not_comparable", "reasons": reasons, "ratio": None}
    if unjudged:
        return {"status": "unjudged", "reasons": unjudged, "ratio": None}
    va = Fraction(a["measurement"]["value"]["value"]) * factor
    vb = Fraction(b["measurement"]["value"]["value"])
    ratio = None if vb == 0 else "%s/%s" % ((va / vb).numerator, (va / vb).denominator)
    return {"status": "comparable", "reasons": [], "ratio": ratio}
