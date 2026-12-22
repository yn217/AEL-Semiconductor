"""ReleaseDecision for the proposed docs/100 section 8.5 contract.

The Core only produces not_ready / ready_for_review. approved and rejected are
recorded solely from an explicit, identified human action. History is append-only.
"""
import hashlib
import json
import re
from release_gate import scope_digest, identified_human_approval

DECISIONS = ("not_ready", "ready_for_review", "approved", "rejected")


def gate_digest(gate_result):
    """Digest of the gate outcome so a changed result invalidates old decisions."""
    payload = {"decision": gate_result.get("decision"),
               "blockers": sorted((str(b.get("code")), str(b.get("target"))) for b in gate_result.get("blockers", []))}
    return hashlib.sha256(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf8")).hexdigest()


def _refs(values, name):
    if not isinstance(values, list) or any(not isinstance(v, str) or not v for v in values) or len(set(values)) != len(values):
        raise ValueError(f"{name} must be a list of unique non-empty strings")
    return sorted(values)


def _time(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)", value):
        raise ValueError("decidedAt must be an ISO 8601 timestamp with offset")
    return value


def compute_decision(scope, gate_result, decided_at, risk_refs=()):
    """Core-derived decision: never approved or rejected."""
    if (not isinstance(gate_result, dict) or gate_result.get("decision") not in ("not_ready", "ready_for_review")
            or not isinstance(gate_result.get("blockers"), list)):
        raise ValueError("Unrecognized gate result")
    blockers = gate_result["blockers"]
    if gate_result["decision"] == "ready_for_review" and blockers:
        raise ValueError("Inconsistent gate result")
    unresolved = sorted({f"{b.get('code')}:{b.get('target')}" for b in blockers})
    return {"scopeDigest": scope_digest(scope), "gateDigest": gate_digest(gate_result),
            "decision": gate_result["decision"], "reviewerRefs": [],
            "unresolvedRefs": unresolved, "riskRefs": _refs(list(risk_refs), "riskRefs"),
            "decidedAt": _time(decided_at)}


def current(history):
    return history[-1] if history else None


def recompute(history, scope, gate_result, decided_at, risk_refs=()):
    """Return a new history. A version change appends a fresh Core decision;
    earlier entries (including an approval) are kept unchanged but no longer current."""
    new = compute_decision(scope, gate_result, decided_at, risk_refs)
    last = current(history)
    if (last and last["scopeDigest"] == new["scopeDigest"] and last["gateDigest"] == new["gateDigest"]
            and last["decision"] in ("approved", "rejected")):
        return list(history)
    if last and all(last[k] == new[k] for k in ("scopeDigest", "gateDigest", "decision", "unresolvedRefs", "riskRefs")):
        return list(history)
    return list(history) + [new]


def record_human_decision(history, scope, gate_result, outcome, reviewer_record, decided_at):
    """Append approved/rejected from an explicit human action bound to the current digests."""
    if outcome not in ("approved", "rejected"):
        raise ValueError("outcome must be approved or rejected")
    history = recompute(history, scope, gate_result, decided_at)
    last = current(history)
    identified = (isinstance(reviewer_record, dict) and reviewer_record.get("provenance") == "human_approval"
                  and reviewer_record.get("reviewerType") == "human"
                  and reviewer_record.get("result") == outcome
                  and isinstance(reviewer_record.get("reviewerId"), str) and bool(reviewer_record["reviewerId"].strip()))
    if not identified:
        raise ValueError("An identified human reviewer action is required")
    if reviewer_record.get("scopeDigest") != last["scopeDigest"] or reviewer_record.get("gateDigest") != last["gateDigest"]:
        raise ValueError("Reviewer action is bound to a different scope or gate result")
    if outcome == "approved" and last["decision"] != "ready_for_review":
        raise ValueError("Only a ready_for_review decision can be approved")
    if last["decision"] in ("approved", "rejected"):
        raise ValueError("Current decision is already final for these digests")
    return history + [dict(last, decision=outcome, reviewerRefs=[reviewer_record["reviewerId"]], decidedAt=_time(decided_at))]
