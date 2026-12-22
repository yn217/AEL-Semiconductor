"""Interrupt / exception data types (docs/45 §9.1). CANDIDATE contract: no record.schema.json / API / DB link.

InterruptSource, Route and ExceptionRule records carry the common fields (id, snapshotId, profileId, instancePath,
sourceAnchorRefs, lifecycle). Nothing is inferred: a field is either a stated value or an explicit state marker
{"state": "unknown" | "undefined" | "notApplicable"}; a missing field is MISSING_FIELD, never a default. Priority is never
ordered here, and unresolved items are reported as unresolved, not as a verdict.
"""
import json
from pathlib import Path

import jsonschema

SCHEMA = json.loads((Path(__file__).resolve().parent / "schemas/interrupt-contract-candidate.schema.json").read_text(encoding="utf8"))
KINDS = {"InterruptSource": "interruptSource", "Route": "route", "ExceptionRule": "exceptionRule"}
FIELDS = {
    "InterruptSource": ("triggerKind", "polarity", "domainRef", "pendingRule", "maskStage", "clearRule", "priorityRef"),
    "Route": ("destinationRef", "aggregationRule", "domainCrossingRef"),
    "ExceptionRule": ("cause", "reportingEvent", "recoveryAction", "sideEffects", "priority"),
}


def _label(record):
    return {k: record[k] for k in ("id", "kind") if isinstance(record, dict) and k in record}


def check_record(record):
    """Structural findings of one record against the candidate schema (empty list = well formed)."""
    if not isinstance(record, dict) or record.get("kind") not in KINDS:
        return [dict(code="UNKNOWN_KIND", **_label(record))]
    schema = {"$ref": "#/$defs/" + KINDS[record["kind"]], "$defs": SCHEMA["$defs"]}
    findings = []
    for error in sorted(jsonschema.Draft202012Validator(schema).iter_errors(record), key=lambda e: list(map(str, e.absolute_path))):
        if error.validator == "required":
            findings.append(dict(code="MISSING_FIELD", field=error.message.split("'")[1], **_label(record)))
        else:
            field = str(error.absolute_path[0]) if error.absolute_path else error.message
            findings.append(dict(code="BAD_FIELD", field=field, **_label(record)))
    return findings


def undetermined(record):
    """Fields holding an explicit unknown/undefined/notApplicable marker, kept apart (never merged into one 'empty')."""
    out = {"unknown": [], "undefined": [], "notApplicable": []}
    for name in FIELDS.get(record.get("kind"), ()):
        value = record.get(name)
        if isinstance(value, dict) and value.get("state") in out:
            out[value["state"]].append(name)
    return out


def check_set(records, *, snapshot_id, profile_id):
    """Findings for a record set against one snapshot/profile: well-formedness, duplicate ids, foreign snapshot/profile,
    dangling references and route back-reference mismatches. Records of another snapshot/profile are never reused."""
    findings, by_id = [], {}
    for record in records:
        findings += check_record(record)
        rid = record.get("id") if isinstance(record, dict) else None
        if rid in by_id:
            findings.append(dict(code="DUPLICATE_ID", id=rid))
        elif isinstance(rid, str):
            by_id[rid] = record
    for record in by_id.values():
        label = _label(record)
        if record.get("snapshotId") != snapshot_id:
            findings.append(dict(code="SNAPSHOT_MISMATCH", found=record.get("snapshotId"), expected=snapshot_id, **label))
        if record.get("profileId") != profile_id:
            findings.append(dict(code="PROFILE_MISMATCH", found=record.get("profileId"), expected=profile_id, **label))
        kind = record.get("kind")
        if kind == "InterruptSource":
            for ref in record.get("routeRefs") or ():
                target = by_id.get(ref)
                if target is None or target.get("kind") != "Route":
                    findings.append(dict(code="ROUTE_REF_UNRESOLVED", ref=ref, **label))
                elif target.get("sourceRef") != record["id"]:
                    findings.append(dict(code="ROUTE_SOURCE_MISMATCH", ref=ref, **label))
            names = ("priorityRef", "domainRef")
        elif kind == "Route":
            source = by_id.get(record.get("sourceRef"))
            if source is None or source.get("kind") != "InterruptSource":
                findings.append(dict(code="SOURCE_REF_UNRESOLVED", ref=record.get("sourceRef"), **label))
            elif record["id"] not in (source.get("routeRefs") or ()):
                findings.append(dict(code="ROUTE_NOT_LISTED_BY_SOURCE", ref=record["sourceRef"], **label))
            names = ("destinationRef", "domainCrossingRef")
        else:
            names = ()
        for name in names:
            ref = record.get(name)
            if isinstance(ref, str) and ref not in by_id:
                findings.append(dict(code="REF_UNRESOLVED", field=name, ref=ref, **label))
    return findings
