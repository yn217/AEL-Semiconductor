"""ECC/Parity/RAS combination exploration (docs/46 §9.3). CANDIDATE contract: docs/46 §9 is an unadopted extension
proposal, so this is a library with no schema/OpenAPI type.

Nothing is inferred: an expectation is only derived from the guarantees the caller declares, scrub x same-line write
without an explicit priority and anything lacking a declared rule are `unknown`, and a candidate is `not_applicable` only
with a reason plus a source anchor. A candidate no obligation covers is `not_explored`, never `not_applicable`.
"""
import itertools

WEIGHTS = ("0", "1", "2", "3+")
SITES = ("data", "check")
OPS = ("read", "write")
STATES = ("explored", "not_explored", "not_applicable", "unknown")
PRIORITIES = (None, "scrub", "write")


def _is_int(value):
    return type(value) is int


def _check_protection(protection):
    for key in ("dataBits", "checkBits"):
        if not _is_int(protection.get(key)) or protection[key] < 0:
            raise ValueError(f"protection.{key} must be a non-negative integer")
    for key in ("guaranteedCorrection", "guaranteedDetection"):
        value = protection.get(key)
        if key not in protection or (value not in (None, "unknown") and (not _is_int(value) or value < 0)):
            raise ValueError(f"protection.{key} must be a non-negative integer or unknown")
    if protection["dataBits"] < 1:
        raise ValueError("protection.dataBits must be positive")
    corr, det = protection["guaranteedCorrection"], protection["guaranteedDetection"]
    if _is_int(corr) and _is_int(det) and corr > det:
        raise ValueError("guaranteedCorrection must not exceed guaranteedDetection")
    if any(_is_int(v) and v > protection["dataBits"] + protection["checkBits"] for v in (corr, det)):
        raise ValueError("guarantee exceeds codeword width")


def expectation(protection, weight):
    """Expected class for an error weight, only from declared guarantees; beyond them the spec says nothing."""
    if weight not in WEIGHTS:
        raise ValueError("weight must be one of " + ", ".join(WEIGHTS))
    _check_protection(protection)
    width = protection["dataBits"] + protection["checkBits"]
    if weight == "0":
        return dict(status="defined", expected="no_injection", reason="control input; observed error state is unknown")
    corr, det = protection["guaranteedCorrection"], protection["guaranteedDetection"]
    if weight == "3+" and width < 3:
        return dict(status="not_applicable", expected=None, reason="weight exceeds codeword width")
    if not _is_int(corr) or not _is_int(det):
        return dict(status="unknown", expected=None, reason="guarantee is undefined")
    if weight == "3+":
        # 3 or more is not generally guaranteed; only a guarantee covering every possible weight decides it.
        if corr >= width:
            return dict(status="defined", expected="corrected")
        if det >= width:
            return dict(status="defined", expected="detected")
        return dict(status="unknown", expected=None, reason="3+ is not generally guaranteed")
    low = int(weight)
    if low > width:
        return dict(status="not_applicable", expected=None, reason="weight exceeds codeword width")
    if low <= corr:
        return dict(status="defined", expected="corrected")
    if low <= det:
        return dict(status="defined", expected="detected")
    return dict(status="unknown", expected=None, reason="outside declared guarantee; not generally guaranteed")


def enumerate_candidates(protection, *, scrub_write_priority=None, reset_rule=None, notification_rule=None,
                         notification_masks=("masked", "unmasked")):
    """Candidate list. The caller-declared rules decide `definition`; missing rules yield `unknown`, never a guess."""
    _check_protection(protection)
    if scrub_write_priority not in PRIORITIES:
        raise ValueError("scrub_write_priority must be scrub, write or None")
    if (not isinstance(notification_masks, (list, tuple)) or not notification_masks
            or not all(isinstance(m, str) and m.strip() for m in notification_masks)
            or len(set(notification_masks)) != len(notification_masks)):
        raise ValueError("notification_masks must contain distinct non-empty strings")
    candidates = []

    def add(axis, key, definition, **extra):
        candidates.append(dict(id=f"RAS-{axis}-{key}", axis=axis, definition=definition, **extra))

    for weight, site, op in itertools.product(WEIGHTS, SITES, OPS):
        if weight == "0" and site == "check":
            continue                      # weight 0 injects no bit; the data variant stands for it
        exp = expectation(protection, weight)
        if op == "write" and exp["expected"] not in (None, "no_injection"):
            exp = dict(status="unknown", expected=None, reason="write-side expectation not specified")
        add("weight", f"{weight}-{site}-{op}", exp["status"], weight=weight, site=site, op=op, expected=exp["expected"],
            **({"reason": exp["reason"]} if "reason" in exp else {}))
    add("scrub_write", "same-line", "defined" if scrub_write_priority else "unknown",
        priority=scrub_write_priority, **({} if scrub_write_priority else {"reason": "priority not specified"}))
    for event in ("reset", "power_restore"):
        add("reset_power", event, "defined" if reset_rule else "unknown",
            **({} if reset_rule else {"reason": "behavior not specified"}))
    for mask in notification_masks:
        add("notification_mask", mask, "defined" if notification_rule else "unknown", mask=mask,
            **({} if notification_rule else {"reason": "notification rule not specified"}))
    return candidates


def map_to_obligations(candidates, obligations, exclusions=()):
    """Per-candidate state. obligations: [{id, candidateRefs}]; exclusions: [{candidateRef, reason, anchorRef}]."""
    ids = {c["id"] for c in candidates}
    covered = {}
    for ob in obligations:
        if not isinstance(ob.get("id"), str) or not isinstance(ob.get("candidateRefs"), list):
            raise ValueError("obligation needs id and candidateRefs")
        for ref in ob["candidateRefs"]:
            if ref not in ids:
                raise ValueError(f"unknown candidate reference: {ref}")
            covered.setdefault(ref, []).append(ob["id"])
    excluded = {}
    for ex in exclusions:
        ref = ex.get("candidateRef")
        if ref not in ids:
            raise ValueError(f"unknown candidate reference: {ref}")
        if not ex.get("reason") or not ex.get("anchorRef"):
            raise ValueError("exclusion needs reason and anchorRef; an unfounded exclusion is forbidden")
        excluded[ref] = ex
    result = []
    for cand in candidates:
        ref = cand["id"]
        if ref in excluded:
            state, extra = "not_applicable", dict(reason=excluded[ref]["reason"], anchorRef=excluded[ref]["anchorRef"])
        elif cand["definition"] == "not_applicable":
            state, extra = "not_applicable", dict(reason=cand.get("reason"))
        elif cand["definition"] == "unknown":
            state, extra = "unknown", dict(reason=cand.get("reason"))
            if ref in covered:
                extra["obligationRefs"] = covered[ref]
        elif ref in covered:
            state, extra = "explored", dict(obligationRefs=covered[ref])
        else:
            state, extra = "not_explored", {}
        axes = dict(applicability="not_applicable" if state == "not_applicable" else "unknown",
                    expectation=cand["definition"], obligation="covered" if ref in covered else "uncovered",
                    reachability="unknown", execution="not_recorded")
        result.append(dict(candidateRef=ref, state=state, axes=axes, **extra))
    return result


def bind_scope(candidates, profile_id, spec_version=None):
    """Stamp candidates with the profile/spec version they were enumerated for (None = unbound)."""
    return [dict(c, profileId=profile_id, specVersion=spec_version) for c in candidates]


def summarize(mapping):
    counts = {state: 0 for state in STATES}
    for item in mapping:
        counts[item["state"]] += 1
    return counts
