"""Core analysis rules for docs/38 section 8.2 (integer/numeric datapath).

Pure functions. Insufficient evidence returns UNKNOWN, never a guessed value.
"""
from fractions import Fraction

UNKNOWN = "unknown"
UNEVALUATED = "unevaluated"

FLOAT_FEATURES = ("special_values", "ftz", "rounding")
DATA_TYPE_FIELDS = ("width", "signed", "encoding", "fractionBits", "scale", "zeroPoint", "laneCount", "laneOrder",
                    "packing", "floatFormat", "specialValues", "signedZero", "ftz")
TIMING_FIELDS = ("acceptEvent", "produceEvent", "outputAcceptEvent", "stallRule", "flushRule", "resetRule",
                 "bubbleRule", "transactionId", "latency", "latencyKind", "ii", "reductionOrder", "roundingPoint",
                 "maskRule", "tailRule")


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def range_of(width, signed):
    if not _is_int(width) or width <= 0 or not isinstance(signed, bool):
        return None
    if signed:
        return (-(1 << (width - 1)), (1 << (width - 1)) - 1)
    return (0, (1 << width) - 1)


def required_width(lo, hi):
    """Minimum (width, signed) holding every value in [lo, hi]."""
    if not (_is_int(lo) and _is_int(hi)) or lo > hi:
        return None
    if lo >= 0:
        return (max(hi.bit_length(), 1), False)
    return (max((-lo - 1).bit_length(), max(hi, 0).bit_length()) + 1, True)


def product_range(a, b):
    c = [x * y for x in a for y in b]
    return (min(c), max(c))


def mac_required_width(a_width, a_signed, b_width, b_signed, terms):
    """Widths for a sum of `terms` products, derived from value ranges."""
    ra, rb = range_of(a_width, a_signed), range_of(b_width, b_signed)
    if ra is None or rb is None or not _is_int(terms) or terms <= 0:
        return {"status": UNKNOWN, "reason": "invalid or missing operand format/terms"}
    plo, phi = product_range(ra, rb)
    slo, shi = plo * terms, phi * terms
    pw, sw = required_width(plo, phi), required_width(slo, shi)
    return {"status": "ok", "productRange": (plo, phi), "productWidth": pw[0],
            "productSigned": pw[1], "sumRange": (slo, shi), "sumWidth": sw[0],
            "sumSigned": sw[1]}


def integer_sum_ranges(operand_pairs, initial_range=(0, 0), reduction_order=None):
    """Analyze heterogeneous integer products without imposing a bit-precision policy.

    Each pair contains two explicit {width, signed} formats. Prefix bounds are
    reported only for a supplied sequential reduction order. No intermediate
    truncation, rounding or overflow behavior is inferred.
    """
    if not isinstance(operand_pairs, (list, tuple)) or not operand_pairs:
        return {"status": UNKNOWN, "reason": "operand pairs not specified"}
    if (not isinstance(initial_range, (list, tuple)) or len(initial_range) != 2
            or not all(_is_int(v) for v in initial_range) or initial_range[0] > initial_range[1]):
        return {"status": UNKNOWN, "reason": "initial range not specified"}
    products = []
    for pair in operand_pairs:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not all(isinstance(f, dict) for f in pair):
            return {"status": UNKNOWN, "reason": "operand formats not specified"}
        ranges = [range_of(f.get("width"), f.get("signed")) for f in pair]
        if any(r is None for r in ranges):
            return {"status": UNKNOWN, "reason": "operand width or signedness not specified"}
        products.append(product_range(*ranges))
    if reduction_order is not None and (not isinstance(reduction_order, (list, tuple))
            or not all(_is_int(i) for i in reduction_order)
            or sorted(reduction_order) != list(range(len(products)))):
        return {"status": UNKNOWN, "reason": "reduction order must be a permutation of product indices"}

    def bound(lo, hi):
        width, signed = required_width(lo, hi)
        return dict(range=(lo, hi), width=width, signed=signed)

    lo, hi = initial_range
    prefixes = []
    for index in reduction_order if reduction_order is not None else range(len(products)):
        plo, phi = products[index]
        lo, hi = lo + plo, hi + phi
        if reduction_order is not None:
            prefixes.append(dict(productIndex=index, **bound(lo, hi)))
    return dict(status="ok", products=[bound(*p) for p in products], total=bound(lo, hi),
                prefixes=prefixes if reduction_order is not None else None)


def divide_nearest_even(value, divisor):
    """Round value/divisor to nearest integer, ties to even, on |value|."""
    if not _is_int(value) or not _is_int(divisor) or divisor <= 0:
        return None
    sign = -1 if value < 0 else 1
    q, r = divmod(abs(value), divisor)
    if 2 * r > divisor or (2 * r == divisor and q % 2 == 1):
        q += 1
    return sign * q


def shift_right_nearest_even(value, shift):
    if not _is_int(shift) or shift < 0:
        return None
    return divide_nearest_even(value, 1 << shift)


def saturate(value, width, signed):
    r = range_of(width, signed)
    if r is None or not _is_int(value):
        return None
    return min(max(value, r[0]), r[1])


def wrap(value, width, signed):
    r = range_of(width, signed)
    if r is None or not _is_int(value):
        return None
    v = value & ((1 << width) - 1)
    return v - (1 << width) if signed and v > r[1] else v


def apply_overflow(value, width, signed, policy):
    """Saturation and wrap are distinct policies; any other policy is unknown."""
    if policy == "saturate":
        out = saturate(value, width, signed)
    elif policy == "wrap":
        out = wrap(value, width, signed)
    else:
        return {"status": UNKNOWN, "reason": "overflow policy not specified"}
    if out is None:
        return {"status": UNKNOWN, "reason": "invalid format or value"}
    return {"status": "ok", "value": out, "overflowed": out != value}


def check_float_profile(requested, supported):
    """Float special values/FTZ/rounding only within the adopted scope."""
    if not supported:
        return {"status": UNKNOWN, "reason": "no adopted float scope"}
    missing = [f for f in FLOAT_FEATURES if requested.get(f) in (None, UNKNOWN)]
    if missing:
        return {"status": UNKNOWN, "reason": "unspecified: " + ",".join(missing)}
    bad = [f for f in FLOAT_FEATURES if requested[f] not in supported.get(f, ())]
    if bad:
        return {"status": UNKNOWN, "reason": "outside adopted scope: " + ",".join(bad)}
    return {"status": "ok"}


def bits_operation_status(op, oracle=None):
    """All Bits arithmetic is unsupported (docs/90): external oracle or unevaluated."""
    if oracle:
        return {"status": "external-oracle", "oracle": oracle}
    return {"status": UNEVALUATED, "reason": "unsupported Bits arithmetic: %s" % op}


def stage_values(math_value, stages):
    """Keep the mathematical value separate from per-stage bit-exact results.

    stages: list of dicts {name,width,signed,overflow}. An explicit
    right_shift and rounding may precede overflow. mathValue is untouched.
    """
    out, cur = [], math_value
    blocked = False
    for s in stages:
        if blocked:
            out.append(dict(stage=s.get("name"), status=UNEVALUATED, reason="previous stage unresolved"))
            continue
        shift = s.get("rightShift", 0)
        rounding = s.get("rounding")
        if not _is_int(shift) or shift < 0 or shift > 65536:
            res = dict(status=UNKNOWN, reason="invalid right shift")
        elif shift and (not _is_int(cur) or rounding not in ("nearest_even", "toward_zero")):
            res = dict(status=UNKNOWN, reason="shift rounding not specified or unsupported")
        else:
            value = cur
            if shift:
                value = (divide_nearest_even(cur, 1 << shift) if rounding == "nearest_even"
                         else (abs(cur) >> shift) * (-1 if cur < 0 else 1))
            res = apply_overflow(value, s.get("width"), s.get("signed"), s.get("overflow"))
            if shift:
                res.update(inputValue=cur, roundedValue=value, rightShift=shift, rounding=rounding)
        out.append(dict(res, stage=s.get("name")))
        blocked = res["status"] != "ok"
        if not blocked:
            cur = res["value"]
    return {"mathValue": math_value, "stages": out}


def signed_range(width, signed):
    if not _is_int(width) or width < 1 or type(signed) is not bool:
        raise ValueError("width must be positive and signed must be boolean")
    return range_of(width, signed)


def sum_of_products_width(operand_width, terms, signed):
    """Signed container width for a sum of `terms` products (mac_required_width sumWidth + 1 when unsigned)."""
    if not _is_int(terms) or terms < 1:
        raise ValueError("terms must be a positive integer")
    lo, hi = signed_range(operand_width, signed)
    products = [lo * lo, lo * hi, hi * hi]
    low, high = min(products) * terms, max(products) * terms
    width, signed_result = required_width(low, high)
    return width if signed_result else width + 1


def round_shift_nearest_even(value, shift):
    if not _is_int(value) or not _is_int(shift) or shift < 1:
        raise ValueError("shift must be a positive integer")
    return divide_nearest_even(value, 1 << shift)


def check_rounded_results(values, shift, actual):
    """Compare observed right-shift results with nearest-even rounding of each value."""
    if (not isinstance(values, (list, tuple)) or not isinstance(actual, (list, tuple))
            or len(values) != len(actual) or not _is_int(shift) or shift < 1
            or not all(_is_int(v) for v in list(values) + list(actual))):
        return {"status": UNKNOWN, "reason": "values and actual results must be integer lists of equal length"}
    mismatches = [{"index": i, "value": v, "expected": round_shift_nearest_even(v, shift), "actual": a}
                  for i, (v, a) in enumerate(zip(values, actual)) if round_shift_nearest_even(v, shift) != a]
    return {"status": "pass" if not mismatches else "fail", "mismatches": mismatches}


def reference_model_stale(evidence_digest, current_digest):
    """Evidence is stale when the reference model digest it was produced with differs from the current one."""
    if (not isinstance(evidence_digest, str) or not isinstance(current_digest, str)
            or evidence_digest in ("", UNKNOWN) or current_digest in ("", UNKNOWN)):
        return {"status": UNKNOWN, "reason": "evidence or current reference model digest not recorded"}
    if evidence_digest != current_digest:
        return {"status": "stale", "reason": "reference model digest changed"}
    return {"status": "current"}


def evidence_staleness(evidence, model):
    """Judge an evidence record against the current reference model record by digest."""
    if not isinstance(evidence, dict) or not isinstance(model, dict):
        return {"status": UNKNOWN, "reason": "evidence or reference model record missing"}
    return reference_model_stale(evidence.get("referenceModelDigest"), model.get("digest"))


def check_overflow_result(value, width, signed, policy, actual):
    res = apply_overflow(value, width, signed, policy)
    if res["status"] != "ok":
        return {"status": UNKNOWN, "reason": res["reason"]}
    if not _is_int(actual):
        return {"status": UNKNOWN, "reason": "actual result must be an integer"}
    return {"status": "pass" if actual == res["value"] else "fail", "expected": res["value"], "actual": actual}


def check_sum_of_products(operand_width, terms, accumulator_width, values, signed, accumulator_signed):
    """Compare an accumulator width and mathematical sum for a vector.

    Operand and accumulator signedness, widths and terms must be given; missing or inconsistent evidence is unknown.
    """
    if (type(signed) is not bool or type(accumulator_signed) is not bool or operand_width is None
            or accumulator_width is None or terms is None):
        return {"status": UNKNOWN, "reason": "operand or accumulator signedness, widths or terms not specified"}
    if (not _is_int(operand_width) or operand_width < 1 or not _is_int(accumulator_width)
            or accumulator_width < 1 or not _is_int(terms) or terms < 1):
        raise ValueError("operand and accumulator widths and terms must be positive integers")
    needed = sum_of_products_width(operand_width, terms, signed)
    lo_operand, hi_operand = signed_range(operand_width, signed)
    if (not isinstance(values, (list, tuple)) or len(values) != terms or
            any(not isinstance(pair, (tuple, list)) or len(pair) != 2 or
                any(not _is_int(v) or not lo_operand <= v <= hi_operand for v in pair) for pair in values)):
        return {"status": UNKNOWN, "reason": "values do not match terms or operand width"}
    total = sum(a * b for a, b in values)
    lo, hi = signed_range(accumulator_width, accumulator_signed)
    return {"status": "pass" if lo <= total <= hi and accumulator_width >= needed else "fail",
            "requiredWidth": needed, "mathValue": total, "accumulatorWidth": accumulator_width,
            "overflow": not lo <= total <= hi}


ERROR_METRICS = ("abs", "rel", "ulp", "bit_exact")


def check_error(metric, pairs, limit, ulp=None):
    """Judge the maximum error over integer (actual, reference) pairs; a mean is never used.

    A relative error against a zero reference has no adopted rule, so it is unknown.
    """
    if metric not in ERROR_METRICS or not isinstance(pairs, (list, tuple)) or not pairs:
        return {"status": UNKNOWN, "reason": "metric or pairs not specified"}
    if any(not isinstance(p, (tuple, list)) or len(p) != 2 or not all(_is_int(v) for v in p) for p in pairs):
        return {"status": UNKNOWN, "reason": "pairs must be integer (actual, reference)"}
    if metric == "bit_exact":
        if limit is not None:
            return {"status": UNKNOWN, "reason": "bit_exact takes no limit"}
        return {"status": "pass" if all(a == r for a, r in pairs) else "fail", "metric": metric,
                "maxError": max(abs(a - r) for a, r in pairs)}
    if not (_is_int(limit) or isinstance(limit, Fraction)) or limit < 0:
        return {"status": UNKNOWN, "reason": "limit must be a non-negative number"}
    if metric == "abs":
        scaled = [abs(a - r) for a, r in pairs]
    elif metric == "ulp":
        if not _is_int(ulp) or ulp <= 0:
            return {"status": UNKNOWN, "reason": "ulp size not specified"}
        scaled = [Fraction(abs(a - r), ulp) for a, r in pairs]
    else:
        if any(r == 0 for _, r in pairs):
            return {"status": UNKNOWN, "reason": "relative error with zero reference: rule not adopted"}
        scaled = [Fraction(abs(a - r), abs(r)) for a, r in pairs]
    worst = max(scaled)
    return {"status": "pass" if worst <= limit else "fail", "metric": metric, "maxError": worst}


def float_condition(fmt, supported):
    """Float format rules are checked against the adopted scope, including FTZ."""
    fmt = fmt if isinstance(fmt, dict) else {}
    return check_float_profile({"special_values": fmt.get("nan"), "ftz": fmt.get("ftz"),
                                "rounding": fmt.get("rounding")}, supported)


def numeric_view(snapshot_id, profile_id, formats, operations, stages, reference_vectors=()):
    """GUI payload: stage table, operand widths, expression/RTL/reference model.

    Records of another snapshot/profile are excluded and counted, never merged.
    Without any record of the selected profile the status is unknown.
    """
    def pick(records):
        kept = [r for r in records if r.get("snapshotId") == snapshot_id
                and r.get("profileId") == profile_id]
        return kept, len(records) - len(kept)
    (fmts, x1), (ops, x2), (stgs, x3) = pick(formats), pick(operations), pick(stages)
    base = {"snapshotId": snapshot_id, "profileId": profile_id, "excluded": x1 + x2 + x3}
    if not (fmts or ops or stgs):
        return dict(base, status=UNKNOWN, reason="no numeric records for this snapshot/profile",
                    stages=[], operations=[])
    vectors, _ = pick(reference_vectors)
    vector_by_id = {v["id"]: v for v in vectors if isinstance(v.get("id"), str)}
    by_id = {f["id"]: f for f in fmts}
    width_of = lambda ref: by_id[ref].get("width", UNKNOWN) if ref in by_id else UNKNOWN
    op_rows = []
    for o in ops:
        refs = o.get("operandRefs") if isinstance(o.get("operandRefs"), list) else []
        operand_types = {r: data_type(r, by_id) for r in refs}
        result_type = data_type(o.get("resultRef"), by_id)
        intermediate = o.get("intermediateFormats")
        intermediate = intermediate if isinstance(intermediate, list) else []
        vector_ref = o.get("referenceModelRef")
        vector = vector_by_id.get(vector_ref) if isinstance(vector_ref, str) else None
        op_rows.append({"id": o.get("id"),
                        "operandWidths": {r: width_of(r) for r in refs},
                        "resultWidth": width_of(o.get("resultRef")),
                        "operandDataTypes": operand_types,
                        "resultDataType": result_type,
                        "expression": o.get("mathDefinition", UNKNOWN),
                        "referenceModelRef": o.get("referenceModelRef", UNKNOWN),
                        "referenceModel": ({k: vector.get(k, UNKNOWN) for k in
                                            ("id", "modelVersion", "dependency", "precision", "seed", "inputDigest", "anchor")}
                                           if vector else None),
                        "intermediateDataTypes": {r: data_type(r, by_id) for r in intermediate if isinstance(r, str)},
                        "anchor": o.get("anchor"), "instance": o.get("instance"),
                        "reviewState": o.get("reviewState", UNKNOWN),
                        "floatScope": float_scope(list(operand_types.values()) + [result_type]),
                        "rounding": o.get("rounding", UNKNOWN),
                        "overflowPolicy": o.get("overflowPolicy", UNKNOWN),
                        "rules": [{"name": k, "value": o.get(k, UNKNOWN)} for k in ("rounding", "overflowPolicy")],
                        "unresolved": [k for k in ("mathDefinition", "intermediateFormats", "rounding", "overflowPolicy",
                                                   "exceptionPolicy", "referenceModelRef")
                                       if o.get(k, UNKNOWN) == UNKNOWN]})
    return dict(base, status="ok", stages=stage_table(stgs, by_id), operations=op_rows)


def float_scope(data_types):
    """No floating-point scope is adopted in the spec yet, so a float format is never shown as IEEE-compliant."""
    stated = any(t.get("floatFormat", UNKNOWN) != UNKNOWN for t in data_types)
    return {"status": UNKNOWN, "reason": "no adopted float scope" if stated else "float format not stated"}


def data_type(ref, formats):
    """DataFormat attributes of one reference; a missing record or attribute is unknown."""
    rec = formats.get(ref) if isinstance(ref, str) else None
    rec = rec if isinstance(rec, dict) else {}
    return {name: rec.get(name, UNKNOWN) for name in DATA_TYPE_FIELDS}


def stage_table(stages, formats):
    """Stage rows with operand widths and timing; unresolved format refs are unknown, not guessed."""
    rows = []
    for s in stages:
        listed = isinstance(s.get("inputRefs"), list) and isinstance(s.get("outputRefs"), list)
        refs = (s.get("inputRefs") if isinstance(s.get("inputRefs"), list) else []) + \
               (s.get("outputRefs") if isinstance(s.get("outputRefs"), list) else [])
        widths = {r: (formats[r]["width"] if r in formats and _is_int(formats[r].get("width")) else UNKNOWN)
                  for r in refs}
        rows.append({"id": s.get("id"), "operation": s.get("operation"), "widths": widths,
                     "reviewState": s.get("reviewState", UNKNOWN),
                     "timing": {name: s.get(name, UNKNOWN) for name in TIMING_FIELDS},
                     "dataTypes": {r: data_type(r, formats) for r in refs},
                     "status": "resolved" if listed and UNKNOWN not in widths.values() else UNKNOWN})
    return rows

def bidirectional_compare(operation_id, snapshot_id, profile_id, records):
    """Compare explicitly mapped integer observations for one sample and format.

    This is a value comparison, not an RTL equivalence proof. References are
    returned in both directions for navigation. Missing provenance stays unknown.
    """
    from collections import defaultdict
    roles = ("spec", "rtl", "vector")
    scoped = [r for r in records if isinstance(r, dict) and
              (r.get("operationId"), r.get("snapshotId"), r.get("profileId")) ==
              (operation_id, snapshot_id, profile_id)]
    by_role = {role: [r for r in scoped if r.get("role") == role] for role in roles}
    links = defaultdict(list)
    for r in scoped:
        if isinstance(r.get("sourceRef"), str) and r.get("sourceRef"):
            links[r["sourceRef"]].append(r.get("id"))
    base = dict(operationId=operation_id, snapshotId=snapshot_id, profileId=profile_id,
                reverseLinks=dict(links), forwardLinks=[r.get("sourceRef") for r in scoped],
                excluded=len(records)-len(scoped))
    if not operation_id or not snapshot_id or not profile_id or any(len(by_role[k]) != 1 for k in roles):
        return dict(base, status="unknown", reason="one current record per role required")
    rows = [by_role[k][0] for k in roles]
    if (any(not isinstance(r.get('id'), str) or not r['id'] for r in rows) or
            len({r['id'] for r in rows}) != len(rows)):
        return dict(base, status="unknown", reason="unique observation IDs required")
    keys = ("sampleId", "formatRef", "inputDigest")
    if any(not isinstance(r.get(k), str) or not r[k] for r in rows for k in (*keys, "sourceRef", "sourceDigest")):
        return dict(base, status="unknown", reason="incomplete provenance")
    if any(len({r[k] for r in rows}) != 1 for k in keys):
        return dict(base, status="unknown", reason="incomparable sample or format")
    if any(type(r.get("value")) is not int for r in rows):
        return dict(base, status="unknown", reason="integer observations required")
    values = {r["role"]: r["value"] for r in rows}
    return dict(base, status="match" if len(set(values.values())) == 1 else "mismatch", values=values)
