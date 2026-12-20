"""Read-only release readiness evaluation for the proposed docs/100 contract."""
import argparse
import hashlib
import json
from pathlib import Path

REQUIRED_GATES = frozenset({
    "scope", "must", "contracts", "browser_e2e", "performance",
    "security", "offline_recovery", "independent_review",
})
STATUSES = {"pass", "fail", "incomplete", "not_run", "NA", "stale"}


def artifact_digest(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Evidence file is missing or outside the evidence directory")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def evaluate(scope, gates, evidence, root):
    """Return blockers. Approval of a release remains a separate human action."""
    blockers = []
    def block(code, target):
        blockers.append({"code": code, "target": target})

    identity = ("baselineCommit", "snapshotId", "profileId", "fixtureDigest")
    if any(not isinstance(scope.get(k), str) or not scope[k] for k in identity):
        block("SCOPE_IDENTITY_MISSING", "scope")
    required = scope.get("requiredGateIds", [])
    if (not isinstance(required, list) or not all(isinstance(x, str) and x for x in required)
            or len(set(required)) != len(required)):
        block("INVALID_SCOPE", "scope")
        required = []
    for missing in sorted(REQUIRED_GATES - set(required)):
        block("REQUIRED_GATE_OMITTED", missing)
    gate_map, evidence_map = {}, {}
    for rows, index, kind in ((gates, gate_map, "gate"), (evidence, evidence_map, "evidence")):
        for row in rows:
            key = row.get("id")
            if not isinstance(key, str) or not key or key in index:
                block("INVALID_OR_DUPLICATE_ID", kind)
            else:
                index[key] = row
    for gate_id in sorted(set(required)):
        gate = gate_map.get(gate_id)
        if not gate:
            block("GATE_MISSING", gate_id)
            continue
        status = gate.get("status")
        if status not in STATUSES:
            block("INVALID_STATUS", gate_id)
            continue
        if status == "NA":
            # Release gates themselves cannot be waived by declaring them NA.
            approval = evidence_map.get(gate.get("approvalRef"))
            if (gate_id in REQUIRED_GATES or not gate.get("reason") or not approval
                    or approval.get("gateId") != gate_id
                    or approval.get("provenance") != "human_approval"
                    or approval.get("reviewerType") != "human"
                    or approval.get("result") != "approved"
                    or any(approval.get(k) != scope.get(k) for k in identity)):
                block("NA_UNAPPROVED", gate_id)
                continue
            try:
                if artifact_digest(root, approval["artifact"]) != approval["sha256"]:
                    block("ARTIFACT_DIGEST_MISMATCH", gate_id)
            except (OSError, ValueError, TypeError, KeyError):
                block("ARTIFACT_UNAVAILABLE", gate_id)
            continue
        if status != "pass":
            block("GATE_" + status.upper(), gate_id)
            continue
        refs = gate.get("evidenceRefs")
        if not isinstance(refs, list) or not refs or not all(isinstance(x, str) for x in refs):
            block("EVIDENCE_MISSING", gate_id)
            continue
        for ref in refs:
            item = evidence_map.get(ref)
            if not item:
                block("EVIDENCE_MISSING", ref)
                continue
            if item.get("gateId") != gate_id or any(item.get(k) != scope.get(k) for k in identity):
                block("EVIDENCE_IDENTITY_MISMATCH", ref)
                continue
            if item.get("provenance") != "execution" or item.get("result") != "pass":
                block("EVIDENCE_NOT_PASS", ref)
                continue
            if not item.get("command") or not item.get("environment"):
                block("REPRODUCTION_MISSING", ref)
            if gate_id == "independent_review" and not (
                    item.get("reviewerType") == "human" and item.get("reviewRef")):
                block("HUMAN_REVIEW_MISSING", ref)
            try:
                if artifact_digest(root, item["artifact"]) != item["sha256"]:
                    block("ARTIFACT_DIGEST_MISMATCH", ref)
            except (OSError, ValueError, TypeError, KeyError):
                block("ARTIFACT_UNAVAILABLE", ref)
    return {"decision": "not_ready" if blockers else "ready_for_review", "blockers": blockers}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        data = json.loads(args.manifest.read_text(encoding="utf8"))
        result = evaluate(data["scope"], data["gates"], data["evidence"], args.manifest.parent)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(2, f"Invalid release manifest: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["decision"] == "not_ready")


if __name__ == "__main__":
    raise SystemExit(main())
