"""ECC/Parity/RAS analysis rules (docs/46 §9.2). CANDIDATE contract: docs/46 §9 is an unadopted extension proposal, so
this is a library with no schema/OpenAPI type. Nothing is inferred from codeKind or RTL: a guarantee exists only when the
Protection record states it, and missing evidence yields "unknown" instead of a verdict.

Codeword layout: positions 0..dataBits-1 are data bits, dataBits..dataBits+checkBits-1 are check bits.
Guarantee fields are the largest error weight guaranteed corrected/detected (int) or None when unspecified.
"""

CLASSIFICATIONS = ("no_error", "corrected", "detected_uncorrectable", "outside_guarantee")
POINTS = ("before_store", "after_store")
ASPECTS = ("correction", "detection", "notification", "dataReturn", "scrubWriteback", "retry", "poison", "irq")
PRIORITIES = (None, "scrub", "write")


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
        if value is None:
            findings.append(dict(code="GUARANTEE_UNSPECIFIED", field=key, **label))
        elif not _int(value) or value < 0:
            findings.append(dict(code="BAD_GUARANTEE", field=key, **label))
    corr, det = protection.get("guaranteedCorrection"), protection.get("guaranteedDetection")
    if _int(corr) and _int(det) and corr > det:
        findings.append(dict(code="CORRECTION_EXCEEDS_DETECTION", **label))
    return findings


def check_injection(protection, injection):
    """Injection point and bit/weight checks. Returns (findings, weight, bitKinds); weight is the distinct flipped count."""
    findings, label = [], _label(injection)
    if injection.get("targetRef") not in (protection.get("protectedRefs") or []):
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
    kinds = sorted({"data" if p < data else "check" for p in positions})
    return findings, len(set(positions)), kinds


def guarantee_for_weight(protection, weight):
    """no_error / corrected / detected_uncorrectable / outside_guarantee / unknown, strictly from the stated guarantees."""
    if not _int(weight) or weight < 0:
        return "unknown"
    if weight == 0:
        return "no_error"
    corr, det = protection.get("guaranteedCorrection"), protection.get("guaranteedDetection")
    if not _int(corr) or not _int(det):
        return "unknown"
    if weight <= corr:
        return "corrected"
    if weight <= det:
        return "detected_uncorrectable"
    return "outside_guarantee"


def check_error_classes(protection, error_classes, weight=None):
    """Syndrome-to-classification table: valid vocabulary, no conflicting duplicates, and (when a weight is given)
    agreement with the stated guarantee. Outside the guarantee any class is unspecified, so no mismatch is reported."""
    findings, seen = [], {}
    for entry in error_classes:
        label = _label(entry)
        syndrome, cls = entry.get("syndromeClass"), entry.get("classification")
        if syndrome is None:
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
                if entry.get("weight") == weight and entry.get("classification") in CLASSIFICATIONS \
                        and entry["classification"] != expected:
                    findings.append(dict(code="SYNDROME_CLASS_MISMATCH", syndromeClass=entry.get("syndromeClass"),
                                         expected=expected, actual=entry["classification"], **_label(entry)))
    return findings


def scrub_write_priority(priority):
    """Scrub write-back vs a same-line write: undefined unless the spec states the priority (RAS-D04)."""
    if priority not in PRIORITIES:
        raise ValueError("priority must be one of %r" % (PRIORITIES,))
    return dict(status="undefined", winner=None) if priority is None else dict(status="defined", winner=priority)


def evaluate_case(protection, injection, error_classes=(), expectations=None, observed=None, observe_point=None):
    """One fault-injection case. Each aspect (correction, detection, notification, dataReturn, scrubWriteback, retry,
    poison, irq) is judged separately: expected value from `expectations`, compared with `observed` when supplied.
    Absent expectation -> unknown; observation compared only against a stated expectation."""
    expectations, observed = expectations or {}, observed or {}
    findings = check_protection(protection)
    inj_findings, weight, kinds = check_injection(protection, injection)
    findings += inj_findings
    if observe_point is not None and injection.get("point") in POINTS and observe_point != injection["point"]:
        findings.append(dict(code="INJECTION_OBSERVATION_MISMATCH", injected=injection["point"], observed=observe_point))
    findings += check_error_classes(protection, list(error_classes), weight)
    guarantee = guarantee_for_weight(protection, weight) if weight is not None else "unknown"
    aspects = {}
    for name in ASPECTS:
        if expectations.get(name) is None:
            aspects[name] = dict(status="unknown", reason="no expectation stated")
        elif name not in observed:
            aspects[name] = dict(status="unchecked", expected=expectations[name])
        else:
            same = observed[name] == expectations[name]
            aspects[name] = dict(status="match" if same else "mismatch", expected=expectations[name], actual=observed[name])
    if guarantee == "outside_guarantee":
        scope = "outside_guarantee"
    elif guarantee == "unknown":
        scope = "unknown"
    else:
        scope = "judged"
    failing = ("SYNDROME_CLASS_MISMATCH", "SYNDROME_CONFLICT", "INJECTION_OBSERVATION_MISMATCH", "TARGET_NOT_PROTECTED")
    if any(a["status"] == "mismatch" for a in aspects.values()) or any(f["code"] in failing for f in findings):
        verdict = "fail"
    elif scope == "judged" and all(a["status"] == "match" for a in aspects.values()):
        verdict = "pass"
    else:
        verdict = "unknown"
    return dict(guarantee=guarantee, weight=weight, bitKinds=kinds, scope=scope, aspects=aspects,
                findings=findings, verdict=verdict)
