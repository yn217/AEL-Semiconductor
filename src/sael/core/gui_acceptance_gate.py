"""GUI-029 acceptance obligations, test-run manifests, coverage sets and gate evaluation.

Pure data checks: nothing is executed and no result is inferred without evidence.
"""
import re
import hashlib
import json
from datetime import datetime, timezone

OBLIGATION_FIELDS = ("obligationId", "specIssueId", "specRevision", "ruleId", "sourceAnchor", "workflowId",
                     "microStepId", "componentId", "precondition", "expected", "severity", "testMethod",
                     "fixtureId", "applicability", "reviewState")
TEST_LAYERS = {f"AT{n:02d}" for n in range(1, 15)}
RESULTS = {"NOT_RUN", "RUNNING", "PASS", "FAIL", "BLOCKED", "ERROR", "TIMEOUT",
           "NOT_APPLICABLE_CANDIDATE", "WAIVED", "STALE"}
MANIFEST_FIELDS = ("runId", "commitSha", "specRevision", "fixtureDigest", "environment", "browser",
                   "testVersion", "seed", "startedAt", "finishedAt", "commands", "obligationIds", "result")
SEVERITIES = {"critical", "major", "minor"}
BLOCKING = {"FAIL", "FLAKY", "UNKNOWN", "STALE", "BLOCKED", "NOT_RUN", "ERROR", "TIMEOUT", "RUNNING"}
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
        # Preconditions and expectations may be structured JSON contracts.
        # Compare their content without merging the original obligations.
        key = json.dumps([item.get("componentId"), item.get("precondition"), item.get("expected")],
                         sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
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
    if result in {"PASS", "FAIL", "ERROR", "TIMEOUT", "BLOCKED"}:
        try:
            start = datetime.fromisoformat(run["startedAt"].replace("Z", "+00:00"))
            finish = datetime.fromisoformat(run["finishedAt"].replace("Z", "+00:00"))
            if start.tzinfo is None or finish.tzinfo is None or finish < start:
                problems.append("invalid run time range")
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
            problems.append("invalid run time range")
    if result in {"FAIL", "ERROR", "TIMEOUT", "BLOCKED"} and _blank(run.get("failureReason")):
        problems.append("failure reason required")
    attempts = run.get("attempts", [])
    if not isinstance(attempts, list) or any(not isinstance(a, dict) for a in attempts):
        problems.append("invalid attempt history")
        attempts = []
    if attempts:
        terminal = {"PASS", "FAIL", "ERROR", "TIMEOUT", "BLOCKED"}
        if any(a.get("result") not in terminal for a in attempts):
            problems.append("invalid attempt result")
        if any(a.get("result") != "PASS" and _blank(a.get("failureReason")) for a in attempts):
            problems.append("attempt failure reason required")
        if result in terminal and attempts[-1].get("result") != result:
            problems.append("final attempt does not match result")
    had_failure = any(a.get("result") != "PASS" for a in attempts)
    if result == "PASS" and had_failure and run.get("flaky") is not True:
        problems.append("retry success must be marked flaky and keep first failure")
    if result == "PASS" and run.get("flaky") is True and not (len(attempts) >= 2 and had_failure):
        problems.append("flaky PASS requires failure history")
    return problems


def verify_evidence_files(run, root):
    from .gui_evidence import verify_run_evidence
    if root is None:
        return ["EVIDENCE_ROOT_REQUIRED"]
    try:
        result = verify_run_evidence([run], root)
        return result["runs"][0]["errors"]
    except (OSError, ValueError, RuntimeError):
        return ["EVIDENCE_ROOT_UNAVAILABLE"]


def effective_result(obligation, run):
    """Result of a run for an obligation; a run on another spec revision is STALE."""
    if obligation["obligationId"] not in (run.get("obligationIds") or []):
        return "NOT_RUN"
    if validate_manifest(run):
        return "UNKNOWN"
    result = run.get("result", "NOT_RUN")
    if run.get("specRevision") != obligation.get("specRevision"):
        return "STALE"
    if result == "PASS" and run.get("flaky") is True:
        return "FLAKY"
    return result


def _run_finished(run):
    """Return a comparable UTC timestamp only for timezone-aware ISO dates."""
    try:
        value = datetime.fromisoformat(run["finishedAt"].replace("Z", "+00:00"))
        return value.astimezone(timezone.utc) if value.tzinfo is not None else None
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
        return None


def coverage(obligations, runs, approvals=(), provisional=False):
    """Expected E, executed V, current PASS P, approved A and approved not-applicable X, kept separate."""
    expected = {o["obligationId"] for o in obligations}
    candidates = {}
    manifest_validity = {}
    for run in runs:
        manifest_validity[id(run)] = not validate_manifest(run)
        for oid in run.get("obligationIds") or []:
            if oid in expected:
                candidates.setdefault(oid, []).append(run)
    latest = {}
    for oid, entries in candidates.items():
        if len(entries) == 1:
            latest[oid] = entries[0]
            continue
        times = [_run_finished(run) for run in entries]
        if any(t is None for t in times):
            latest[oid] = None
            continue
        newest = max(times)
        winners = [run for run, finished in zip(entries, times) if finished == newest]
        latest[oid] = winners[0] if len(winners) == 1 else None
    results = {}
    for o in obligations:
        oid = o["obligationId"]
        if oid not in latest:
            results[oid] = "NOT_RUN"
            continue
        run = latest[oid]
        if run is None:
            results[oid] = "UNKNOWN"
            continue
        key = id(run)
        valid = manifest_validity[key]
        status = run.get("result", "NOT_RUN") if valid else "UNKNOWN"
        if status == "PASS" and run.get("flaky") is True:
            status = "FLAKY"
        results[oid] = "STALE" if valid and run.get("specRevision") != o.get("specRevision") else status
    executed = {i for i, r in results.items() if r in {"PASS", "FLAKY", "FAIL", "STALE", "ERROR", "TIMEOUT"}}
    passed = {i for i, r in results.items() if r == "PASS"}
    from release_gate import identified_human_approval
    revisions = {o["obligationId"]: o.get("specRevision") for o in obligations}
    reviewed = [a for a in approvals if identified_human_approval(a)
                and a.get("obligationId") in revisions
                and revisions[a["obligationId"]] is not None
                and a.get("specRevision") == revisions[a["obligationId"]]
                and isinstance(a.get("evidenceDigest"), str) and DIGEST.fullmatch(a["evidenceDigest"])]
    approved = {a["obligationId"] for a in reviewed if a.get("notApplicable") is not True}
    not_applicable = {a["obligationId"] for a in reviewed if a.get("notApplicable") is True
                      and isinstance(a.get("reason"), str) and a["reason"].strip()}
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


GUI_GATES = tuple("G%d" % n for n in range(9))


def valid_test_inventory(inventory):
    """Require fingerprints produced by the test inventory, not placeholder rows."""
    if not isinstance(inventory, dict):
        return False
    digest_fields = {"assertionDigest", "expectedDigest", "fixtureDigest", "sourceDigest", "helperDigest"}
    for side in ("before", "after"):
        rows = inventory.get(side)
        if not isinstance(rows, dict) or not rows:
            return False
        for name, row in rows.items():
            if (not isinstance(name, str) or not name or not isinstance(row, dict) or
                    any(type(row.get(flag)) is not bool for flag in ("skip", "expectedFailure"))):
                return False
            present = digest_fields.intersection(row)
            if not present or any(not isinstance(row[k], str) or not DIGEST.fullmatch(row[k]) for k in present):
                return False
    return True


def obligation_set_digest(obligations):
    """Bind a denominator review to the exact obligation definitions."""
    ordered = sorted(obligations, key=lambda o: o['obligationId'])
    digest = hashlib.sha256(b'[')
    for index, item in enumerate(ordered):
        if index:
            digest.update(b',')
        digest.update(json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    digest.update(b']')
    return digest.hexdigest()


def gate_review_digest(gid, spec, obligations, runs, baseline):
    """Bind a human decision to the exact gate scope and submitted executions."""
    ids = set(spec.get('obligationIds') or [])
    relevant = [r for r in runs if ids.intersection(r.get('obligationIds') or [])]
    payload = dict(gateId=gid, spec=spec,
        baseline={k: baseline.get(k) for k in ('commitSha', 'specRevision', 'fixtureDigest')},
        obligations=sorted((o for o in obligations if o['obligationId'] in ids), key=lambda o: o['obligationId']),
        runs=sorted(relevant, key=lambda r: r['runId']))
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def verified_review_evidence(review, root):
    from pathlib import Path
    evidence = review.get('reviewEvidence') or {}
    if not isinstance(evidence, dict):
        return False
    name, digest = evidence.get('path'), evidence.get('digest')
    if root is None or not isinstance(name, str) or not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        return False
    try:
        base = Path(root).resolve(strict=True)
        path = (base / name).resolve(strict=True)
        if Path(name).is_absolute() or not path.is_relative_to(base) or not path.is_file():
            return False
        with path.open('rb') as stream:
            data = stream.read(8 * 1024 * 1024 + 1)
        return len(data) <= 8 * 1024 * 1024 and hashlib.sha256(data).hexdigest() == digest
    except (OSError, ValueError, RuntimeError):
        return False


def verified_obligation_approvals(approvals, baseline, root):
    """Human decisions, including N/A, must have a verifiable review artifact."""
    from release_gate import identified_human_approval
    binding = ("commitSha", "specRevision", "fixtureDigest")
    return [a for a in approvals if isinstance(a, dict) and identified_human_approval(a)
            and all(a.get(k) == baseline.get(k) and baseline.get(k) for k in binding)
            and isinstance(a.get("evidenceDigest"), str) and DIGEST.fullmatch(a["evidenceDigest"])
            and verified_review_evidence(a, root)]


def evaluate_gui_gates(obligations, runs, approvals, specs, baseline, human_reviews=(), *, provisional=True, evidence_root=None, test_inventory=None):
    """Evaluate an explicit GUI gate policy against current manifests and human evidence.

    Gate definitions and their obligation sets must be supplied by the caller.
    No test execution, human review or product acceptance is inferred.
    """
    from completion_gate import topological_order
    from release_gate import identified_human_approval, independent_reviewer
    if set(specs) != set(GUI_GATES):
        raise ValueError("all GUI gate definitions are required")
    deps = {}
    for gid, spec in specs.items():
        deps[gid] = spec.get("dependsOn")
        if not isinstance(deps[gid], list) or not set(deps[gid]) <= set(GUI_GATES):
            raise ValueError("invalid gate dependencies: " + gid)
    order = topological_order(deps, set(GUI_GATES))
    by_id = {o["obligationId"]: o for o in obligations}
    if len(by_id) != len(obligations):
        raise ValueError("duplicate obligation ID")
    run_ids = [r.get('runId') for r in runs]
    if any(not isinstance(rid, str) or not rid for rid in run_ids) or len(set(run_ids)) != len(run_ids):
        raise ValueError('unique run IDs required')
    for run in runs:
        ids = run.get('obligationIds')
        if (not isinstance(ids, list) or any(not isinstance(i, str) or i not in by_id for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('run references unknown or duplicate obligations')
    binding = ("commitSha", "specRevision", "fixtureDigest")
    if any(not baseline.get(k) for k in binding):
        raise ValueError("complete GUI baseline required")
    current_runs = [r for r in runs if all(r.get(k) == baseline[k] for k in binding)]
    current_approvals = verified_obligation_approvals(approvals, baseline, evidence_root)
    denominator_review = baseline.get('denominatorReview') or {}
    denominator_verified = (identified_human_approval(denominator_review)
                            and denominator_review.get('scopeComplete') is True
                            and all(denominator_review.get(k) == baseline[k] for k in binding)
                            and denominator_review.get('obligationSetDigest') == obligation_set_digest(obligations))
    evidence_report = None
    if evidence_root is not None:
        from .gui_evidence import verify_run_evidence
        try:
            evidence_report = verify_run_evidence(runs, evidence_root)
        except (OSError, ValueError, RuntimeError):
            evidence_report = dict(status="BLOCKED", error="EVIDENCE_ROOT_UNAVAILABLE", runs=[])
    evidence_rows = evidence_report.get("runs", []) if evidence_report else []
    evidence_problems = {}
    from .gui_evidence import verify_execution_report
    execution_problems = {}
    for i, run in enumerate(runs):
        if run.get("result") != "PASS" or not all(run.get(k) == baseline[k] for k in binding):
            continue
        errors = evidence_rows[i]["errors"] if i < len(evidence_rows) else ["EVIDENCE_ROOT_REQUIRED"]
        if errors:
            evidence_problems[str(i) + ":" + str(run.get("runId", ""))] = errors
        report_errors = verify_execution_report(run, by_id, evidence_root)
        if report_errors:
            execution_problems[id(run)] = report_errors
    assigned = {oid for spec in specs.values() if isinstance(spec.get("obligationIds"), list)
                for oid in spec["obligationIds"] if isinstance(oid, str)}
    unassigned = sorted(set(by_id) - assigned)
    # A gate must not depend on the caller's list order when runs overlap.
    # Missing timestamps or conflicting simultaneous results need adjudication.
    runs_by_obligation = {}
    for run in current_runs:
        for oid in run.get("obligationIds") or []:
            runs_by_obligation.setdefault(oid, []).append(run)
    ambiguous_runs = set()
    for oid, candidates in runs_by_obligation.items():
        if len(candidates) < 2:
            continue
        times = [_run_finished(r) for r in candidates]
        if any(t is None for t in times):
            ambiguous_runs.add(oid)
            continue
        newest = max(times)
        winners = [r for r, t in zip(candidates, times) if t == newest]
        # Equal completion times cannot establish which execution supersedes
        # another, even when both claim PASS with different evidence.
        if len(winners) > 1:
            ambiguous_runs.add(oid)
        else:
            # Put the newest record last for coverage's latest-run selection.
            winner = winners[-1]
            runs_by_obligation[oid] = winner
    if runs_by_obligation:
        ordered_runs = sorted(current_runs, key=lambda r: (_run_finished(r) is not None,
                              _run_finished(r) or datetime.min.replace(tzinfo=timezone.utc)))
    else:
        ordered_runs = current_runs
    cov = coverage(obligations, ordered_runs, current_approvals)
    latest_by_obligation = {oid: r for r in ordered_runs for oid in r.get("obligationIds", [])}
    unverified_execution = sorted(oid for oid, status in cov["results"].items()
        if status == "PASS" and id(latest_by_obligation.get(oid)) in execution_problems)
    remaining = set(cov["remaining"]) | ambiguous_runs
    for oid in ambiguous_runs:
        if oid in cov["results"]:
            cov["results"][oid] = "UNKNOWN"
    inventory_valid = valid_test_inventory(test_inventory)
    test_changes = detect_test_relaxation(test_inventory["before"], test_inventory["after"]) if inventory_valid else []
    results = {}
    for gid in order:
        ids = specs[gid].get("obligationIds")
        reasons = []
        if gid == "G6" and not inventory_valid:
            reasons.append("TEST_INVENTORY_REQUIRED")
        if gid == "G6" and test_changes:
            reasons.append("TEST_RELAXATION_REVIEW_REQUIRED")
        if gid == "G1" and any(evidence_problems.values()):
            reasons.append("EVIDENCE_FILES_UNVERIFIED")
        if any(i in unverified_execution for i in ids or []):
            reasons.append("EXECUTION_ASSERTIONS_UNVERIFIED")
        if gid == 'G0' and unassigned:
            reasons.append('GATE_POLICY_COVERAGE_INCOMPLETE')
        if gid == 'G0' and provisional:
            reasons.append('EXPECTED_SET_PROVISIONAL')
        if gid == 'G0' and not denominator_verified:
            reasons.append('DENOMINATOR_REVIEW_REQUIRED')
        if not isinstance(ids, list) or not ids or len(set(ids)) != len(ids):
            reasons.append("EXPECTED_SET_UNKNOWN")
            ids = []
        missing = [i for i in ids if i not in by_id or i in remaining]
        if missing:
            reasons.append("OBLIGATIONS_REMAIN")
        if any(i in ambiguous_runs for i in ids):
            reasons.append("RUN_ORDER_AMBIGUOUS")
        if any(validate_obligation(by_id[i]) for i in ids if i in by_id):
            reasons.append("INVALID_OBLIGATION")
        if any(by_id[i]["specRevision"] != baseline["specRevision"] for i in ids if i in by_id):
            reasons.append("SPEC_REVISION_MISMATCH")
        if gid in ("G7", "G8"):
            reviews = [r for r in human_reviews if r.get("gateId") == gid and
                       all(r.get(k) == baseline[k] for k in binding)]
            review_digest = gate_review_digest(gid, specs[gid], obligations, current_runs, baseline)
            valid = any(r.get('gateReviewDigest') == review_digest and verified_review_evidence(r, evidence_root)
                        and (independent_reviewer(r, baseline) if gid == "G8" else identified_human_approval(r))
                        for r in reviews)
            if not valid:
                reasons.append("INDEPENDENT_REVIEW_REQUIRED" if gid == "G8" else "HUMAN_EVALUATION_REQUIRED")
        blocked = [d for d in deps[gid] if results[d]["status"] != "PASS"]
        if blocked:
            reasons.append("DEPENDENCY_BLOCKED")
        results[gid] = dict(status="BLOCKED" if reasons else "PASS", reasons=reasons,
                            remaining=missing, blockedBy=blocked)
    return dict(gates=results, testInventoryChanges=test_changes, evidenceReport=evidence_report, unassignedObligations=unassigned, unverifiedExecution=unverified_execution, evidenceProblems={k: v for k, v in evidence_problems.items() if v}, status="PASS" if all(r["status"] == "PASS" for r in results.values())
                else "BLOCKED")


def detect_test_relaxation(before, after):
    """Compare {test: {"skip": bool, "expectedFailure": bool}}; report removed or newly weakened tests."""
    issues = [f"removed {t}" for t in sorted(set(before) - set(after))]
    for t in sorted(set(before) & set(after)):
        for flag in ("skip", "expectedFailure"):
            if after[t].get(flag) and not before[t].get(flag):
                issues.append(f"{flag} added to {t}")
        for field in ("assertionDigest", "expectedDigest", "fixtureDigest", "sourceDigest", "helperDigest"):
            if field in before[t] and before[t][field] != after[t].get(field):
                issues.append(f"{field} changed for {t}")
    return issues
