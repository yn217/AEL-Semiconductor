"""Completion Gate evaluator for the candidate SEC-026 contract (issue #623).

Pure, deterministic predicates over expected/valid/approved sets. Counts are
recomputed from the sets; claimed numbers are never trusted. The evaluator does
not call AI and AI actors cannot approve or waive.
"""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone

EVALUATOR_VERSION = "completion-gate/0.1-candidate"

GATE_TITLES = {
    1: "文書棚卸し", 2: "原本整合性", 3: "ページ解析", 4: "原文分解", 5: "期待集合",
    6: "抽出観点", 7: "要求抽出", 8: "出力検査", 9: "原文対応", 10: "根拠確認",
    11: "否定判定", 12: "独立抽出", 13: "差分解決", 14: "抽出漏れレビュー",
    15: "参照解決", 16: "意味グラフ", 17: "条件領域", 18: "条件組合せ", 19: "境界値",
    20: "シーケンス", 21: "状態遷移", 22: "形式検査", 23: "形式モデル", 24: "仕様指摘",
    25: "RTL対応", 26: "検証項目", 27: "Checker", 28: "検証実行", 29: "変更影響",
    30: "最終承認",
}
GATE_IDS = tuple(f"GATE-{i:03d}" for i in range(1, 31))

_STAGE_ADDS = [
    ("L0_IMPORT", range(1, 5)),
    ("L1_EXTRACTION", range(5, 12)),
    ("L2_SPEC_REVIEW", [*range(12, 17), 24]),
    ("L3_BEHAVIOR_ANALYSIS", range(17, 24)),
    ("L4_DESIGN_TRACE", [25]),
    ("L5_VERIFICATION_READY", [26, 27]),
    ("L6_VERIFICATION_ACCEPTANCE", [28]),
]
STAGES = tuple(name for name, _ in _STAGE_ADDS)


def stage_gates(stage):
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage}")
    ids = set()
    for name, adds in _STAGE_ADDS:
        ids.update(f"GATE-{i:03d}" for i in adds)
        if name == stage:
            break
    ids.update({"GATE-029", "GATE-030"})
    return frozenset(ids)


# Default dependency DAG (policy may override per gate).
DEFAULT_DEPS = {
    "GATE-002": ["GATE-001"], "GATE-003": ["GATE-002"], "GATE-004": ["GATE-003"],
    "GATE-005": ["GATE-004"], "GATE-006": ["GATE-005"], "GATE-007": ["GATE-006"],
    "GATE-008": ["GATE-007"], "GATE-009": ["GATE-007"], "GATE-010": ["GATE-009"],
    "GATE-011": ["GATE-007"], "GATE-012": ["GATE-007", "GATE-008"],
    "GATE-013": ["GATE-012"], "GATE-014": ["GATE-013"], "GATE-015": ["GATE-010"],
    "GATE-016": ["GATE-015"], "GATE-017": ["GATE-014", "GATE-016"],
    "GATE-018": ["GATE-017"], "GATE-019": ["GATE-017"], "GATE-020": ["GATE-016"],
    "GATE-021": ["GATE-016"], "GATE-022": ["GATE-023"], "GATE-023": ["GATE-016"],
    "GATE-024": ["GATE-014"], "GATE-025": ["GATE-024"], "GATE-026": ["GATE-025"],
    "GATE-027": ["GATE-026"], "GATE-028": ["GATE-027"],
}

STATUSES = ("NOT_EVALUATED", "BLOCKED", "RUNNING", "PASS", "FAIL", "UNKNOWN",
            "NOT_APPLICABLE", "WAIVED", "CONDITIONAL", "STALE", "ERROR")
SATISFIED = {"PASS", "NOT_APPLICABLE", "WAIVED", "CONDITIONAL"}


def dependency_waivers(results):
    """Carry approved exceptions through dependent gates without marking them PASS."""
    return sorted({ref for result in results.values()
                   for ref in (*result.get("waiverRefs", []), *result.get("dependencyWaiverRefs", []))})


def conditional_status(status, waiver_refs):
    return "CONDITIONAL" if status == "PASS" and waiver_refs else status
HARD_REASONS = {"SOURCE_HASH_MISMATCH", "EXPECTED_SET_TAMPERED", "EVIDENCE_INCONSISTENT",
                "AUTHORITY_VIOLATION"}


def set_digest(items):
    return "sha256-" + hashlib.sha256(
        json.dumps(sorted(items), ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def snapshot_digest(snapshot):
    return "sha256-" + hashlib.sha256(
        json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def gate_deps(policy):
    deps = {g: list(DEFAULT_DEPS.get(g, [])) for g in GATE_IDS}
    for gid, spec in (policy.get("gates") or {}).items():
        if "dependsOn" in spec:
            deps[gid] = list(spec["dependsOn"])
    return deps


def topological_order(deps, nodes):
    """Return nodes in dependency order; raise ValueError naming a cycle member."""
    order, state = [], {}

    def visit(n):
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            raise ValueError(f"DEPENDENCY_CYCLE at {n}")
        state[n] = 1
        for d in deps.get(n, []):
            if d in nodes:
                visit(d)
        state[n] = 2
        order.append(n)

    for n in sorted(nodes):
        visit(n)
    return order


def validate_policy(policy):
    """Return a list of error codes; empty means the policy is usable."""
    errors = []
    if not policy.get("policyRevision"):
        errors.append("POLICY_REVISION_MISSING")
    if policy.get("targetStage") not in STAGES:
        errors.append("TARGET_STAGE_UNKNOWN")
        return errors
    if not policy.get("approvedBy"):
        errors.append("POLICY_NOT_APPROVED")
    for gid, spec in (policy.get("gates") or {}).items():
        if gid not in GATE_IDS:
            errors.append(f"GATE_UNKNOWN:{gid}")
        for d in spec.get("dependsOn", []):
            if d not in GATE_IDS:
                errors.append(f"DEPENDENCY_UNKNOWN:{gid}->{d}")
    if errors:
        return errors
    try:
        topological_order(gate_deps(policy), stage_gates(policy["targetStage"]))
    except ValueError as e:
        errors.append(str(e).split(" at ")[0])
    return errors


def _is_human(actor):
    return isinstance(actor, dict) and actor.get("kind") == "human" and bool(actor.get("id"))


def _instant(value):
    if type(value) in (int, float):
        return datetime.fromtimestamp(value, timezone.utc)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    raise ValueError("invalid timestamp")


def _valid_waiver(waiver, gate_id, spec, snapshot, policy_revision, now):
    if spec.get("hard"):
        return False
    required = ("id", "gateId", "reason", "impact", "risk", "owner", "expires",
                "approver", "policyRevision")
    if any(not waiver.get(k) for k in required):
        return False
    if waiver["gateId"] != gate_id or not _is_human(waiver["approver"]):
        return False
    if waiver.get("snapshotDigest") != snapshot:
        return False
    if waiver.get("policyRevision") != policy_revision or now is None:
        return False
    try:
        return _instant(waiver["expires"]) > _instant(now)
    except (ValueError, OverflowError, OSError):
        return False


def evaluate_gate(gate_id, spec, data, snapshot, dep_results, policy_revision, now=None):
    """Evaluate one gate; returns a GATE-EVAL style dict."""
    data = data or {}
    ev = {"gateId": gate_id, "gateRevision": spec.get("revision", 1), "snapshotDigest": snapshot,
          "policyRevision": policy_revision, "expectedSetRef": data.get("expectedSetRef"),
          "denominatorState": data.get("denominatorState"), "expected": 0, "valid": 0,
          "remaining": 0, "status": "NOT_EVALUATED", "reasonCodes": [], "remainingItems": [],
          "evidenceRefs": list(data.get("evidenceRefs", [])),
          "dependencyEvaluationRefs": sorted(dep_results), "waiverRefs": [],
          "dependencyWaiverRefs": dependency_waivers(dep_results),
          "evaluatorVersion": EVALUATOR_VERSION}

    def done(status, *reasons):
        ev["status"] = conditional_status(status, ev["dependencyWaiverRefs"])
        ev["reasonCodes"] = list(dict.fromkeys([*ev["reasonCodes"], *reasons]))
        return ev

    if not data:
        return done("NOT_EVALUATED", "NO_INPUT")
    if data.get("error"):
        return done("ERROR", "EVALUATION_ERROR")
    if data.get("running"):
        return done("RUNNING")
    if data.get("snapshotDigest") != snapshot:
        return done("STALE", "SNAPSHOT_MISMATCH")

    # An approved non-applicability decision cannot hide integrity violations.
    if data.get("sourceHashMismatch"):
        ev["hard"] = True
        return done("FAIL", "SOURCE_HASH_MISMATCH")
    if data.get("expectedSetDigest") and data["expectedSetDigest"] != set_digest(set(data.get("expected", []))):
        ev["hard"] = True
        return done("FAIL", "EXPECTED_SET_TAMPERED")

    if data.get("notApplicable") is not None:
        na = data["notApplicable"]
        if not (isinstance(na, dict) and na.get("basis") and _is_human(na.get("approver"))):
            return done("FAIL", "NA_WITHOUT_APPROVED_BASIS")
        unmet = sorted(d for d, r in dep_results.items() if r["status"] not in SATISFIED)
        if unmet:
            return done("BLOCKED", "DEPENDENCY_NOT_SATISFIED:" + ",".join(unmet))
        return done("NOT_APPLICABLE")

    unmet = sorted(d for d, r in dep_results.items() if r["status"] not in SATISFIED)
    expected = list(data.get("expected", []))
    exp = set(expected)
    valid_list = list(data.get("valid", []))
    valid, approved = set(valid_list), set(data.get("approved", []))
    exempt = set(data.get("exempt", []))
    ev["expected"], ev["valid"] = len(exp), len(valid & exp)

    reasons, hard = [], False
    if len(expected) != len(exp):
        reasons.append("EXPECTED_DUPLICATES")
    if data.get("expectedSetDigest") and data["expectedSetDigest"] != set_digest(exp):
        reasons.append("EXPECTED_SET_TAMPERED")
        hard = True
    if data.get("sourceHashMismatch"):
        reasons.append("SOURCE_HASH_MISMATCH")
        hard = True
    if len(valid_list) != len(valid):
        reasons.append("DUPLICATE_UNRESOLVED")
    if (valid | approved) - exp - exempt:
        reasons.append("UNEXPECTED_ITEMS")
    allowed = set(spec.get("allowedExemptions", []))
    if exempt and (not exempt <= allowed or not exempt <= exp):
        reasons.append("EXEMPTION_NOT_ALLOWED")
    if data.get("partial"):
        reasons.append("PARTIAL_RESULTS")
    if exempt and not data.get("exemptBasis"):
        reasons.append("EXEMPTION_WITHOUT_BASIS")

    missing = exp - (valid | exempt)
    unapproved = (exp - (approved | exempt)) if spec.get("requiresApproval") else set()
    remaining = sorted(missing | unapproved)
    ev["remaining"], ev["remainingItems"] = len(remaining), remaining
    if missing:
        reasons.append("MISSING_OBLIGATIONS")
    if unapproved:
        reasons.append("MISSING_APPROVALS")
    if not exp and not data.get("emptySetEvidence"):
        reasons.append("EMPTY_SET_WITHOUT_EVIDENCE")
    claimed = data.get("claimedValid")
    if claimed is not None and claimed != ev["valid"]:
        reasons.append("CLAIMED_COUNT_MISMATCH")

    hard = hard or bool(spec.get("hard"))
    if data.get("denominatorState") != "FIXED":
        status = "UNKNOWN"
        reasons.append("DENOMINATOR_NOT_FIXED")
    elif data.get("unknownItems") or data.get("boundedOnly"):
        status = "UNKNOWN"
        reasons.append("UNKNOWN_OR_BOUNDED_RESULT")
    elif reasons:
        status = "FAIL"
    else:
        status = "PASS"

    if unmet and status == "PASS":
        status = "BLOCKED"
        reasons.append("DEPENDENCY_NOT_SATISFIED:" + ",".join(unmet))
    elif unmet:
        reasons.append("DEPENDENCY_NOT_SATISFIED:" + ",".join(unmet))
    ev["hard"] = hard and status != "PASS"

    if status in ("FAIL", "UNKNOWN") and not (hard or set(reasons) & HARD_REASONS):
        waivers = [w for w in data.get("waivers", [])
                   if _valid_waiver(w, gate_id, spec, snapshot, policy_revision, now)]
        if spec.get("waivable") and waivers and not unmet:
            ev["waiverRefs"] = [w["id"] for w in waivers]
            return done("WAIVED", *reasons)
    return done(status, *reasons)


def evaluate(policy, gate_inputs, snapshot, current_snapshot=None, now=None, approval=None):
    """Evaluate all gates required by the policy target stage."""
    errors = validate_policy(policy)
    if errors:
        return {"overall": "BLOCKED", "policyErrors": errors, "gates": {}, "snapshotDigest": snapshot,
                "targetStage": policy.get("targetStage"), "evaluatorVersion": EVALUATOR_VERSION}
    required = stage_gates(policy["targetStage"])
    deps = gate_deps(policy)
    deps["GATE-030"] = sorted(required - {"GATE-030"})
    gspecs = policy.get("gates") or {}
    results = {}
    for gid in topological_order(deps, required):
        spec = gspecs.get(gid, {})
        ds = {d: results[d] for d in deps.get(gid, []) if d in results}
        data = gate_inputs.get(gid)
        if gid == "GATE-030":
            data = _final_approval_input(data, approval, snapshot)
        results[gid] = evaluate_gate(gid, spec, data, snapshot, ds, policy["policyRevision"], now)
    overall = overall_status(results)
    if current_snapshot is not None and current_snapshot != snapshot:
        overall = "STALE"
    return {"targetStage": policy["targetStage"], "policyRevision": policy["policyRevision"],
            "snapshotDigest": snapshot, "overall": overall, "gates": results,
            "evaluatorVersion": EVALUATOR_VERSION,
            "supersededBySnapshot": current_snapshot if overall == "STALE" else None}


def _final_approval_input(data, approval, snapshot):
    if not _is_human((approval or {}).get("approver")) or not (approval or {}).get('snapshotDigest'):
        return {"snapshotDigest": snapshot, "denominatorState": "FIXED",
                "expected": ["final-approval"], "valid": [],
                "expectedSetRef": "FINAL-APPROVAL"}
    return {"snapshotDigest": approval["snapshotDigest"], "denominatorState": "FIXED",
            "expected": ["final-approval"], "valid": ["final-approval"],
            "expectedSetRef": "FINAL-APPROVAL"}


def overall_status(results):
    st = {g: r["status"] for g, r in results.items()}
    others = {g: s for g, s in st.items() if g != "GATE-030"}
    if "STALE" in st.values():
        return "STALE"
    if any(s in ("RUNNING", "NOT_EVALUATED") for s in others.values()):
        return "IN_PROGRESS"
    if any(r.get("hard") for r in results.values()):
        return "BLOCKED"
    if any(s in ("BLOCKED", "FAIL", "UNKNOWN", "ERROR") for s in others.values()):
        return "INCOMPLETE"
    if st.get("GATE-030") in SATISFIED:
        return ("COMPLETE_WITH_EXCEPTIONS" if {"WAIVED", "CONDITIONAL"} & set(st.values())
                else "COMPLETE_WITHIN_SCOPE")
    return "READY_FOR_APPROVAL"


def build_manifest(report, artifacts=None, search_bounds=None, approval=None):
    """Completion manifest; `artifacts` holds source/requirement/RTL/test/checker/run digests."""
    gates = report["gates"]
    body = {"targetStage": report["targetStage"], "policyRevision": report.get("policyRevision"),
            "snapshotDigest": report["snapshotDigest"], "overall": report["overall"],
            "evaluationIds": {g: f"{g}@{r['snapshotDigest']}" for g, r in sorted(gates.items())},
            "artifactDigests": dict(artifacts or {}), "searchBounds": dict(search_bounds or {}),
            "exceptions": sorted(w for r in gates.values() for w in r["waiverRefs"]),
            "remaining": {g: r["remainingItems"] for g, r in sorted(gates.items()) if r["remainingItems"]},
            "approval": approval, "evaluatorVersion": report["evaluatorVersion"]}
    body["manifestDigest"] = snapshot_digest(body)
    return body


def save_manifest(manifest, path):
    """Atomic write: temp file in the target directory, then replace."""
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
