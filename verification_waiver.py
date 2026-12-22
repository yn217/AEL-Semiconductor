"""Candidate contract for docs/65 9.1 (WaiverScope, RiskRecord). Not part of the canonical schema v1."""
import json
from datetime import timezone
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

import model_loader as loader

SCHEMA = Path(__file__).resolve().parent / "schemas/verification-waiver-candidate.schema.json"


@lru_cache(maxsize=1)
def validators():
    schema = json.loads(SCHEMA.read_text("utf8"))
    return {name: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]})
            for name in ("waiverScope", "riskRecord")}


def validate(name, obj):
    """Raise ValueError for a schema violation or an unparsable expiresAt."""
    error = next(validators()[name].iter_errors(obj), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message[:240]}")
    if name == "riskRecord":
        try:
            loader.timestamp(obj["expiresAt"])
        except ValueError as exc:
            raise ValueError("$.expiresAt: not a date-time") from exc


def evaluate(scope, risk, subject, now, *, approved=False, assumptions_confirmed=False):
    """Return {state, effect}. Anything not proven stays unknown or leaves the original result untouched.

    subject: {entityRef, ruleId, profileId, subjectDigest, instanceRef?, metricKind?} of the item under check.
    now: timezone-aware datetime, compared in UTC. approved: approvalRef resolved to an approved Review.
    """
    validate("waiverScope", scope)
    validate("riskRecord", risk)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    for key in ("ruleId", "entityRef", "profileId"):
        if subject.get(key) != scope[key]:
            return {"state": "scope_mismatch:" + key, "effect": "none"}
    for key in ("instanceRef", "metricKind"):
        if key in scope and subject.get(key) != scope[key]:
            return {"state": "scope_mismatch:" + key, "effect": "none"}
    if subject.get("subjectDigest") != scope["subjectDigest"]:
        return {"state": "reapproval_required", "effect": "none"}
    if now.astimezone(timezone.utc) >= loader.timestamp(risk["expiresAt"]).astimezone(timezone.utc):
        return {"state": "expired", "effect": "none"}
    if not approved:
        return {"state": "unapproved", "effect": "none"}
    category = risk["category"]
    if category == "not_applicable":
        return {"state": "valid", "effect": "exclude_from_denominator"}
    if category == "unreachable" and not assumptions_confirmed:
        return {"state": "unknown", "effect": "none"}
    return {"state": "valid", "effect": "risk_accepted"}
