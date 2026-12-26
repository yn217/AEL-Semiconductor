"""GUI-029 acceptance obligations, test-run manifests, coverage sets and gate evaluation.

Pure data checks: nothing is executed and no result is inferred without evidence.
"""
import re

OBLIGATION_FIELDS = ("obligationId", "specIssueId", "specRevision", "ruleId", "sourceAnchor", "workflowId",
                     "microStepId", "componentId", "precondition", "expected", "severity", "testMethod",
                     "fixtureId", "applicability", "reviewState")
TEST_LAYERS = {f"AT{n:02d}" for n in range(1, 15)}
RESULTS = {"NOT_RUN", "RUNNING", "PASS", "FAIL", "BLOCKED", "ERROR", "TIMEOUT",
           "NOT_APPLICABLE_CANDIDATE", "WAIVED", "STALE"}
MANIFEST_FIELDS = ("runId", "commitSha", "specRevision", "fixtureDigest", "environment", "browser",
                   "testVersion", "seed", "startedAt", "finishedAt", "commands", "obligationIds", "result")
SEVERITIES = {"critical", "major", "minor"}
BLOCKING = {"FAIL", "UNKNOWN", "STALE", "BLOCKED", "NOT_RUN", "ERROR", "TIMEOUT", "RUNNING"}
DIGEST = re.compile(r"[a-f0-9]{64}")
RANGE_ONLY = re.compile(r"^\s*[A-Za-z-]*\d+\s*[-〜~]\s*[A-Za-z-]*\d+\s*$")


def _blank(value):
    return value is None or (isinstance(value, (str, list, dict)) and not value)


def validate_obligation(item):
    """Return a list of problems; an empty list means the obligation is well formed."""
    if not isinstance(item, dict):
        return ["obligation must be an object"]
    problems = [f"missing {f}" for f in OBLIGATION_FIELDS if _blank(item.get(f))]
    if item.get("severity") not in SEVERITIES and "missing severity" not in problems:
        problems.append("invalid severity")
    if isinstance(item.get("expected"), str) and RANGE_ONLY.match(item["expected"]):
        problems.append("expected is a number range, not an individual expectation")
    return problems


def find_duplicate_obligations(items):
    """Group obligations sharing the same expectation; they are linked, never merged."""
    groups = {}
    for item in items:
        key = (item.get("componentId"), item.get("precondition"), item.get("expected"))
        groups.setdefault(key, []).append(item.get("obligationId"))
    return [ids for ids in groups.values() if len(ids) > 1]


def validate_manifest(run):
    """Validate one TestRunManifest. PASS without evidence digests is rejected."""
    if not isinstance(run, dict):
        return ["manifest must be an object"]
    problems = [f"missing {f}" for f in MANIFEST_FIELDS if _blank(run.get(f)) and run.get(f) != 0]
    result = run.get("result")
    if result is not None and result not in RESULTS:
        problems.append("invalid result")
    digests = [run.get(k) for k in ("logDigest", "screenshotDigest", "traceDigest")]
    present = [d for d in digests if d]
    if any(not isinstance(d, str) or not DIGEST.fullmatch(d) for d in present):
        problems.append("evidence digest must be sha256 hex")
    if result == "PASS" and not present:
        problems.append("PASS without evidence digest")
    if result in {"FAIL", "ERROR", "TIMEOUT", "BLOCKED"} and _blank(run.get("failureReason")):
        problems.append("failure reason required")
    attempts = run.get("attempts") or []
    if result == "PASS" and any(a.get("result") != "PASS" for a in attempts) and run.get("flaky") is not True:
        problems.append("retry success must be marked flaky and keep first failure")
    return problems


def effective_result(obligation, run):
    """Result of a run for an obligation; a run on another spec revision is STALE."""
    if obligation["obligationId"] not in (run.get("obligationIds") or []):
        return "NOT_RUN"
    if validate_manifest(run):
        return "UNKNOWN"
    result = run.get("result", "NOT_RUN")
    if result == "PASS" and run.get("specRevision") != obligation.get("specRevision"):
        return "STALE"
    return result


def coverage(obligations, runs, approvals=(), provisional=False):
    """Expected E, executed V, current PASS P, approved A and approved not-applicable X, kept separate."""
    expected = {o["obligationId"] for o in obligations}
    latest = {}
    for run in runs:
        valid = not validate_manifest(run)
        for oid in run.get("obligationIds") or []:
            if oid in expected:
                latest[oid] = (run, valid)
    results = {}
    for o in obligations:
        oid = o["obligationId"]
        if oid not in latest:
            results[oid] = "NOT_RUN"
            continue
        run, valid = latest[oid]
        status = run.get("result", "NOT_RUN") if valid else "UNKNOWN"
        results[oid] = "STALE" if status == "PASS" and run.get("specRevision") != o.get("specRevision") else status
    executed = {i for i, r in results.items() if r in {"PASS", "FAIL", "STALE", "ERROR", "TIMEOUT"}}
    passed = {i for i, r in results.items() if r == "PASS"}
    approved = {a["obligationId"] for a in approvals if a.get("approver") and not a.get("notApplicable")} & expected
    not_applicable = {a["obligationId"] for a in approvals if a.get("approver") and a.get("notApplicable")} & expected
    n = len(expected)
    rate = lambda s: len(s) / n if n else None
    remaining = expected - (passed | not_applicable)
    return {"results": results, "executionRate": rate(executed & expected), "passRate": rate(passed),
            "approvalRate": rate(approved), "remaining": sorted(remaining),
            "closable": bool(n) and not provisional and not remaining}


def gate_blockers(obligations, cov):
    """Critical obligations whose result is not PASS (or approved N/A) block acceptance. WAIVED never counts as PASS."""
    remaining = set(cov["remaining"])
    return sorted(o["obligationId"] for o in obligations
                  if o.get("severity") == "critical" and o["obligationId"] in remaining
                  and cov["results"].get(o["obligationId"]) in BLOCKING | {"WAIVED", "NOT_APPLICABLE_CANDIDATE"})


def detect_test_relaxation(before, after):
    """Compare {test: {"skip": bool, "expectedFailure": bool}}; report removed or newly weakened tests."""
    issues = [f"removed {t}" for t in sorted(set(before) - set(after))]
    for t in sorted(set(before) & set(after)):
        for flag in ("skip", "expectedFailure"):
            if after[t].get(flag) and not before[t].get(flag):
                issues.append(f"{flag} added to {t}")
    return issues
