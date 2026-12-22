import json
from pathlib import Path

SCOPE_KEYS = ("blackbox", "encrypted", "unexpandedGenerate", "dynamicCall")
_validator = None


def _schema_errors(obj):
    global _validator
    if _validator is None:
        from jsonschema import Draft202012Validator
        path = Path(__file__).resolve().parent / "schemas" / "rtl-intent-extraction-candidate.schema.json"
        _validator = Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))
    return [e.message for e in _validator.iter_errors(obj)]


def check_target(target):
    errors = _schema_errors(target)
    if errors:
        return errors
    if target["parseLevel"] == "elaborated":
        if "elaboratedIrRef" not in target:
            errors.append("elaborated target requires elaboratedIrRef")
        return errors
    if "elaboratedIrRef" in target:
        errors.append("elaboratedIrRef is only valid for elaborated parseLevel")
    if target["instanceRef"] is not None:
        errors.append("syntax-level target must not infer instanceRef")
    for sym in target["symbolRefs"]:
        if sym["widthSource"] == "elaborated":
            errors.append(f"syntax-level target must not claim elaborated width: {sym['name']}")
        if sym["widthSource"] == "unknown" and sym["width"] is not None:
            errors.append(f"width without a source must be null: {sym['name']}")
        if sym["widthSource"] == "syntax_literal" and sym["width"] is None:
            errors.append(f"syntax_literal width is missing: {sym['name']}")
    return errors


def check_candidate(candidate, target):
    errors = _schema_errors(candidate)
    if errors:
        return errors
    gaps = [k for k in SCOPE_KEYS if target["coveredScope"][k] != "absent"]
    if candidate["parseQuality"] == "complete" and (target["parseLevel"] != "elaborated" or gaps):
        errors.append("complete parseQuality requires elaborated target with no uncovered scope")
    if gaps and not candidate["limitations"]:
        errors.append("target scope " + ",".join(gaps) + " must appear in limitations")
    for span in candidate["sourceSpans"]:
        if span["snapshotId"] != target["snapshotId"]:
            errors.append("sourceSpan snapshotId differs from target snapshotId")
        if span["byteEnd"] <= span["byteStart"]:
            errors.append("sourceSpan has empty or reversed range")
    return errors


def select_input(targets):
    elaborated = [t for t in targets if t["parseLevel"] == "elaborated"]
    return elaborated or list(targets)
