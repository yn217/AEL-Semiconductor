"""docs/47 §9.1 power contract data types (CANDIDATE; schemas/power-contract-candidate.schema.json).

Library only: no record.schema.json/API change. Nothing is inferred: a missing fact is `unknown`, not a default
power sequence, and unresolved references or stale snapshot/profile are reported rather than repaired.
"""
import json
from pathlib import Path

LIST_REFS = {"PowerDomain": {"stateRefs": "PowerState", "retentionRefs": "Retention", "isolationRefs": "Isolation"}}
SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "power-contract-candidate.schema.json"
_validator = None


def _schema_validator():
    global _validator
    if _validator is None:
        from jsonschema import Draft202012Validator
        _validator = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    return _validator


def validate_record(record):
    """Schema findings for one record; an empty list means structurally valid."""
    return [dict(code="SCHEMA", path="/".join(str(p) for p in e.absolute_path), message=e.message)
            for e in _schema_validator().iter_errors(record)]


def unknown_facts(record):
    """Fact fields that are not specified; callers must show these as unknown/not_applicable, never as a value."""
    out = []
    for name, value in record.items():
        if isinstance(value, dict) and value.get("status") in ("unknown", "not_applicable"):
            out.append((name, value["status"]))
        elif name == "guards" and isinstance(value, list):
            out += [("guards[%d]" % i, g["status"]) for i, g in enumerate(value) if g.get("status") != "specified"]
    return out


def check_bundle(records, snapshot_id, profile_id):
    """Cross-record findings: schema, duplicate IDs, snapshot/profile mismatch, dangling or kind-mismatched refs."""
    findings, by_id = [], {}
    for rec in records:
        rid = rec.get("id")
        findings += [dict(f, id=rid) for f in validate_record(rec)]
        if rid in by_id:
            findings.append(dict(code="DUPLICATE_ID", id=rid))
        by_id.setdefault(rid, rec)
        if rec.get("snapshotId") != snapshot_id:
            findings.append(dict(code="SNAPSHOT_MISMATCH", id=rid, expected=snapshot_id, actual=rec.get("snapshotId")))
        if rec.get("profileId") != profile_id:
            findings.append(dict(code="PROFILE_MISMATCH", id=rid, expected=profile_id, actual=rec.get("profileId")))
    for rec in records:
        kind = rec.get("kind")
        refs = [(f, rec.get(f), want) for f, want in LIST_REFS.get(kind, {}).items()]
        if kind == "PowerTransition":
            refs += [(f, rec.get(f), "PowerState") for f in ("from", "to")]
            steps = [s.get("stepId") for s in rec.get("steps", []) if isinstance(s, dict)]
            for s in rec.get("steps", []):
                for dep in s.get("after", []) if isinstance(s, dict) else []:
                    if dep not in steps:
                        findings.append(dict(code="DANGLING_STEP", id=rec.get("id"), field="steps.after", ref=dep))
        for field, value, want in refs:
            for ref in value if isinstance(value, list) else [value]:
                if not isinstance(ref, str):
                    continue
                target = by_id.get(ref)
                if target is None:
                    findings.append(dict(code="DANGLING_REF", id=rec.get("id"), field=field, ref=ref))
                elif target.get("kind") != want:
                    findings.append(dict(code="KIND_MISMATCH", id=rec.get("id"), field=field, ref=ref, expected=want))
    return findings
