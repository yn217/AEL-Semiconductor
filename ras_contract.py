"""ECC/Parity/RAS comparison (docs/46 §9.2, §9.4). CANDIDATE contract: no schema/OpenAPI type is added (formal types need
contract review). Judgement lives here; the viewer only renders. Nothing is inferred: a missing expectation or observation is
`unknown`, never match; weights above the declared guarantee are `out_of_guarantee`, never a verdict; a control run
(no injected bits) is kept separate from an injection run.
"""

ASPECTS = ("injectedBits", "correctedValue", "syndromeClass", "notification", "log")


def _is_int(v):
    return type(v) is int


def classify_weight(protection, weight):
    """Expected class from the declared guarantee only. 0 -> none; <=guaranteedCorrection -> corrected;
    <=guaranteedDetection -> detected; above -> out_of_guarantee; undeclared guarantee -> unknown."""
    if not _is_int(weight) or weight < 0:
        return "unknown"
    if weight == 0:
        return "none"
    corr, det = protection.get("guaranteedCorrection"), protection.get("guaranteedDetection")
    if not _is_int(corr) or not _is_int(det):
        return "unknown"
    if weight <= corr:
        return "corrected"
    if weight <= det:
        return "detected"
    return "out_of_guarantee"


def check_injection(protection, injection):
    findings = []
    width = None
    if _is_int(protection.get("dataBits")) and _is_int(protection.get("checkBits")):
        width = protection["dataBits"] + protection["checkBits"]
    bits = injection.get("bitPositions")
    if not isinstance(bits, list) or not all(_is_int(b) and b >= 0 for b in bits):
        return [dict(code="BAD_BITS")]
    if len(set(bits)) != len(bits):
        findings.append(dict(code="DUPLICATE_BIT"))
    if width is None:
        findings.append(dict(code="UNKNOWN_WIDTH"))
    elif any(b >= width for b in bits):
        findings.append(dict(code="BIT_OUT_OF_RANGE", width=width))
    return findings


def _cell(expected, observed):
    if expected is None or observed is None:
        return "unknown"
    return "match" if expected == observed else "mismatch"


def compare_run(protection, injection, expected, observed, *, snapshot=None, profile=None):
    """One run -> rows per aspect. `run` is 'control' without injected bits, else 'injection'.
    A run recorded under another snapshot/profile is `stale` and every row is unknown (never a current pass)."""
    bits = injection.get("bitPositions")
    run = "control" if bits == [] else "injection"
    findings = check_injection(protection, injection)
    bad_bits = any(f["code"] == "BAD_BITS" for f in findings)
    stale = any(
        want is not None and injection.get(key) != want
        for key, want in (("snapshot", snapshot), ("profile", profile))
    )
    expected, observed = dict(expected or {}), dict(observed or {})
    if not bad_bits:
        expected.setdefault("injectedBits", sorted(bits))
    if observed.get("injectedBits") is not None:
        observed["injectedBits"] = sorted(observed["injectedBits"])
    point_mismatch = (
        injection.get("injectPoint") is not None
        and observed.get("observePoint") is not None
        and injection["injectPoint"] != observed["observePoint"]
    )
    weight = None if bad_bits else len(bits)
    klass = classify_weight(protection, weight)
    rows = []
    for aspect in ASPECTS:
        status = "unknown" if stale or bad_bits else _cell(expected.get(aspect), observed.get(aspect))
        if aspect != "injectedBits" and (klass == "out_of_guarantee" or point_mismatch):
            status = "unknown"
        rows.append(dict(aspect=aspect, expected=expected.get(aspect), observed=observed.get(aspect), status=status))
    out = dict(
        run=run, targetRef=injection.get("targetRef"), weight=weight, expectedClass=klass,
        stale=stale, rows=rows, findings=findings,
    )
    if point_mismatch:
        findings.append(dict(code="POINT_MISMATCH", inject=injection["injectPoint"], observe=observed["observePoint"]))
    if klass == "out_of_guarantee":
        findings.append(dict(code="OUT_OF_GUARANTEE", weight=weight))
    for key in ("anchorRef", "span"):
        if key in injection:
            out[key] = injection[key]
    return out


def compare_set(protection, runs, *, snapshot=None, profile=None):
    """Splits results into controls and injections; each run is {injection, expected, observed}."""
    res = dict(controls=[], injections=[])
    for r in runs:
        item = compare_run(protection, r.get("injection", {}), r.get("expected"), r.get("observed"),
                           snapshot=snapshot, profile=profile)
        res["controls" if item["run"] == "control" else "injections"].append(item)
    return res
