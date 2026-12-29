"""Audit declared source-to-model mappings without claiming SV equivalence."""
from formal_solver import type_key

METHODS = {"EXACT", "OVER", "UNDER", "ASSUMED", "UNSUPPORTED", "UNKNOWN"}


def audit(spec):
    manifest = spec.get("translationManifest")
    if manifest is None:
        return dict(status="UNKNOWN", issues=["manifest_missing"], sourceEquivalence="NOT_ESTABLISHED", items=[])
    if not isinstance(manifest, list) or len(manifest) > 4096:
        raise ValueError("Invalid translation manifest")
    types, evidence = spec["types"], spec.get("evidence", {})
    evidence_ids = set(evidence) if isinstance(evidence, dict) else {e.get("id") for e in evidence if isinstance(e, dict)}
    seen, issues, items = set(), [], []
    for entry in manifest:
        if not isinstance(entry, dict):
            raise ValueError("Invalid translation entry")
        symbol, method, refs = entry.get("symbol"), entry.get("method"), entry.get("evidenceRefs")
        if (not isinstance(symbol, str) or symbol not in types or not isinstance(method, str) or method not in METHODS
                or not isinstance(refs, list) or not refs or any(not isinstance(r, str) or r not in evidence_ids for r in refs)):
            raise ValueError("Translation entry requires a typed symbol, method and source evidence")
        if symbol in seen:
            raise ValueError("Duplicate translation symbol")
        seen.add(symbol)
        declared_type = entry.get("type")
        if declared_type is not None and type_key(declared_type) != type_key(types[symbol]):
            issues.append("type_mismatch:" + symbol)
        if declared_type is None:
            issues.append("type_unrecorded:" + symbol)
        if method in {"UNSUPPORTED", "UNKNOWN", "ASSUMED"}:
            issues.append(method.lower() + ":" + symbol)
        if entry.get("sequential") is True:
            for field in ("clock", "reset", "phase"):
                if not isinstance(entry.get(field), str) or not entry[field].strip():
                    issues.append(field + "_unrecorded:" + symbol)
        if not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
            issues.append("reason_unrecorded:" + symbol)
        items.append(dict(entry))
    issues.extend("mapping_missing:" + symbol for symbol in sorted(set(types) - seen))
    return dict(status="INCOMPLETE" if issues else "DECLARED", issues=issues,
                sourceEquivalence="NOT_ESTABLISHED", items=items)


def summary(spec):
    result = audit(spec)
    return dict(status=result["status"], sourceEquivalence=result["sourceEquivalence"],
                issueCount=len(result["issues"]), issues=result["issues"][:100], mappingCount=len(result["items"]))


def result_applicability(spec, result, checked=None):
    """Assess use of a solver result under the declared abstraction direction.

    Even a complete declaration does not establish source equivalence.
    """
    checked = checked if checked is not None else audit(spec)
    methods = {entry["method"] for entry in checked["items"]}
    direction = spec.get("approximation")
    consistent = {
        "EXACT": {"EXACT"},
        "OVER": {"EXACT", "OVER"},
        "UNDER": {"EXACT", "UNDER"},
    }
    declared = (checked["status"] == "DECLARED" and direction in consistent
                and methods <= consistent[direction])
    status = result.get("result")
    usage = "UNDECIDED"
    if declared and status == "UNSAT":
        usage = "MODEL_ONLY" if direction == "UNDER" else "DECLARED_PROOF_CANDIDATE"
    elif declared and status == "SAT":
        usage = ("NEEDS_SOURCE_REPLAY" if direction == "OVER" or result.get("replay") != "CONFIRMED"
                 else "DECLARED_WITNESS_CANDIDATE")
    elif status in ("SAT", "UNSAT"):
        usage = "TRANSLATION_REVIEW_REQUIRED"
    return dict(usage=usage, declaredDirection=direction, translationStatus=checked["status"],
                sourceEquivalence="NOT_ESTABLISHED", unbounded=False)
