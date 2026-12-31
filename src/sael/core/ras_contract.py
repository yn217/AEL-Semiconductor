"""ECC/Parity/RAS analysis rules (docs/46 §9.2). CANDIDATE contract: docs/46 §9 is an unadopted extension proposal, so
this is a library with no schema/OpenAPI type. Nothing is inferred from codeKind or RTL: a guarantee exists only when the
Protection record states it, and missing evidence yields "unknown" instead of a verdict.

Codeword layout is not in the spec: bit kinds are reported only when the Protection names a layoutRef and the caller
supplies a layout (one "data"/"check" entry per codeword bit), otherwise they are "unknown".
Guarantee fields are the largest error weight guaranteed corrected/detected (int) or None when unspecified.

Comparison side (docs/46 §9.4): judgement lives here, the viewer only renders. A missing expectation or observation is
`unknown`, never match; weights above the declared guarantee are out of guarantee, never a verdict; a control run
(no injected bits) is kept separate from an injection run.
"""

CLASSIFICATIONS = ("no_error", "corrected", "detected_uncorrectable", "outside_guarantee")
POINTS = ("before_store", "after_store")
ASPECTS = ("correction", "detection", "notification", "dataReturn", "scrubWriteback", "retry", "poison", "irq")
PRIORITIES = (None, "scrub", "write")
COMPARE_ASPECTS = ("injectedBits", "correctedValue", "syndromeClass", "notification", "log")

def _int(value):
    return type(value) is int


def _label(record):
    return {key: record[key] for key in ("id", "anchorRef", "span") if key in record}


def check_protection(protection):
    findings = []
    label = _label(protection)
    for key in ("dataBits", "checkBits"):
        if not _int(protection.get(key)) or protection[key] < 0 or (key == "dataBits" and protection[key] == 0):
            findings.append(dict(code="BAD_WIDTH", field=key, **label))
    if not protection.get("protectedRefs"):
        findings.append(dict(code="PROTECTED_REFS_MISSING", **label))
    if not protection.get("codeKind"):
        findings.append(dict(code="CODE_KIND_MISSING", **label))
    for key in ("guaranteedDetection", "guaranteedCorrection"):
        value = protection.get(key)
        if value is None or value == "unknown":
            findings.append(dict(code="GUARANTEE_UNSPECIFIED", field=key, **label))
        elif not _int(value) or value < 0:
            findings.append(dict(code="BAD_GUARANTEE", field=key, **label))
        elif all(_int(protection.get(k)) for k in ("dataBits", "checkBits")) and value > protection["dataBits"] + protection["checkBits"]:
            findings.append(dict(code="GUARANTEE_EXCEEDS_WIDTH", field=key, **label))
    corr, det = protection.get("guaranteedCorrection"), protection.get("guaranteedDetection")
    if _int(corr) and _int(det) and corr > det:
        findings.append(dict(code="CORRECTION_EXCEEDS_DETECTION", **label))
    return findings


def check_injection_case(protection, injection, layout=None):
    """Injection point and bit/weight checks. Returns (findings, weight, bitKinds); weight is the distinct flipped count."""
    findings, label = [], _label(injection)
    if injection.get("targetRef") != protection.get("id"):
        findings.append(dict(code="TARGET_NOT_PROTECTED", targetRef=injection.get("targetRef"), **label))
    if injection.get("point") not in POINTS:
        findings.append(dict(code="INJECTION_POINT_UNKNOWN", point=injection.get("point"), **label))
    positions = injection.get("bitPositions")
    data, check = protection.get("dataBits"), protection.get("checkBits")
    if not isinstance(positions, (list, tuple)) or not all(_int(p) for p in positions):
        findings.append(dict(code="BAD_BIT_POSITIONS", **label))
        return findings, None, None
    if not _int(data) or not _int(check):
        return findings + [dict(code="BAD_WIDTH", **label)], None, None
    if len(set(positions)) != len(positions):
        findings.append(dict(code="DUPLICATE_BIT_POSITION", **label))
    bad = [p for p in positions if not 0 <= p < data + check]
    if bad:
        findings.append(dict(code="BIT_OUT_OF_RANGE", positions=bad, **label))
        return findings, None, None
    layout_valid = (isinstance(layout, (list, tuple)) and len(layout) == data + check
                    and all(k in ("data", "check") for k in layout)
                    and layout.count("data") == data and layout.count("check") == check)
    if layout is not None and not layout_valid:
        findings.append(dict(code="LAYOUT_WIDTH_MISMATCH", **label))
    if not layout_valid or protection.get("layoutRef") in (None, "unknown"):
        kinds = "unknown"
    else:
        kinds = sorted({layout[p] for p in positions})
    return findings, len(set(positions)), kinds




def guarantee_for_weight(protection, weight):
    """no_error / corrected / detected_uncorrectable / outside_guarantee / unknown, strictly from the stated guarantees."""
    if not _int(weight) or weight < 0:
        return "unknown"
    if weight == 0:
        return "no_error"
    corr, det = protection.get("guaranteedCorrection"), protection.get("guaranteedDetection")
    data, check = protection.get("dataBits"), protection.get("checkBits")
    if (not _int(corr) or not _int(det) or not 0 <= corr <= det or
            not _int(data) or not _int(check) or data < 1 or check < 0 or det > data + check or weight > data + check):
        return "unknown"
    if weight <= corr:
        return "corrected"
    if weight <= det:
        return "detected_uncorrectable"
    return "outside_guarantee"


def check_error_classes(protection, error_classes, weight=None):
    """Syndrome-to-classification table: valid vocabulary, no conflicting duplicates, and (when a weight is given)
    agreement with the stated guarantee. Outside the guarantee any class is unspecified, so no mismatch is reported."""
    error_classes = list(error_classes)
    findings, seen = [], {}
    for entry in error_classes:
        label = _label(entry)
        syndrome, cls = entry.get("syndromeClass"), entry.get("classification")
        if not isinstance(syndrome, str) or not syndrome:
            findings.append(dict(code="SYNDROME_MISSING", **label))
            continue
        if cls not in CLASSIFICATIONS:
            findings.append(dict(code="CLASSIFICATION_UNKNOWN", syndromeClass=syndrome, classification=cls, **label))
        if syndrome in seen and seen[syndrome] != cls:
            findings.append(dict(code="SYNDROME_CONFLICT", syndromeClass=syndrome, **label))
        seen[syndrome] = cls
    if weight is not None:
        expected = guarantee_for_weight(protection, weight)
        if expected in ("corrected", "detected_uncorrectable", "no_error"):
            for entry in error_classes:
                if _int(entry.get("weight")) and entry["weight"] == weight and entry.get("classification") in CLASSIFICATIONS \
                        and entry["classification"] != expected:
                    findings.append(dict(code="SYNDROME_CLASS_MISMATCH", syndromeClass=entry.get("syndromeClass"),
                                         expected=expected, actual=entry["classification"], **_label(entry)))
    return findings


def scrub_write_priority(priority):
    """Scrub write-back vs a same-line write: undefined unless the spec states the priority (RAS-D04)."""
    if priority not in PRIORITIES:
        raise ValueError("priority must be one of %r" % (PRIORITIES,))
    return dict(status="undefined", winner=None) if priority is None else dict(status="defined", winner=priority)


def evaluate_case(protection, injection, error_classes=(), expectations=None, observed=None, observe_point=None, layout=None,
                  snapshot=None, profile=None):
    """One fault-injection case. Each aspect (correction, detection, notification, dataReturn, scrubWriteback, retry,
    poison, irq) is judged separately: expected value from `expectations`, compared with `observed` when supplied.
    Absent expectation -> unknown; observation compared only against a stated expectation. When snapshot/profile are
    given, the injection and the observed evidence must both carry them; otherwise the evidence is stale and unknown."""
    expectations, observed = expectations or {}, observed or {}
    findings = check_protection(protection)
    inj_findings, weight, kinds = check_injection_case(protection, injection, layout)
    findings += inj_findings
    if observe_point is not None and injection.get("point") in POINTS and observe_point != injection["point"]:
        findings.append(dict(code="INJECTION_OBSERVATION_MISMATCH", injected=injection["point"], observed=observe_point,
                             **_label(injection)))
    findings += check_error_classes(protection, list(error_classes), weight)
    stale = any(want is not None and got != want for got, want in (
        (injection.get("snapshotId"), snapshot), (injection.get("profileId"), profile),
        (observed.get("snapshotId"), snapshot), (observed.get("profileId"), profile)))
    if stale:
        findings.append(dict(code="EVIDENCE_STALE", **_label(injection)))
    guarantee = guarantee_for_weight(protection, weight) if weight is not None else "unknown"
    invalid_input = any(f["code"] in ("BAD_WIDTH", "BAD_GUARANTEE", "GUARANTEE_EXCEEDS_WIDTH",
                         "CORRECTION_EXCEEDS_DETECTION", "BAD_BIT_POSITIONS", "DUPLICATE_BIT_POSITION",
                         "BIT_OUT_OF_RANGE", "TARGET_NOT_PROTECTED", "INJECTION_POINT_UNKNOWN",
                         "LAYOUT_WIDTH_MISMATCH", "SYNDROME_MISSING", "CLASSIFICATION_UNKNOWN") for f in findings)
    aspects = {}
    for name in ASPECTS:
        if stale:
            aspects[name] = dict(status="unknown", reason="evidence is not from the current snapshot and profile")
        elif invalid_input or guarantee in ("unknown", "outside_guarantee"):
            aspects[name] = dict(status="unknown", reason="injection is invalid or outside the stated guarantee")
        elif expectations.get(name) is None:
            aspects[name] = dict(status="unknown", reason="no expectation stated")
        elif name not in observed:
            aspects[name] = dict(status="unchecked", expected=expectations[name])
        else:
            same = observed[name] == expectations[name]
            aspects[name] = dict(status="match" if same else "mismatch", expected=expectations[name], actual=observed[name])
    if invalid_input or stale:
        scope = "unknown"
    elif guarantee == "outside_guarantee":
        scope = "outside_guarantee"
    elif guarantee == "unknown":
        scope = "unknown"
    else:
        scope = "judged"
    failing = ("SYNDROME_CLASS_MISMATCH", "SYNDROME_CONFLICT", "INJECTION_OBSERVATION_MISMATCH")
    misdirected = any(f["code"] == "TARGET_NOT_PROTECTED" for f in findings)
    if misdirected or (scope == "judged" and (any(a["status"] == "mismatch" for a in aspects.values()) or
                                              any(f["code"] in failing for f in findings))):
        verdict = "fail"
    elif scope == "judged" and all(a["status"] == "match" for a in aspects.values()):
        verdict = "pass"
    else:
        verdict = "unknown"
    return dict(guarantee=guarantee, weight=weight, bitKinds=kinds, scope=scope, aspects=aspects,
                findings=findings, verdict=verdict)


def classify_weight(protection, weight):
    """guarantee_for_weight in the compare vocabulary: none / corrected / detected / out_of_guarantee / unknown."""
    return {"no_error": "none", "detected_uncorrectable": "detected", "outside_guarantee": "out_of_guarantee"}.get(
        guarantee_for_weight(protection, weight), guarantee_for_weight(protection, weight))


def check_injection(protection, injection):
    findings = []
    width = None
    if _int(protection.get("dataBits")) and _int(protection.get("checkBits")):
        width = protection["dataBits"] + protection["checkBits"]
    bits = injection.get("bitPositions")
    if not isinstance(bits, list) or not all(_int(b) and b >= 0 for b in bits):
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
    bad_bits = any(f["code"] in ("BAD_BITS", "DUPLICATE_BIT", "BIT_OUT_OF_RANGE", "UNKNOWN_WIDTH") for f in findings)
    if "id" in protection and injection.get("targetRef") != protection["id"]:
        findings.append(dict(code="TARGET_NOT_PROTECTED", targetRef=injection.get("targetRef")))
        bad_bits = True
    stale = any(
        want is not None and injection.get(key) != want
        for key, want in (("snapshot", snapshot), ("profile", profile))
    )
    injection_stale = stale
    expected, observed = dict(expected or {}), dict(observed or {})
    has_observation = any(observed.get(aspect) is not None for aspect in COMPARE_ASPECTS)
    evidence_unpinned = has_observation and any(
        want is not None and not observed.get(key) for key, want in (("snapshot", snapshot), ("profile", profile)))
    evidence_stale = has_observation and any(
        want is not None and observed.get(key) is not None and observed[key] != want
        for key, want in (("snapshot", snapshot), ("profile", profile)))
    stale = stale or evidence_stale
    if evidence_unpinned:
        findings.append(dict(code="EVIDENCE_SCOPE_UNKNOWN"))
    if not bad_bits:
        expected.setdefault("injectedBits", sorted(bits))
    if observed.get("injectedBits") is not None:
        observed_bits = observed["injectedBits"]
        if isinstance(observed_bits, list) and all(_int(b) and b >= 0 for b in observed_bits):
            observed["injectedBits"] = sorted(observed_bits)
        else:
            observed["injectedBits"] = None
            findings.append(dict(code="BAD_OBSERVED_BITS"))
    point_mismatch = (
        injection.get("injectPoint") is not None
        and observed.get("observePoint") is not None
        and injection["injectPoint"] != observed["observePoint"]
    )
    weight = None if bad_bits else len(bits)
    klass = classify_weight(protection, weight)
    rows = []
    for aspect in COMPARE_ASPECTS:
        status = "unknown" if stale or evidence_unpinned or bad_bits else _cell(expected.get(aspect), observed.get(aspect))
        if aspect != "injectedBits" and (klass in ("out_of_guarantee", "unknown") or point_mismatch):
            status = "unknown"
        rows.append(dict(aspect=aspect, expected=expected.get(aspect), observed=observed.get(aspect), status=status))
    out = dict(
        run=run, targetRef=injection.get("targetRef"), weight=weight,
        expectedClass="unknown" if injection_stale or bad_bits else klass,
        applicability="unknown" if bad_bits or injection_stale or klass in ("out_of_guarantee", "unknown") else "applicable",
        execution="stale" if stale else "notRecorded" if not has_observation else "unknown" if evidence_unpinned else "recorded",
        stale=stale, rows=rows, findings=findings,
    )
    if point_mismatch:
        findings.append(dict(code="POINT_MISMATCH", inject=injection["injectPoint"], observe=observed["observePoint"]))
    if klass == "out_of_guarantee":
        findings.append(dict(code="OUT_OF_GUARANTEE", weight=weight))
    for key in ("anchorRef", "span"):
        if key in injection:
            out[key] = injection[key]
    out["findings"] = [dict(f, **_label(injection)) for f in findings]
    return out


def compare_set(protection, runs, *, snapshot=None, profile=None):
    """Splits results into controls and injections; each run is {injection, expected, observed}."""
    res = dict(controls=[], injections=[])
    for r in runs:
        item = compare_run(protection, r.get("injection", {}), r.get("expected"), r.get("observed"),
                           snapshot=snapshot, profile=profile)
        res["controls" if item["run"] == "control" else "injections"].append(item)
    return res
