"""Interrupt / exception data types (docs/45 §9.1). CANDIDATE contract: no record.schema.json / API / DB link.

InterruptSource, Route and ExceptionRule records carry the common fields (id, snapshotId, profileId, instancePath,
sourceAnchorRefs, lifecycle). Nothing is inferred: a field is either a stated value or an explicit state marker
{"state": "unknown" | "undefined" | "notApplicable"}; a missing field is MISSING_FIELD, never a default. Priority is never
ordered here, and unresolved items are reported as unresolved, not as a verdict.

No inference in the route/event semantics either (docs/45 §9.1, §9.2, §9.4, §9.5): a missing maskStage, clearRule or priority yields
`unknown`/`undefined`; route/observe rows carry the anchorRef/span of their source.
"""

from sael.project.resources import RESOURCE_ROOT
import json
from pathlib import Path

import jsonschema

import csr_model

SCHEMA = json.loads((RESOURCE_ROOT / "contracts/schemas/interrupt-contract-candidate.schema.json").read_text(encoding="utf8"))
KINDS = {"InterruptSource": "interruptSource", "Route": "route", "ExceptionRule": "exceptionRule"}
FIELDS = {
    "InterruptSource": ("triggerKind", "polarity", "domainRef", "pendingRule", "maskStage", "clearRule", "priorityRef", "routeRefs"),
    "Route": ("destinationRef", "aggregationRule", "domainCrossingRef"),
    "ExceptionRule": ("cause", "reportingEvent", "recoveryAction", "sideEffects", "priority"),
}


def _label(record):
    return {k: record[k] for k in ("id", "kind") if isinstance(record, dict) and k in record}


def check_record(record):
    """Structural findings of one record against the candidate schema (empty list = well formed)."""
    if not isinstance(record, dict) or not isinstance(record.get("kind"), str) or record["kind"] not in KINDS:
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


def _route_refs(record):
    refs = record.get("routeRefs")
    return refs if isinstance(refs, list) else None


def check_set(records, *, snapshot_id, profile_id, anchor_ids, retired_ids=frozenset()):
    """Findings for a record set against one snapshot/profile: well-formedness, duplicate ids, reused retired ids, foreign
    snapshot/profile, unresolved sourceAnchorRefs, dangling references and route back-reference mismatches. Records of
    another snapshot/profile are never reused. An unknown routeRefs state cannot prove a missing back-reference."""
    findings, by_id, duplicates = [], {}, set()
    for record in records:
        errors = check_record(record)
        findings += errors
        rid = record.get("id") if isinstance(record, dict) else None
        if errors or not isinstance(rid, str):
            continue  # malformed references must never enter the resolution index
        if rid in retired_ids:
            findings.append(dict(code="ID_REUSED", id=rid))
            continue
        if rid in by_id:
            findings.append(dict(code="DUPLICATE_ID", id=rid))
            duplicates.add(rid)
        elif isinstance(rid, str):
            by_id[rid] = record
    for rid in duplicates:
        by_id.pop(rid, None)  # an ambiguous identity cannot resolve a reference
    scoped = {rid: record for rid, record in by_id.items()
              if record.get("snapshotId") == snapshot_id and record.get("profileId") == profile_id}
    for record in by_id.values():
        label = _label(record)
        if record.get("snapshotId") != snapshot_id:
            findings.append(dict(code="SNAPSHOT_MISMATCH", found=record.get("snapshotId"), expected=snapshot_id, **label))
        if record.get("profileId") != profile_id:
            findings.append(dict(code="PROFILE_MISMATCH", found=record.get("profileId"), expected=profile_id, **label))
        for anchor in record["sourceAnchorRefs"]:
            if anchor not in anchor_ids:
                findings.append(dict(code="REF_UNRESOLVED", field="sourceAnchorRefs", ref=anchor, **label))
        if record["id"] not in scoped:
            continue  # foreign records cannot resolve current references
        kind = record.get("kind")
        if kind == "InterruptSource":
            for ref in _route_refs(record) or ():
                target = scoped.get(ref)
                if target is None or target.get("kind") != "Route":
                    findings.append(dict(code="ROUTE_REF_UNRESOLVED", ref=ref, **label))
                elif target["instancePath"] != record["instancePath"]:
                    findings.append(dict(code="ROUTE_INSTANCE_MISMATCH", ref=ref, **label))
                elif target.get("sourceRef") != record["id"]:
                    findings.append(dict(code="ROUTE_SOURCE_MISMATCH", ref=ref, **label))
            names = ("priorityRef", "domainRef")
        elif kind == "Route":
            source = scoped.get(record.get("sourceRef"))
            if source is None or source.get("kind") != "InterruptSource":
                findings.append(dict(code="SOURCE_REF_UNRESOLVED", ref=record.get("sourceRef"), **label))
            elif source["instancePath"] != record["instancePath"]:
                findings.append(dict(code="SOURCE_INSTANCE_MISMATCH", ref=record.get("sourceRef"), **label))
            elif _route_refs(source) is not None and record["id"] not in _route_refs(source):
                findings.append(dict(code="ROUTE_NOT_LISTED_BY_SOURCE", ref=record["sourceRef"], **label))
            names = ("destinationRef", "domainCrossingRef")
        else:
            names = ()
        for name in names:
            ref = record.get(name)
            if isinstance(ref, str) and ref not in scoped:
                findings.append(dict(code="REF_UNRESOLVED", field=name, ref=ref, **label))
    return findings

RECORD_SCHEMA_PATH = RESOURCE_ROOT / "contracts/schemas/record.schema.json"


def common_field_conformance(record_schema=None):
    """Compare the candidate's common fields (id, profileId, instancePath, sourceAnchorRefs item, lifecycle) with the
    definitions in schemas/record.schema.json. Returns findings (empty = same definition). Cardinality (minItems) of
    sourceAnchorRefs is reported separately by `anchor_cardinality_difference`, not treated as a mismatch."""
    if record_schema is None:
        record_schema = json.loads(RECORD_SCHEMA_PATH.read_text(encoding="utf8"))
    ref, rec = SCHEMA["$defs"], record_schema["$defs"]
    table = rec["decisionTable"]["properties"]
    candidate = ref["interruptSource"]["properties"]
    pairs = [
        ("id", ref["id"], rec["id"]),
        ("profileId", ref["profile"], rec["profile"]),
        ("lifecycle", candidate["lifecycle"], table["lifecycle"]),
        ("instancePath", candidate["instancePath"], table["instancePath"]),
        ("sourceAnchorRefs.items", candidate["sourceAnchorRefs"]["items"], {"$ref": "#/$defs/id"}),
    ]
    findings = []
    for name, ours, theirs in pairs:
        if ours != theirs:
            findings.append(dict(code="COMMON_FIELD_DIFFERS", field=name, candidate=ours, record=theirs))
    for kind, name in KINDS.items():
        props = ref[name]["properties"]
        for field in ("id", "profileId", "lifecycle", "instancePath", "sourceAnchorRefs"):
            if props[field] != candidate[field]:
                findings.append(dict(code="COMMON_FIELD_INCONSISTENT", field=field, kind=kind))
        if "snapshotId" not in ref[name]["required"] or "profileId" not in ref[name]["required"]:
            findings.append(dict(code="SNAPSHOT_PROFILE_NOT_REQUIRED", kind=kind))
    return findings


def anchor_cardinality_difference(record_schema=None):
    """minItems of sourceAnchorRefs: candidate vs record.schema.json (a difference is reported, not judged)."""
    if record_schema is None:
        record_schema = json.loads(RECORD_SCHEMA_PATH.read_text(encoding="utf8"))
    ours = SCHEMA["$defs"]["interruptSource"]["properties"]["sourceAnchorRefs"].get("minItems")
    theirs = record_schema["$defs"]["decisionTable"]["properties"]["sourceAnchorRefs"].get("minItems")
    return dict(candidate=ours, record=theirs, differs=ours != theirs)


TRIGGERS = ("edge", "level")
MASK_STAGES = ("pending", "notify")


def _anchor_label(record):
    return {k: record[k] for k in ("id", "anchorRef", "span") if k in record}


def _lookup(index, ref):
    return index.get(ref) if isinstance(ref, str) else None


def route_view(sources, routes, csr_fields=(), destinations=()):
    """Source -> CSR -> destination rows. A dangling or non-id reference is `unknown` with the missing ref named."""
    src = {s.get("id"): s for s in sources}
    csr_by_id = {c.get("id"): c for c in csr_fields}
    dst = {d.get("id"): d for d in destinations}
    rows = []
    for route in routes:
        missing = []
        source = _lookup(src, route.get("sourceRef"))
        if source is None:
            missing.append(dict(kind="source", ref=route.get("sourceRef")))
        dest = _lookup(dst, route.get("destinationRef"))
        if dest is None:
            missing.append(dict(kind="destination", ref=route.get("destinationRef")))
        csr_ref = route.get("csrRef")
        csr = _lookup(csr_by_id, csr_ref) if csr_ref is not None else None
        if csr_ref is not None and csr is None:
            missing.append(dict(kind="csr", ref=csr_ref))
        rows.append(dict(
            route=_anchor_label(route),
            source=_anchor_label(source) if source else None,
            csr=_anchor_label(csr) if csr else None,
            destination=_anchor_label(dest) if dest else None,
            status="unknown" if missing or csr_ref is None else "resolved",
            missing=missing,
            csrDeclared=csr_ref is not None,
        ))
    return rows


def observe(source, pending, mask, event, clear=False):
    """One step for one source. Returns raw/pending/mask/irq as separate observations (docs/45 §9.2)."""
    if source.get("triggerKind") not in TRIGGERS:
        return dict(status="unknown", reason="triggerKind", raw=bool(event), pending=None, mask=mask, irq=None)
    if not isinstance(source.get("pendingRule"), str):
        return dict(status="unknown", reason="pendingRule", raw=bool(event), pending=None, mask=mask, irq=None)
    stage = source.get("maskStage")
    if stage not in MASK_STAGES:
        return dict(status="unknown", reason="maskStage", raw=bool(event), pending=None, mask=mask, irq=None)
    for name, value in (("pending", pending), ("mask", mask), ("event", event)):
        if not isinstance(value, bool):
            return dict(status="unknown", reason=name, raw=None, pending=None, mask=None, irq=None)
    if clear and not isinstance(source.get("clearRule"), str):
        return dict(status="unknown", reason="clearRule", raw=event, pending=None, mask=mask, irq=None)
    raw = event
    gen = raw and not (mask and stage == "pending")
    if clear and gen:
        race = csr_model.sw_hw_race(int(pending), True, True, source.get("priority"))
        if race["status"] == "undefined":
            return dict(status="undefined", reason="clear_set_priority", raw=raw, pending=None, mask=mask, irq=None)
        nxt = bool(race["next"])
    elif clear:
        nxt = False
    else:
        nxt = bool(pending) or gen
    return dict(status="ok", reason=None, raw=raw, pending=nxt, mask=mask, irq=nxt and not mask)


def level_renotify(source):
    """IRQ-D04: re-notification of a level source after clear is only defined when stated."""
    if source.get("triggerKind") != "level":
        return dict(status="not_applicable")
    rule = source.get("clearRule")
    if rule in ("renotify", "no_renotify"):
        return dict(status="defined", renotify=rule == "renotify")
    return dict(status="undefined", reason="level re-notification not specified")


def other_source_held(pendings, cleared_id):
    """IRQ-D05: clearing one source must keep other sources' pending bits."""
    return {k: (False if k == cleared_id else v) for k, v in pendings.items()}
