"""Verify locally supplied GUI run evidence without exposing its contents."""
import hashlib
import json
from pathlib import Path
import re

DIGEST_FIELDS = ("logDigest", "screenshotDigest", "traceDigest")
SECRET_PATTERNS = (
    re.compile(rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"),
    re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16})\b"),
    re.compile(rb"authorization\s*:\s*bearer\s+[A-Za-z0-9._~+/=-]{16,}", re.I),
)


def verify_execution_report(run, obligations, root):
    """Validate a bounded machine result report against the run and individual expectations.

    A matching hash alone cannot establish that a test executed its assertions.
    This checks the submitted report, not the identity of the test runner.
    """
    if root is None:
        return ["EXECUTION_REPORT_ROOT_REQUIRED"]
    digest = run.get("executionReportDigest")
    name = (run.get("evidenceFiles") or {}).get("executionReportDigest")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) or not isinstance(name, str):
        return ["EXECUTION_REPORT_REQUIRED"]
    try:
        root = Path(root).resolve(strict=True)
        path = (root / name).resolve(strict=True)
        if Path(name).is_absolute() or not path.is_relative_to(root) or not path.is_file():
            return ["EXECUTION_REPORT_PATH_INVALID"]
        with path.open("rb") as stream:
            raw = stream.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != digest:
            return ["EXECUTION_REPORT_DIGEST_MISMATCH"]
        report = json.loads(raw)
        keys = ("runId", "commitSha", "specRevision", "fixtureDigest", "testVersion", "browser")
        if not isinstance(report, dict) or any(report.get(k) != run.get(k) for k in keys):
            return ["EXECUTION_REPORT_BINDING_MISMATCH"]
        rows = report.get("results")
        expected = set(run.get("obligationIds") or [])
        if not isinstance(rows, list) or len(rows) != len(expected):
            return ["EXECUTION_REPORT_COVERAGE_MISMATCH"]
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                return ["EXECUTION_REPORT_INVALID_RESULT"]
            oid = row.get("obligationId")
            if oid not in expected or oid in seen or oid not in obligations:
                return ["EXECUTION_REPORT_COVERAGE_MISMATCH"]
            seen.add(oid)
            if (row.get("result") != "PASS" or not isinstance(row.get("testId"), str) or not row["testId"]
                    or row.get("testMethod") != obligations[oid].get("testMethod")):
                return ["EXECUTION_REPORT_INVALID_RESULT"]
            assertions = row.get("assertions")
            if not isinstance(assertions, list) or not assertions:
                return ["EXECUTION_REPORT_ASSERTIONS_REQUIRED"]
            oracle = obligations[oid].get("assertionOracle")
            if not isinstance(oracle, dict) or not oracle or any(not isinstance(k, str) or not k for k in oracle):
                return ["OBLIGATION_ASSERTION_ORACLE_REQUIRED"]
            ids = set()
            for assertion in assertions:
                if (not isinstance(assertion, dict) or not isinstance(assertion.get("id"), str)
                        or not assertion["id"] or assertion["id"] in ids or "expected" not in assertion
                        or "actual" not in assertion or assertion.get("result") != "PASS"
                        or json.dumps(assertion["expected"], sort_keys=True) != json.dumps(assertion["actual"], sort_keys=True)):
                    return ["EXECUTION_REPORT_ASSERTION_FAILED"]
                ids.add(assertion["id"])
                if (assertion["id"] not in oracle or
                        json.dumps(assertion["expected"], sort_keys=True, allow_nan=False) !=
                        json.dumps(oracle[assertion["id"]], sort_keys=True, allow_nan=False)):
                    return ["EXECUTION_REPORT_ORACLE_MISMATCH"]
            if ids != set(oracle):
                return ["EXECUTION_REPORT_ORACLE_COVERAGE_MISMATCH"]
        return [] if seen == expected else ["EXECUTION_REPORT_COVERAGE_MISMATCH"]
    except (OSError, ValueError, TypeError, RuntimeError):
        return ["EXECUTION_REPORT_UNAVAILABLE"]


def verify_run_evidence(runs, root):
    """Check evidenceFiles mappings against the digest fields in each run.

    Paths are relative to the explicitly supplied evidence root. No network
    requests are made and evidence contents are never included in the report.
    """
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("evidence root must be a directory")
    results = []
    for run in runs:
        errors = []
        files = run.get("evidenceFiles") or {}
        if not isinstance(files, dict):
            files = {}
            errors.append("INVALID_EVIDENCE_FILES")
        for field in DIGEST_FIELDS:
            digest = run.get(field)
            if not digest:
                continue
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                errors.append(field + ":INVALID_DIGEST")
                continue
            name = files.get(field)
            if not isinstance(name, str) or not name or Path(name).is_absolute():
                errors.append(field + ":RELATIVE_PATH_REQUIRED")
                continue
            try:
                path = (root / name).resolve(strict=True)
                if not path.is_relative_to(root) or not path.is_file():
                    errors.append(field + ":OUTSIDE_ROOT_OR_NOT_FILE")
                    continue
                h = hashlib.sha256()
                size, tail, sensitive = 0, b"", False
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        h.update(block)
                        size += len(block)
                        if field == "logDigest":
                            sample = tail + block
                            sensitive |= any(pattern.search(sample) is not None for pattern in SECRET_PATTERNS)
                            tail = sample[-512:]
                if not size:
                    errors.append(field + ":EMPTY_FILE")
                if sensitive:
                    errors.append(field + ":POSSIBLE_SECRET")
                if h.hexdigest() != digest:
                    errors.append(field + ":DIGEST_MISMATCH")
            except (OSError, ValueError, RuntimeError):
                errors.append(field + ":UNAVAILABLE")
        if run.get("result") == "PASS" and not any(run.get(f) for f in DIGEST_FIELDS):
            errors.append("PASS_WITHOUT_EVIDENCE")
        elif run.get("result") == "PASS" and not (run.get("logDigest") or run.get("traceDigest")):
            errors.append("PASS_WITHOUT_EXECUTION_EVIDENCE")
        results.append(dict(runId=run.get("runId"), errors=errors))
    return dict(status="BLOCKED" if not results or any(r["errors"] for r in results) else "VERIFIED",
                runs=results)


