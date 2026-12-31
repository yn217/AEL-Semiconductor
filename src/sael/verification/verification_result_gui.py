"""Verification result judgement helpers for GUI-015 (issue #657).

Result, execution state, evidence state and human judgement stay independent.
Nothing here confirms a root cause; clusters are candidates only.
"""
import hashlib
import json

EXEC_STATES = ("NOT_RUN", "QUEUED", "RUNNING", "COMPLETED", "ABORTED", "TIMEOUT", "ERROR")
EVIDENCE_STATES = ("CURRENT", "STALE", "PARTIAL", "MISSING", "SYNTHETIC")


def audit_checkpoint_record(status, freshness, provenance, command_check, artifact_id, span):
    """Audit a v1 recorded checkpoint without inventing comparison counts.

    The v1 result records a verdict and source locator, not checker sampling or
    comparison counts. Even a current command-matched PASS remains unverified.
    """
    if status != 'pass':
        return dict(status='NOT_APPLICABLE', reasons=[])
    reasons = []
    if provenance == 'synthetic' or freshness == 'demo':
        reasons.append('synthetic')
    elif freshness != 'current':
        reasons.append('noncurrent')
    if command_check != 'matched':
        reasons.append('command_unverified')
    if not artifact_id or not span:
        reasons.append('source_locator_missing')
    risk = bool(reasons)
    reasons.append('comparison_counts_not_recorded')
    return dict(status='SUSPECT' if risk else 'UNVERIFIED', reasons=reasons)


def obligation_rates(expected, executed, passed, approved, excluded):
    """E=expected, R=executed, P=passed, A=approved, X=excluded (sets of ids).

    Denominator is always |E|; ids outside E are reported, never added to it.
    """
    E = set(expected)
    sets = dict(executed=set(executed), passed=set(passed), approved=set(approved), excluded=set(excluded))
    out = dict(denominator=len(E),
               outsideExpected={k: sorted(v - E) for k, v in sets.items() if v - E})
    for key, label in (("executed", "executionRate"), ("passed", "passRate"), ("approved", "approvalRate")):
        out[label] = (len(E & sets[key]) / len(E)) if E else None
    out["remaining"] = sorted(E - (sets["approved"] | sets["excluded"]))
    out["remainingCount"] = len(out["remaining"])
    out["provisional"] = bool(out["outsideExpected"]) or not E
    return out


def derive_test_result(run):
    """Return {result, reasons}. exit 0, UVM_ERROR=0 or coverage hits never make PASS alone."""
    reasons = []
    if run.get("execState") not in EXEC_STATES or run.get("evidence") not in EVIDENCE_STATES:
        return dict(result="UNKNOWN", reasons=["unrecognised execState or evidence state"])
    if run["execState"] != "COMPLETED":
        res = "FAIL" if run["execState"] in ("TIMEOUT", "ERROR") else "NOT_EVALUATED"
        return dict(result=res, reasons=["execState " + run["execState"]])
    if run["evidence"] != "CURRENT":
        return dict(result="UNKNOWN", reasons=["evidence " + run["evidence"]])
    if any(type(run.get(k, 0)) is not int or run.get(k, 0) < 0
           for k in ("comparedCount", "uncomparedAtEnd")):
        return dict(result="UNKNOWN", reasons=["invalid comparison counts"])
    if (any(k in run and type(run[k]) is not bool for k in
            ("checkersEvaluated", "disabledChecks", "timedOut"))
            or "failures" in run and not isinstance(run["failures"], list)):
        return dict(result="UNKNOWN", reasons=["invalid checker audit flags or failures"])
    if run.get("failures"):
        return dict(result="FAIL", reasons=["%d checker failure(s)" % len(run["failures"])])
    if run.get("timedOut"):
        return dict(result="FAIL", reasons=["timeout"])
    if not run.get("comparedCount"):
        reasons.append("no comparisons observed (vacuous)")
    if run.get("uncomparedAtEnd"):
        reasons.append("%d uncompared item(s) at end" % run["uncomparedAtEnd"])
    if run.get("disabledChecks"):
        reasons.append("checks disabled or masked")
    if not run.get("checkersEvaluated"):
        reasons.append("no checker verdict")
    return dict(result="UNKNOWN" if reasons else "PASS", reasons=reasons)


def failure_signature(f):
    """Message text is deliberately excluded: equal messages never imply equal cause."""
    keys = ("checkerId", "instance", "condition", "timeRelation", "valueDiff", "dependencyCandidates", "revision")
    missing = [k for k in keys if k not in f]
    if missing:
        raise ValueError("missing signature fields: %s" % ", ".join(missing))
    raw = json.dumps({k: f[k] for k in keys}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cluster_failures(failures):
    """Group by signature as candidates; every member is kept, cause stays unconfirmed."""
    groups = {}
    for f in failures:
        groups.setdefault(failure_signature(f), []).append(f["stableId"])
    return [dict(signature=s, representative=ids[0], memberIds=ids, memberCount=len(ids),
                 causeConfirmed=False, reviewState="candidate")
            for s, ids in groups.items()]
