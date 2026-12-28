"""Cross-review end criteria for docs/100 section 8.4 (candidate contract)."""

from sael.project.resources import RESOURCE_ROOT
from .release_gate import reproducible_execution
import json
import hashlib
import os
import re
import tempfile
from pathlib import Path

REVIEW_IDS = ("REV-01", "REV-02", "REV-03", "REV-04", "REV-05", "REV-06")
RESULTS = ("pass", "fail", "incomplete", "not_run")
FORBIDDEN_RATE_KEYS = {"releaseRate", "completionRate", "specCompleteness", "detailedCount", "detailedRatio"}
SCHEMA = RESOURCE_ROOT / "contracts" / "schemas" / "product-integration-candidate.schema.json"
SHA256 = re.compile(r"[a-f0-9]{64}\Z")


def review_digest(review):
    """Bind an approval to the review content, excluding the approval itself."""
    content = {k: v for k, v in review.items() if k != "approval"}
    raw = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def current_file_digests(root, paths):
    """Hash explicitly selected local documents or execution artifacts at evaluation time."""
    from security_confidentiality import open_checked
    result = {}
    for path in paths:
        digest = hashlib.sha256()
        with open_checked(root, path) as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        result[path] = digest.hexdigest()
    return result


def document_inventory(root):
    """Inventory numbered project documents for REV-01, including split chapters."""
    folder = Path(root) / "docs"
    if not folder.is_dir():
        return None
    paths, numbers = [], set()
    for path in sorted(folder.glob("*.md")):
        match = re.match(r"^(\d{2,3})[-_]", path.name)
        if match and 1 <= int(match.group(1)) <= 100:
            paths.append("docs/" + path.name)
            numbers.add(int(match.group(1)))
    return paths if numbers == set(range(1, 101)) else None


def _forbidden_keys(value, path=""):
    found = []
    if isinstance(value, dict):
        for k, v in value.items():
            here = f"{path}.{k}" if path else str(k)
            if k in FORBIDDEN_RATE_KEYS:
                found.append(here)
            found.extend(_forbidden_keys(v, here))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            found.extend(_forbidden_keys(v, f"{path}[{i}]"))
    return found


def check_review(review, current_digests=None, expected_documents=None):
    """Return a list of problem codes; the list is empty only for a valid review.

    expected_documents: when given, REV-01 must cover every listed document path."""
    if not isinstance(review, dict):
        return ["NOT_OBJECT"]
    problems = [f"FORBIDDEN_RATE:{k}" for k in sorted(_forbidden_keys(review))]
    if review.get("reviewId") not in REVIEW_IDS:
        problems.append("REVIEW_ID_UNKNOWN")
    targets = review.get("targetDigests")
    if current_digests is not None and not isinstance(current_digests, dict):
        problems.append("CURRENT_DIGESTS_INVALID")
        current_digests = None
    if expected_documents is not None and (not isinstance(expected_documents, (list, tuple, set, frozenset))
            or any(not isinstance(d, str) or not d for d in expected_documents)):
        problems.append("DOCUMENT_INVENTORY_INVALID")
        expected_documents = None
    if not isinstance(targets, dict) or not targets:
        problems.append("TARGET_DIGEST_MISSING")
    else:
        for path, d in targets.items():
            if (not isinstance(path, str) or not re.fullmatch(r"docs/[^/\\]+\.md", path)
                    or not isinstance(d, str) or not SHA256.fullmatch(d)):
                problems.append(f"TARGET_DIGEST_INVALID:{path}")
            elif current_digests is not None and current_digests.get(path) != d:
                problems.append(f"DIGEST_STALE:{path}")
    if expected_documents is not None and review.get("reviewId") == "REV-01":
        covered = set(targets) if isinstance(targets, dict) else set()
        problems.extend(f"DOCUMENT_NOT_COVERED:{d}" for d in sorted(set(expected_documents) - covered))
    for key in ("findingIds", "diffRefs"):
        value = review.get(key)
        if not isinstance(value, list):
            problems.append(f"{key.upper()}_MISSING")
        elif any(not isinstance(v, str) or not v.strip() for v in value):
            problems.append(f"{key.upper()}_INVALID")
        elif len(set(value)) != len(value):
            problems.append(f"{key.upper()}_DUPLICATE")
    verification = review.get("verification")
    if not isinstance(verification, dict) or verification.get("result") not in RESULTS:
        problems.append("VERIFICATION_MISSING")
    approval = review.get("approval")
    if not isinstance(approval, dict) or approval.get("state") not in ("unapproved", "approved", "rejected"):
        problems.append("APPROVAL_MISSING")
    elif approval["state"] == "approved":
        if (approval.get("approverKind") != "human" or not isinstance(approval.get("approver"), str)
                or not approval["approver"].strip() or not isinstance(approval.get("decidedAt"), str)
                or not approval["decidedAt"].strip()):
            problems.append("APPROVAL_NOT_HUMAN")
    return problems


def review_status(review, current_digests=None, expected_documents=None, evidence_records=None, evidence_digests=None):
    problems = check_review(review, current_digests, expected_documents)
    if any(p.startswith("DIGEST_STALE") for p in problems):
        return "stale"
    if problems:
        return "unknown"
    if review["verification"]["result"] == "fail" or review["approval"]["state"] == "rejected":
        return "fail"
    if review["verification"]["result"] == "pass" and review["approval"]["state"] == "approved":
        if not isinstance(current_digests, dict) or (review["reviewId"] == "REV-01" and not expected_documents):
            return "unknown"
        verification, approval = review["verification"], review["approval"]
        refs = verification.get("artifactRefs")
        if (not isinstance(verification.get("command"), str) or not verification["command"].strip()
                or not isinstance(refs, list) or not refs or any(not isinstance(r, str) or not r.strip() for r in refs)
                or len(set(refs)) != len(refs) or not isinstance(evidence_records, dict)
                or not isinstance(evidence_digests, dict)):
            return "unknown"
        for ref in refs:
            record = evidence_records.get(ref)
            if (not isinstance(record, dict) or record.get("reviewId") != review["reviewId"]
                    or record.get("targetDigests") != review["targetDigests"]
                    or record.get("provenance") != "execution" or record.get("result") != "pass"
                    or record.get("freshness") not in (None, "current")
                    or ("synthetic" in record and record["synthetic"] is not False)
                    or not reproducible_execution(record)
                    or record.get("command") != verification["command"]
                    or not isinstance(record.get("artifactDigest"), str)
                    or not SHA256.fullmatch(record["artifactDigest"])
                    or evidence_digests.get(ref) != record["artifactDigest"]):
                return "unknown"
        try:
            digest = review_digest(review)
        except (TypeError, ValueError):
            return "unknown"
        if approval.get("reviewDigest") != digest:
            return "unknown"
        return "pass"
    return "incomplete"


def summarize(reviews, current_digests=None, expected_documents=None, evidence_records=None, evidence_digests=None):
    """Per-REV status. Missing or duplicated reviews are 'unknown'; no ratio is ever produced."""
    by_id = {}
    for r in reviews:
        rid = r.get("reviewId") if isinstance(r, dict) else None
        if rid in REVIEW_IDS:
            by_id[rid] = None if rid in by_id else r
    statuses = {rid: "unknown" if by_id.get(rid) is None else review_status(
        by_id[rid], current_digests, expected_documents, evidence_records, evidence_digests)
                for rid in REVIEW_IDS}
    return {"reviews": statuses, "allPass": all(s == "pass" for s in statuses.values())}


def load_schema():
    return json.loads(SCHEMA.read_text(encoding="utf-8"))["$defs"]["crossReview"]


def save_review(review, directory, *, expected_version=None):
    """Publish a review with immutable content-addressed history.

    When supplied, expected_version must match the current file's SHA-256.
    Concurrent writers fail rather than replacing a file while it is checked.
    """
    problems = check_review(review)
    if any(not p.startswith("DIGEST_STALE") for p in problems):
        raise ValueError(f"review not storable: {problems}")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{review['reviewId']}.json"
    lock = directory / f".{review['reviewId']}.lock"
    raw = json.dumps(review, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False).encode("utf-8")
    with lock.open("xb") as lock_stream:
        lock_stream.close()  # Windows cannot unlink an open lock file.
        try:
            previous = path.read_bytes() if path.exists() else None
            previous_digest = hashlib.sha256(previous).hexdigest() if previous is not None else None
            if expected_version is not None and expected_version != previous_digest:
                raise ValueError("review version changed")
            history = directory / ".history" / review["reviewId"]
            history.mkdir(parents=True, exist_ok=True)
            for data in (previous, raw):
                if data is None:
                    continue
                version = hashlib.sha256(data).hexdigest()
                archive = history / (version + ".json")
                try:
                    with archive.open("xb") as stream:
                        stream.write(data)
                except FileExistsError:
                    if archive.read_bytes() != data:
                        raise ValueError("review history digest mismatch")
            fd, temporary = tempfile.mkstemp(dir=directory, prefix=".review-")
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        finally:
            lock.unlink()
    return path


def load_review_history(directory, review_id):
    """Read and verify archived versions without changing the current review."""
    if review_id not in REVIEW_IDS:
        raise ValueError("unknown review ID")
    history = Path(directory) / ".history" / review_id
    if not history.is_dir():
        return []
    versions = []
    for path in sorted(history.glob("*.json")):
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != path.stem:
            raise ValueError("review history digest mismatch")
        review = json.loads(raw)
        if review.get("reviewId") != review_id:
            raise ValueError("review history ID mismatch")
        versions.append({"version": path.stem, "review": review})
    return versions


def load_reviews(directory):
    directory = Path(directory)
    if not directory.is_dir():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("REV-*.json"))]
