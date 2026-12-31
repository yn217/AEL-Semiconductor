"""Conservative cross-version coverage preview with obligation scope checks."""
from copy import deepcopy
from hashlib import sha256
import json

from .coverage_delta import compare

SCOPE = ("project", "profile", "instance", "metricKind", "toolVersion", "runPlan",
         "instrumentation", "samplePolicy", "aggregation")


def compare_scoped(baseline, candidate):
    """Compare stable members only when measurement scope and obligations agree.

    Snapshot and manifest identities are retained as version labels. They may
    differ between sides. No hit is copied between definitions or obligations.
    """
    sides = [deepcopy(baseline), deepcopy(candidate)]
    blocked = []
    old_members = {m["id"]: m for m in baseline["members"]}
    new_members = {m["id"]: m for m in candidate["members"]}
    obligation_changes = []
    applicability = {
        "baseline": sorted(m["id"] for m in baseline["members"] if m.get("kind") == "not_applicable"),
        "candidate": sorted(m["id"] for m in candidate["members"] if m.get("kind") == "not_applicable"),
    }
    for mid in sorted(old_members.keys() & new_members.keys()):
        old_refs, new_refs = (m.get("obligationRefs") for m in (old_members[mid], new_members[mid]))
        if (isinstance(old_refs, list) and isinstance(new_refs, list) and old_refs and new_refs and
                all(isinstance(r, str) and r.strip() for r in old_refs + new_refs)):
            if (set(old_refs) != set(new_refs) or
                    old_members[mid].get("obligationDigest") != new_members[mid].get("obligationDigest")):
                obligation_changes.append(mid)
    for label, side in zip(("baseline", "candidate"), sides):
        scope = side.get("scope") or {}
        for field in SCOPE:
            if not isinstance(scope.get(field), str) or not scope[field].strip():
                blocked.append("scope_missing:" + label + "." + field)
        if not side.get("manifestDigest") or not side.get("snapshotId"):
            blocked.append("version_identity_missing:" + label)
        for member in side["members"]:
            if member.get("kind") not in ("normal", "ignore", "illegal", "not_applicable"):
                raise ValueError("coverage member kind must be explicit")
            if member["kind"] == "not_applicable":
                # The base evaluator treats non-normal members as excluded.
                member["kind"] = "ignore"
            obligations = member.get("obligationRefs")
            digest = member.get("definitionDigest")
            obligation_digest = member.get("obligationDigest")
            if (not isinstance(digest, str) or not digest.strip() or
                    not isinstance(obligation_digest, str) or not obligation_digest.strip() or
                    not isinstance(obligations, list) or not obligations or
                    any(not isinstance(r, str) or not r.strip() for r in obligations)):
                member["definitionDigest"] = None
            else:
                # The comparison identity includes obligation membership.
                payload = [digest, sorted(set(obligations)), obligation_digest]
                member["definitionDigest"] = sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
    for field in SCOPE:
        if (baseline.get("scope") or {}).get(field) != (candidate.get("scope") or {}).get(field):
            blocked.append("scope_mismatch:" + field)
    report = compare(*sides)
    if blocked:
        report["comparable"] = False
        report["denominatorChanged"] = None
        report["common"].update(eligible=0, known=0, unmeasured=[], unknown=[], rateDelta=None)
        report["common"]["hitTransitions"] = {k: [] for k in report["common"]["hitTransitions"]}
        report["unscopedInventoryDifferences"] = report["outsideCommon"]
        report["outsideCommon"] = {k: [] for k in report["outsideCommon"]}
        report["status"] = "needs_review"
    report["blockedReasons"] = list(dict.fromkeys(report["blockedReasons"] + blocked))
    report["versions"] = [{k: side.get(k) for k in ("snapshotId", "manifestDigest")}
                          for side in (baseline, candidate)]
    report["obligationChanges"] = obligation_changes if not blocked else []
    report["notApplicable"] = applicability
    report["applicabilityChanges"] = (
        sorted((set(applicability["baseline"]) ^ set(applicability["candidate"]))
               & old_members.keys() & new_members.keys()) if not blocked else [])
    report["counts"] = {
        **{k: len(v) for k, v in report["outsideCommon"].items()},
        **{k: len(v) for k, v in report["common"]["hitTransitions"].items()},
        "unmeasured": len(report["common"]["unmeasured"]),
        "unknown": len(report["common"]["unknown"]),
        "notApplicableBaseline": len(applicability["baseline"]),
        "notApplicableCandidate": len(applicability["candidate"]),
    }
    report["approvable"] = False
    return report
