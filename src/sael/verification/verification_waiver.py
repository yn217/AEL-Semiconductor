"""docs/65 waiver helpers: candidate contract for 9.1 (WaiverScope, RiskRecord; not part of canonical schema v1)
and 9.2 validity rules (pure functions)."""

from sael.project.resources import RESOURCE_ROOT
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

import model_loader as loader

SCHEMA = RESOURCE_ROOT / "contracts/schemas/verification-waiver-candidate.schema.json"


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
    return {"state": "valid", "effect": "risk_accepted" if category == "known_defect" else "none"}


def canonical_diagnostic_waiver_valid(waiver, target_digest, profile, now, review):
    """Validate a canonical diagnostic waiver against its current, resolved review."""
    if not isinstance(review, dict) or review.get("decision") != "approved":
        return False
    if waiver.get("lifecycle") == "deprecated" or waiver.get("profileId") != profile:
        return False
    risk = (waiver.get("extensions") or {}).get("risk") or {}
    # A risk acceptance or tool limitation cannot suppress a diagnostic as an applicability waiver.
    if not isinstance(risk, dict) or risk.get("category") not in (None, "not_applicable"):
        return False
    start, end = parse_utc(waiver.get("reviewedAt")), parse_utc(waiver.get("expiresAt"))
    return bool(target_digest and waiver.get("targetDigest") == target_digest and now.tzinfo is not None
                and start and end and start <= now.astimezone(timezone.utc) < end)


CATEGORIES = ("not_applicable", "unreachable", "known_defect", "tool_limitation")
REQUIRED = ("id", "ruleId", "targetId", "targetDigest", "profileId", "revision", "expiresAt")


def parse_utc(text):
    if not isinstance(text, str) or not text:
        return None
    try:
        value = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    except ValueError:
        return None
    if value.tzinfo is None:
        return None
    return value.astimezone(timezone.utc)


def _result(waiver, state, reasons, reapproval=False):
    return {"waiverId": waiver.get("id"), "category": waiver.get("category"),
            "state": state, "reasons": reasons, "reapprovalRequired": reapproval}


def check_waiver(waiver, target, now, approvals=()):
    """state: valid | invalid | expired | unknown. `now` must be tz-aware (fixed reference time)."""
    if not isinstance(waiver, dict):
        return _result({}, "unknown", ["waiver_not_object"])
    if not isinstance(target, dict):
        return _result(waiver, "unknown", ["target_unavailable"])
    missing = [k for k in REQUIRED if waiver.get(k) in (None, "")]
    if missing:
        state = "unknown" if missing == ["expiresAt"] else "invalid"
        return _result(waiver, state, ["missing:" + k for k in missing])
    if not isinstance(now, datetime) or now.tzinfo is None:
        return _result(waiver, "unknown", ["reference_time_not_utc"])
    category = waiver.get("category")
    if category not in CATEGORIES:
        return _result(waiver, "unknown", ["category_unknown"])
    expires = parse_utc(waiver["expiresAt"])
    if expires is None:
        return _result(waiver, "invalid", ["expiresAt_unparseable"])
    reasons, reapproval = [], False
    if waiver["targetId"] != target.get("id"):
        reasons.append("target_id_mismatch")
    if waiver["ruleId"] != target.get("ruleId"):
        reasons.append("rule_mismatch")
    if waiver["profileId"] != target.get("profileId"):
        reasons.append("profile_mismatch")
    if waiver["targetDigest"] != target.get("digest"):
        reasons.append("semantic_digest_changed")
        reapproval = True
    if target.get("instanceRef") is not None and waiver.get("instanceRef") != target["instanceRef"]:
        reasons.append("instance_mismatch")
    if waiver.get("instanceRef") is not None and waiver["instanceRef"] not in target.get("instances", ()):
        reasons.append("instance_missing")
    if waiver.get("metricKind") is not None and waiver["metricKind"] != target.get("metricKind"):
        reasons.append("metric_mismatch")
    refs = waiver.get("evidenceRefs")
    if refs is not None and not set(refs) <= set(target.get("evidenceIds", ())):
        reasons.append("evidence_lost")
        reapproval = True
    if "assumptionDigest" in waiver and waiver["assumptionDigest"] != target.get("assumptionDigest"):
        reasons.append("assumption_changed")
        reapproval = True
    ok = [a for a in approvals if waiver.get("approvalRef") and a.get("id") == waiver.get("approvalRef")
          and a.get("status") == "approved" and a.get("waiverId") == waiver["id"]
          and a.get("revision") == waiver["revision"] and a.get("approver")
          and a.get("category") == category
          and all(a.get(k, waiver.get(k)) == waiver.get(k)
                  for k in ("targetId", "targetDigest", "profileId", "ruleId"))]
    # A referenced approval cannot override a later revocation or rejection.
    # Without reliable ordering, conflicting decisions remain unapproved.
    conflicts = [a for a in approvals if a.get("waiverId") == waiver["id"]
                 and a.get("revision") == waiver["revision"]
                 and a.get("status") in ("rejected", "revoked", "superseded")]
    if ok and conflicts:
        approved_at = parse_utc(ok[0].get("reviewedAt"))
        if len(ok) != 1 or not approved_at or any(
                not (stamp := parse_utc(a.get("reviewedAt"))) or stamp >= approved_at
                for a in conflicts):
            ok = []
    if len(ok) > 1:
        ok = []
    if ok and "reviewedAt" in ok[0]:
        reviewed = parse_utc(ok[0]["reviewedAt"])
        if reviewed is None or reviewed > now.astimezone(timezone.utc):
            ok = []
    if not ok:
        reasons.append("approval_missing")
    if reasons:
        return _result(waiver, "invalid", reasons, reapproval)
    if category == "unreachable":
        gaps = []
        if not waiver.get("assumptionDigest") or not target.get("assumptionDigest"):
            gaps.append("unreachable_assumption_missing")
        if not waiver.get("evidenceRefs"):
            gaps.append("unreachable_evidence_missing")
        proof = target.get("reachabilityProof") or {}
        if not isinstance(proof, dict) or not (proof.get("status") == "unreachable" and proof.get("complete") is True
                and proof.get("targetId") == waiver["targetId"] and proof.get("ruleId") == waiver["ruleId"]
                and proof.get("profileId") == waiver["profileId"] and proof.get("targetDigest") == waiver["targetDigest"]
                and proof.get("assumptionDigest") == waiver.get("assumptionDigest")
                and proof.get("evidenceRef") in (waiver.get("evidenceRefs") or [])):
            gaps.append("unreachable_proof_scope_unverified")
        if gaps:
            return _result(waiver, "unknown", gaps)
    if now.astimezone(timezone.utc) >= expires:
        return _result(waiver, "expired", ["expired"])
    result = _result(waiver, "valid", [])
    result["checkedAt"] = now.astimezone(timezone.utc).isoformat()
    result["validationScope"] = {k: waiver[k] for k in
        ("targetId", "ruleId", "profileId", "targetDigest", "instanceRef", "metricKind", "assumptionDigest",
         "revision", "expiresAt", "approvalRef", "category")
        if k in waiver}
    result["validationScope"]["evidenceRefs"] = list(waiver.get("evidenceRefs") or [])
    return result


def apply_waivers(items, checked, *, now=None):
    """Apply only to items still matching the checked target and evidence."""
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    by_target = {}
    for waiver, res in checked:
        by_target.setdefault(waiver["targetId"], []).append((waiver, res))
    rows, excluded = [], 0
    for item in items:
        row = {"id": item["id"], "status": item["status"], "excluded": False,
               "riskAccepted": False, "waiverStates": []}
        for waiver, res in by_target.get(item["id"], ()):
            row["waiverStates"].append({"waiverId": res["waiverId"], "category": res["category"],
                                        "state": res["state"], "reasons": res["reasons"]})
            if res["state"] != "valid":
                continue
            checked_at, expires = parse_utc(res.get("checkedAt")), parse_utc(waiver.get("expiresAt"))
            if not checked_at or not expires or not checked_at <= now.astimezone(timezone.utc) < expires:
                continue
            scope = res.get("validationScope") or {}
            if res.get("waiverId") != waiver.get("id") or res.get("category") != waiver.get("category"):
                continue
            if any(scope.get(k) != waiver.get(k) for k in
                   ("targetId", "ruleId", "profileId", "targetDigest", "instanceRef", "metricKind",
                    "assumptionDigest", "revision", "expiresAt", "approvalRef", "category")):
                continue
            if scope.get("evidenceRefs") != list(waiver.get("evidenceRefs") or []):
                continue
            expected = {"targetId": "id", "ruleId": "ruleId", "profileId": "profileId",
                        "targetDigest": "digest", "assumptionDigest": "assumptionDigest"}
            if any(not scope.get(k) or scope[k] != item.get(v)
                   for k, v in expected.items() if k != "assumptionDigest"):
                continue
            if "assumptionDigest" in scope and scope["assumptionDigest"] != item.get("assumptionDigest"):
                continue
            if not set(scope.get("evidenceRefs") or []) <= set(item.get("evidenceIds") or []):
                continue
            if any(waiver.get(key) is not None and waiver[key] != item.get(key) for key in ("instanceRef", "metricKind")):
                continue
            if res["category"] == "not_applicable":
                row["excluded"] = True
            elif res["category"] == "known_defect":
                row["riskAccepted"] = True
        excluded += row["excluded"]
        rows.append(row)
    return {"rows": rows, "denominatorBefore": len(items), "denominatorAfter": len(items) - excluded,
            "excluded": excluded, "riskAccepted": sum(r["riskAccepted"] for r in rows)}
