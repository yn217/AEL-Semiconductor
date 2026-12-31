"""Read-only release readiness evaluation for the proposed docs/100 contract."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from performance_summary import summarize_trials

REQUIRED_GATES = frozenset({
    "scope", "must", "contracts", "browser_e2e", "performance",
    "security", "offline_recovery", "independent_review",
})
FINDING_KINDS = frozenset({"must_unmet", "p0_defect", "version_mix", "false_pass",
                           "unauthorized_transmission", "destructive_write", "known_fail"})
# Blockers meaning "no basis to judge" (no policy / findings not supplied), not a
# detected failure. If only these remain the decision is "unknown", never a verdict.
UNKNOWN_CODES = frozenset({"STAGE_POLICY_NOT_IMPLEMENTED", "FINDINGS_UNKNOWN"})
STATUSES = {"pass", "fail", "incomplete", "not_run", "NA", "stale"}
M2_BROWSER_METRICS = {
    "B01": (1500, "navigation_to_interactive", "published_index"),
    "B02": (150, "selection_to_both_panes_paint", "warm"),
    "B03": (500, "open_to_target_line_paint", "uncached_source"),
}

# Minimum M2 scope from docs/01, 05, 07 and 11. The additional M2
# acceptance IDs follow the candidate mapping in tests/contracts; inclusion
# requires evidence and does not confer approval.
M2_REQUIREMENTS = frozenset(f"PRD-{i:03d}" for i in (*range(1, 16), 24))
M2_DEV_TASKS = frozenset(f"DEV-{i:03d}" for i in range(1, 21))
M2_ACCEPTANCE = frozenset(
    [f"AT-{i:03d}" for i in (*range(1, 28), 30)] +
    [f"UIA-{i:02d}" for i in range(1, 11)] +
    [f"WEB-AT-{i:02d}" for i in range(1, 11)] +
    [f"DT-AT-{i:02d}" for i in range(1, 9)] +
    [f"OPC-AT-{i:02d}" for i in (1, 2, 5, 6, 7, 8, 10, 11)] +
    [f"EXP-AT-{i:02d}" for i in (1, 3, 4, 5, 7, 8, 9, 10)] +
    [f"GREV-AT-{i:02d}" for i in range(1, 8)])


def m2_policy_digest():
    policy = [sorted(ids) for ids in (M2_REQUIREMENTS, M2_DEV_TASKS, M2_ACCEPTANCE)]
    return hashlib.sha256(json.dumps(policy, separators=(",", ":")).encode()).hexdigest()

def scope_digest(scope):
    """Bind approval to the declared release scope and its policy."""
    fields = ("baselineCommit", "snapshotId", "profileId", "fixtureDigest", "stage",
              "requirementIds", "acceptanceIds", "devTaskIds", "excludedIds", "requiredGateIds", "policyDigest",
              "requirementMappingDigest", "implementationAuthorIds")
    return hashlib.sha256(json.dumps({k: scope.get(k) for k in fields},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf8")).hexdigest()


def mapping_digest(rows):
    """Canonical requirement/acceptance/task relationships for scope review."""
    fields = ("requirementId", "acceptanceId", "devTaskId")
    if not isinstance(rows, list) or any(not isinstance(row, dict) or
            any(not isinstance(row.get(field), str) or not row[field] for field in fields) for row in rows):
        raise ValueError("Invalid requirement mapping")
    triples = sorted(tuple(row[field] for field in fields) for row in rows)
    return hashlib.sha256(json.dumps(triples, separators=(",", ":"), ensure_ascii=False).encode("utf8")).hexdigest()


def identified_human_approval(record):
    """An approval must identify the human responsible for the decision."""
    return (isinstance(record, dict) and record.get("provenance") == "human_approval"
            and record.get("reviewerType") == "human" and record.get("result") == "approved"
            and isinstance(record.get("reviewerId"), str) and bool(record["reviewerId"].strip()))


def independent_reviewer(review, scope):
    """Require an identified reviewer outside the approved implementation authors."""
    authors = scope.get("implementationAuthorIds")
    return (isinstance(authors, list) and bool(authors)
            and all(isinstance(author, str) and author.strip() == author and author for author in authors)
            and len(set(authors)) == len(authors) and identified_human_approval(review)
            and review["reviewerId"].strip() not in authors)


def reproducible_execution(record):
    """Require the execution details specified by docs/100 section 8.2."""
    def text(value):
        return isinstance(value, str) and bool(value.strip())
    environment = record.get("environment")
    # The current contract records equality assertions. Preserve JSON types
    # so Python's True == 1 cannot turn a contradiction into a pass.
    try:
        expected = json.dumps(record.get("expected"), sort_keys=True, allow_nan=False)
        actual = json.dumps(record.get("actual"), sort_keys=True, allow_nan=False)
    except (TypeError, ValueError):
        return False
    if expected != actual:
        return False
    return (text(record.get("testId")) and text(record.get("command"))
            and (text(environment) or isinstance(environment, dict) and bool(environment))
            and all(key in record and record[key] is not None
                    and (not isinstance(record[key], str) or text(record[key]))
                    for key in ("expected", "actual")))


def current_passing_execution(record, scope, identity):
    """An explicit stale, synthetic or unexecuted record cannot support a gate."""
    return (isinstance(record, dict) and record.get("provenance") == "execution"
            and record.get("result") == "pass" and record.get("freshness") in (None, "current")
            and record.get("synthetic") is not True
            and all(record.get(key) == scope.get(key) for key in identity)
            and reproducible_execution(record))


def artifact_digest(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Evidence file is missing or outside the evidence directory")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def browser_performance_valid(root, item, scope):
    """Validate raw browser trials for the existing M2 P0 performance targets."""
    try:
        relative = item["artifact"]
        path = (root / relative).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
            return False
        report = json.loads(path.read_text(encoding="utf8"))
        if (report.get("error") or report.get("smoke") is not False
                or report.get("snapshotMatches") is not True
                or report.get("expectedSnapshotId") != scope.get("snapshotId")):
            return False
        if (any(report.get(k) != scope.get(k) for k in
                ("baselineCommit", "snapshotId", "profileId", "fixtureDigest"))
                or not isinstance(report.get("browser"), str) or not report["browser"].strip()
                or report.get("viewport") != [1920, 1080]):
            return False
        host = report.get("hostViewport")
        if (not isinstance(host, list) or len(host) != 2
                or any(type(n) is not int or n < minimum for n, minimum in zip(host, (1920, 1080)))
                or report.get("frameFullyVisible") is not True
                or type(report.get("devicePixelRatio")) not in (int, float)
                or report["devicePixelRatio"] != 1):
            return False
        intervals = report.get("frameIntervals")
        if (not isinstance(intervals, list) or len(intervals) != 8
                or any(type(x) not in (int, float) or not 0 < x <= 1000 for x in intervals)
                or sorted(intervals)[3] > 100):
            return False
        fixture = report["fixture"]
        if any(type(fixture.get(k)) is not int or fixture[k] < minimum for k, minimum in
               (("requirements", 10000), ("traces", 50000), ("rtlLines", 1000000))):
            return False
        for metric, (limit, marker, cache) in M2_BROWSER_METRICS.items():
            sample = report["metrics"][metric]
            if sample.get("marker") != marker or sample.get("cache") != cache:
                return False
            if metric == "B03":
                trials = sample["trials"]
                targets = [trial.get("artifactId") for trial in trials]
                if (len(targets) != 30 or any(not isinstance(t, str) or not t for t in targets)
                        or len(set(targets)) != 30
                        or any(trial.get("applicationWarm") is not True
                               or trial.get("targetPreviouslyOpened") is not False for trial in trials)):
                    return False
            result = summarize_trials(sample["trials"], required_count=30, goal_ms=limit)
            if result["verdict"] != "pass":
                return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def evaluate(scope, gates, evidence, root, requirement_gates=None, findings=None):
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
        if not isinstance(rows, list):
            block("INVALID_OR_DUPLICATE_ID", kind)
            continue
        for row in rows:
            if not isinstance(row, dict):
                block("INVALID_OR_DUPLICATE_ID", kind)
                continue
            key = row.get("id")
            if not isinstance(key, str) or not key or key in index:
                block("INVALID_OR_DUPLICATE_ID", kind)
            else:
                index[key] = row
    approval_ref = scope.get("approvalRef")
    approval = evidence_map.get(approval_ref) if isinstance(approval_ref, str) else None
    if (scope.get("stage") not in ("M0", "M1", "M2", "M3", "M4", "M5")
            or not isinstance(scope.get("policyDigest"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", scope["policyDigest"])
            or not identified_human_approval(approval)
            or approval.get("scopeDigest") != scope_digest(scope)
            or any(approval.get(k) != scope.get(k) for k in identity)):
        block("SCOPE_APPROVAL_MISSING_OR_STALE", "scope")
    else:
        try:
            if artifact_digest(root, approval["artifact"]) != approval["sha256"]:
                block("ARTIFACT_DIGEST_MISMATCH", approval["id"])
        except (OSError, ValueError, TypeError, KeyError):
            block("ARTIFACT_UNAVAILABLE", "scope")
    for gate_id in sorted(set(required)):
        gate = gate_map.get(gate_id)
        if not gate:
            block("GATE_MISSING", gate_id)
            continue
        status = gate.get("status")
        if not isinstance(status, str) or status not in STATUSES:
            block("INVALID_STATUS", gate_id)
            continue
        if status == "NA":
            # Release gates themselves cannot be waived by declaring them NA.
            approval_ref = gate.get("approvalRef")
            approval = evidence_map.get(approval_ref) if isinstance(approval_ref, str) else None
            if (gate_id in REQUIRED_GATES or not gate.get("reason") or not approval
                    or approval.get("gateId") != gate_id
                    or not identified_human_approval(approval)
                    or approval.get("scopeDigest") != scope_digest(scope)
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
            if (item.get("provenance") != "execution" or item.get("result") != "pass"
                    or item.get("freshness") not in (None, "current") or item.get("synthetic") is True):
                block("EVIDENCE_NOT_PASS", ref)
                continue
            if not reproducible_execution(item):
                block("REPRODUCTION_MISSING", ref)
            if gate_id == "performance" and scope.get("stage") == "M2" and not browser_performance_valid(root, item, scope):
                block("BROWSER_PERFORMANCE_UNVERIFIED", ref)
            if gate_id == "independent_review":
                review_ref = item.get("reviewRef")
                review = evidence_map.get(review_ref) if isinstance(review_ref, str) else None
                if (item.get("reviewerType") != "human" or not review
                        or not independent_reviewer(review, scope) or review.get("gateId") != gate_id
                        or review.get("scopeDigest") != scope_digest(scope)
                        or review.get("reviewedEvidenceId") != ref
                        or review.get("reviewedEvidenceSha256") != item.get("sha256")
                        or any(review.get(k) != scope.get(k) for k in identity)):
                    block("HUMAN_REVIEW_MISSING", ref)
                else:
                    try:
                        if artifact_digest(root, review["artifact"]) != review["sha256"]:
                            block("ARTIFACT_DIGEST_MISMATCH", review_ref)
                    except (OSError, ValueError, TypeError, KeyError):
                        block("ARTIFACT_UNAVAILABLE", review_ref)
            try:
                if artifact_digest(root, item["artifact"]) != item["sha256"]:
                    block("ARTIFACT_DIGEST_MISMATCH", ref)
            except (OSError, ValueError, TypeError, KeyError):
                block("ARTIFACT_UNAVAILABLE", ref)
    # A passing aggregate MUST gate cannot establish individual coverage.
    # Scope membership and evidence must agree for every declared requirement.
    memberships = {}
    for field in ("requirementIds", "acceptanceIds", "devTaskIds"):
        values = scope.get(field)
        if (not isinstance(values, list) or not values or
                any(not isinstance(v, str) or not v for v in values) or len(set(values)) != len(values)):
            block("SCOPE_MEMBERSHIP_INVALID", field)
            values = []
        memberships[field] = set(values)
    stage = scope.get("stage")
    if stage in ("M0", "M1"):
        block("STAGE_POLICY_NOT_IMPLEMENTED", stage)
    if stage in ("M2", "M3", "M4", "M5"):
        # Later stages retain MVP obligations and need their own reviewed
        # policy before this evaluator can establish readiness for them.
        if stage != "M2":
            block("STAGE_POLICY_NOT_IMPLEMENTED", stage)
        if stage == "M2" and scope.get("policyDigest") != m2_policy_digest():
            block("M2_POLICY_MISMATCH", "scope")
        try:
            if scope.get("requirementMappingDigest") != mapping_digest(requirement_gates):
                block("REQUIREMENT_MAPPING_UNAPPROVED", "scope")
        except ValueError:
            block("REQUIREMENT_MAPPING_UNAPPROVED", "scope")
        for field, minimum in (("requirementIds", M2_REQUIREMENTS),
                               ("acceptanceIds", M2_ACCEPTANCE), ("devTaskIds", M2_DEV_TASKS)):
            for missing in sorted(minimum - memberships[field]):
                block("M2_SCOPE_ITEM_OMITTED", missing)
    excluded = scope.get("excludedIds", [])
    if (not isinstance(excluded, list) or any(not isinstance(v, str) for v in excluded)
            or set(excluded) & set().union(*memberships.values())):
        block("SCOPE_EXCLUSIONS_INVALID", "scope")
    must_refs = gate_map.get("must", {}).get("evidenceRefs", [])
    must_refs = set(must_refs) if isinstance(must_refs, list) and all(isinstance(r, str) for r in must_refs) else set()
    rows = requirement_gates if isinstance(requirement_gates, list) else []
    seen, covered_req, covered_at, covered_dev = set(), set(), set(), set()
    for row in rows:
        if not isinstance(row, dict):
            block("REQUIREMENT_GATE_INVALID", "requirements")
            continue
        req, at, dev = row.get("requirementId"), row.get("acceptanceId"), row.get("devTaskId")
        if (not all(isinstance(x, str) for x in (req, at, dev)) or
                req not in memberships["requirementIds"] or (req, at, dev) in seen or
                at not in memberships["acceptanceIds"] or dev not in memberships["devTaskIds"]):
            block("REQUIREMENT_GATE_INVALID", str(req))
            continue
        seen.add((req, at, dev)); covered_req.add(req); covered_at.add(at); covered_dev.add(dev)
        if row.get("status") != "pass":
            block("REQUIREMENT_GATE_NOT_PASS", req)
            continue
        refs = row.get("evidenceRefs")
        if not isinstance(refs, list) or not refs or any(not isinstance(r, str) for r in refs):
            block("REQUIREMENT_EVIDENCE_MISSING", req)
            continue
        for ref in refs:
            item = evidence_map.get(ref)
            if (ref not in must_refs or not current_passing_execution(item, scope, identity) or item.get("gateId") != "must"
                    or item.get("requirementId") != req or item.get("acceptanceId") != at
                    or item.get("devTaskId") != dev):
                block("REQUIREMENT_EVIDENCE_MISMATCH", req)
                continue
            try:
                if artifact_digest(root, item["artifact"]) != item["sha256"]:
                    block("ARTIFACT_DIGEST_MISMATCH", ref)
            except (OSError, ValueError, TypeError, KeyError):
                block("ARTIFACT_UNAVAILABLE", ref)
    for field, covered in (("requirementIds", covered_req), ("acceptanceIds", covered_at), ("devTaskIds", covered_dev)):
        for missing in sorted(memberships[field] - covered):
            block("SCOPE_ITEM_UNCOVERED", missing)
    if not isinstance(findings, list):
        block("FINDINGS_UNKNOWN", "findings")
        findings = []
    seen_findings = set()
    for finding in findings:
        fid = finding.get("id") if isinstance(finding, dict) else None
        if (not isinstance(fid, str) or not fid or fid in seen_findings
                or not isinstance(finding.get("kind"), str) or finding["kind"] not in FINDING_KINDS):
            block("FINDING_INVALID", str(fid))
            continue
        seen_findings.add(fid)
        # A risk approval never converts an open finding or known FAIL into a pass.
        if finding.get("status") == "open":
            block("FINDING_BLOCKING", fid)
        elif finding.get("status") == "resolved":
            resolution_ref = finding.get("resolutionRef")
            fix = evidence_map.get(resolution_ref) if isinstance(resolution_ref, str) else None
            if (not current_passing_execution(fix, scope, identity)
                    or not isinstance(fix.get("resolvedFindingIds"), list)
                    or fid not in fix["resolvedFindingIds"]):
                block("FINDING_RESOLUTION_UNVERIFIED", fid)
            else:
                try:
                    if artifact_digest(root, fix["artifact"]) != fix["sha256"]:
                        block("FINDING_RESOLUTION_UNVERIFIED", fid)
                except (OSError, ValueError, TypeError, KeyError):
                    block("FINDING_RESOLUTION_UNVERIFIED", fid)
        else:
            block("FINDING_INVALID", fid)
    if not blockers:
        decision = "ready_for_review"
    elif all(b["code"] in UNKNOWN_CODES for b in blockers):
        decision = "unknown"
    else:
        decision = "not_ready"
    # A human decision must be invalidated when passing evidence changes too.
    # Bind the exact reviewed inputs, including artifact hashes, to the result.
    reviewed = {"scope": scope, "gates": gates, "evidence": evidence,
                "requirementGates": requirement_gates, "findings": findings}
    digest = hashlib.sha256(json.dumps(reviewed, sort_keys=True, separators=(",", ":"),
                                       ensure_ascii=False).encode("utf8")).hexdigest()
    return {"decision": decision, "blockers": blockers, "evidenceDigest": digest,
            "scopeDigest": scope_digest(scope)}


def collect_report(scope, gates, evidence, requirement_gates, blockers):
    """List what is not accepted and how each execution record can be repeated."""
    gates = [g for g in gates if isinstance(g, dict)]
    rows = [r for r in requirement_gates if isinstance(r, dict)] if isinstance(requirement_gates, list) else []
    unaccepted = {"gates": [], "requirements": [], "acceptance": [], "devTasks": []}
    gate_map = {g.get("id"): g for g in gates if isinstance(g.get("id"), str)}
    required = scope.get("requiredGateIds", [])
    required = {v for v in required if isinstance(v, str)} if isinstance(required, list) else set()
    required.update(REQUIRED_GATES)
    unblocked = set()
    for gate_id in sorted(required):
        gate = gate_map.get(gate_id)
        targets = {gate_id}
        refs = gate.get("evidenceRefs", []) if gate else []
        if isinstance(refs, list):
            targets.update(ref for ref in refs if isinstance(ref, str))
        reasons = sorted({b["code"] for b in blockers if b["target"] in targets})
        if gate is None:
            unaccepted["gates"].append(dict(id=gate_id, status="not_run", reasons=reasons or ["GATE_MISSING"]))
        elif reasons and gate.get("status") in ("pass", "NA"):
            unaccepted["gates"].append(dict(id=gate_id, status=gate.get("status"), reasons=reasons))
        elif gate.get("status") in ("pass", "NA"):
            unblocked.add(gate_id)
    for gate in sorted(gates, key=lambda g: str(g.get("id"))):
        if gate.get("id") in required and gate.get("id") not in unblocked and gate.get("status") not in ("pass", "NA"):
            unaccepted["gates"].append({"id": gate.get("id"), "status": gate.get("status", "not_run")})
    blocked = {b["target"] for b in blockers if b["code"].startswith("REQUIREMENT_")
               or b["code"] in ("SCOPE_ITEM_UNCOVERED", "M2_SCOPE_ITEM_OMITTED",
                                "ARTIFACT_DIGEST_MISMATCH", "ARTIFACT_UNAVAILABLE")}
    covered = {"requirements": set(), "acceptance": set(), "devTasks": set()}
    for row in rows:
        values = [row.get(field) for field in ("requirementId", "acceptanceId", "devTaskId")]
        if not all(isinstance(value, str) for value in values):
            continue
        refs = row.get("evidenceRefs")
        refs = refs if isinstance(refs, list) and all(isinstance(ref, str) for ref in refs) else []
        if row.get("status") != "pass" or not refs or blocked.intersection([*values, *refs]):
            blocked.update(values)
        for key, value in zip(covered, values):
            covered[key].add(value)
    for field, key in (("requirementIds", "requirements"), ("acceptanceIds", "acceptance"), ("devTaskIds", "devTasks")):
        values = scope.get(field)
        for value in sorted(values) if isinstance(values, list) and all(isinstance(v, str) for v in values) else []:
            if value in blocked or value not in covered[key]:
                unaccepted[key].append(value)
    reproduction = []
    for item in evidence:
        if isinstance(item, dict) and item.get("provenance") == "execution":
            reproduction.append({"id": item.get("id"), "gateId": item.get("gateId"), "result": item.get("result"),
                                 "reproducible": reproducible_execution(item), "testId": item.get("testId"),
                                 "command": item.get("command"), "environment": item.get("environment"),
                                 "expected": item.get("expected"), "actual": item.get("actual"),
                                 **{k: item.get(k) for k in ("baselineCommit", "snapshotId", "profileId", "fixtureDigest")},
                                 "artifact": item.get("artifact"), "sha256": item.get("sha256")})
    return {"unaccepted": unaccepted, "reproduction": reproduction}


def verify_distribution(directory):
    """Cross-check manifest, wheel files and the hash-locked dependency list."""
    import release_bundle
    from zipfile import BadZipFile
    directory = Path(directory)
    release_bundle.verify(directory)
    locked = {}
    def normalized(name):
        return re.sub(r'[-_.]+', '-', name).lower()
    for line in (directory / "requirements.lock").read_text(encoding="utf8").splitlines():
        match = re.fullmatch(r"(\S+)==(\S+) --hash=sha256:([a-f0-9]{64})", line)
        if not match:
            raise ValueError(f"Invalid lock line: {line}")
        if match[3] in locked or normalized(match[1]) in {v[0] for v in locked.values()}:
            raise ValueError("Duplicate locked dependency")
        locked[match[3]] = (normalized(match[1]), match[2])
    wheel_paths = list((directory / "wheels").glob("*.whl"))
    wheels = {release_bundle.digest(p): p for p in wheel_paths}
    if len(wheels) != len(wheel_paths):
        raise ValueError("Duplicate wheel digest")
    if set(locked) != set(wheels):
        raise ValueError("Locked dependencies and wheel files differ")
    sbom = json.loads((directory / "sbom.json").read_text(encoding="utf8"))
    packages = {p["sha256"]: p for p in sbom["packages"]}
    if len(packages) != len(sbom["packages"]) or set(packages) != set(wheels):
        raise ValueError("SBOM and wheel files differ")
    for sha, path in wheels.items():
        try:
            actual = release_bundle.wheel_info(path)
        except BadZipFile as exc:
            raise ValueError("Invalid wheel archive") from exc
        declared = packages[sha]
        if ((normalized(actual['name']), actual['version']) != locked[sha]
                or (declared.get('name'), declared.get('version'), declared.get('file'))
                != (actual['name'], actual['version'], path.name)):
            raise ValueError("Wheel metadata, lock and SBOM differ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--bundle", type=Path, help="offline distribution directory to cross-check")
    args = parser.parse_args()
    try:
        data = json.loads(args.manifest.read_text(encoding="utf8"))
        result = evaluate(data["scope"], data["gates"], data["evidence"], args.manifest.parent,
                          data.get("requirementGates"), data.get("findings"))
        result.update(collect_report(data["scope"], data["gates"], data["evidence"],
                                     data.get("requirementGates"), result["blockers"]))
        if args.bundle:
            try:
                verify_distribution(args.bundle)
                result["distribution"] = "verified"
            except (OSError, ValueError, KeyError, TypeError) as error:
                result["distribution"] = f"unverified: {error}"
                result["blockers"].append({"code": "DISTRIBUTION_UNVERIFIED", "target": "bundle"})
                result["decision"] = "not_ready"
        else:
            result["distribution"] = "not_checked"
            result["blockers"].append({"code": "DISTRIBUTION_NOT_CHECKED", "target": "bundle"})
            result["decision"] = "not_ready"
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(2, f"Invalid release manifest: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["decision"] != "ready_for_review")


if __name__ == "__main__":
    raise SystemExit(main())
