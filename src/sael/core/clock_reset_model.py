"""Loader/validator for the docs/40 8.1 clock/reset data types (candidate; undetermined values stay 'unknown')."""

from sael.project.resources import RESOURCE_ROOT
import json
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = RESOURCE_ROOT / "contracts/schemas/clock-reset-domain-candidate.schema.json"
UNKNOWN = "unknown"
_validator = None


def _v():
    global _validator
    if _validator is None:
        _validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf8")))
    return _validator


def load_clock_reset_records(records, snapshot_id, profile_id):
    """Split records into accepted/rejected; snapshot or profile mismatch is rejected, never coerced."""
    accepted, rejected, seen = [], [], set()
    for r in records:
        is_obj = isinstance(r, dict)
        rid = r.get("id") if is_obj else None
        errs = [e.message for e in _v().iter_errors(r)] if is_obj else ["not an object"]
        if not errs:
            # These fields name a single clock or reset signal. The general
            # candidate value schema also accepts numbers and objects, which
            # cannot identify a domain reliably.
            refs = {"ClockDomain": ("clockRef",), "ClockRelation": ("a", "b"),
                    "ResetDomain": ("signalRef",)}.get(r["kind"], ())
            for key in refs:
                if not isinstance(r[key], str) or not r[key].strip():
                    errs.append(f"{key} must be a non-empty reference string or unknown")
            stage_key = {"ResetDomain": "syncStages", "CrossingIntent": "stages"}.get(r["kind"])
            if stage_key:
                stages = r[stage_key]
                minimum = 1 if r["kind"] == "ResetDomain" else 0
                if stages != UNKNOWN and (type(stages) is not int or stages < minimum):
                    errs.append(f"{stage_key} must be an integer >= {minimum} or unknown")
            if r["snapshotId"] != snapshot_id:
                errs.append("snapshot mismatch")
            if r["profileId"] != profile_id:
                errs.append("profile mismatch")
            if rid in seen:
                errs.append("duplicate id")
        if errs:
            rejected.append({"id": rid, "errors": errs})
        else:
            seen.add(rid)
            accepted.append(deepcopy(r))
    return {"records": accepted, "rejected": rejected}


def unknown_fields(record):
    """Fields whose value is the literal 'unknown'; callers must not display them as confirmed."""
    return sorted(k for k, v in record.items() if v == UNKNOWN)
