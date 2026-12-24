"""Cross-review end criteria for docs/100 section 8.4 (candidate contract)."""
import json
from pathlib import Path

REVIEW_IDS = ("REV-01", "REV-02", "REV-03", "REV-04", "REV-05", "REV-06")
RESULTS = ("pass", "fail", "incomplete", "not_run")
FORBIDDEN_RATE_KEYS = {"releaseRate", "completionRate", "specCompleteness", "detailedCount", "detailedRatio"}
SCHEMA = Path(__file__).resolve().parent / "contracts" / "schemas" / "product-integration-candidate.schema.json"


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
    if not isinstance(targets, dict) or not targets:
        problems.append("TARGET_DIGEST_MISSING")
    elif current_digests is not None:
        for path, d in sorted(targets.items()):
            if current_digests.get(path) != d:
                problems.append(f"DIGEST_STALE:{path}")
    if expected_documents is not None and review.get("reviewId") == "REV-01":
        covered = set(targets) if isinstance(targets, dict) else set()
        problems.extend(f"DOCUMENT_NOT_COVERED:{d}" for d in sorted(set(expected_documents) - covered))
    for key in ("findingIds", "diffRefs"):
        value = review.get(key)
        if not isinstance(value, list):
            problems.append(f"{key.upper()}_MISSING")
        elif len(set(map(str, value))) != len(value):
            problems.append(f"{key.upper()}_DUPLICATE")
    verification = review.get("verification")
    if not isinstance(verification, dict) or verification.get("result") not in RESULTS:
        problems.append("VERIFICATION_MISSING")
    approval = review.get("approval")
    if not isinstance(approval, dict) or approval.get("state") not in ("unapproved", "approved", "rejected"):
        problems.append("APPROVAL_MISSING")
    elif approval["state"] == "approved":
        if approval.get("approverKind") != "human" or not approval.get("approver") or not approval.get("decidedAt"):
            problems.append("APPROVAL_NOT_HUMAN")
    return problems


def review_status(review, current_digests=None, expected_documents=None):
    problems = check_review(review, current_digests, expected_documents)
    if any(p.startswith("DIGEST_STALE") for p in problems):
        return "stale"
    if problems:
        return "unknown"
    if review["verification"]["result"] == "fail" or review["approval"]["state"] == "rejected":
        return "fail"
    if review["verification"]["result"] == "pass" and review["approval"]["state"] == "approved":
        return "pass"
    return "incomplete"


def summarize(reviews, current_digests=None, expected_documents=None):
    """Per-REV status. Missing or duplicated reviews are 'unknown'; no ratio is ever produced."""
    by_id = {}
    for r in reviews:
        rid = r.get("reviewId") if isinstance(r, dict) else None
        if rid in REVIEW_IDS:
            by_id[rid] = None if rid in by_id else r
    statuses = {rid: "unknown" if by_id.get(rid) is None else review_status(by_id[rid], current_digests, expected_documents)
                for rid in REVIEW_IDS}
    return {"reviews": statuses, "allPass": all(s == "pass" for s in statuses.values())}


def load_schema():
    return json.loads(SCHEMA.read_text(encoding="utf-8"))["$defs"]["crossReview"]


def save_review(review, directory):
    """Persist a review as <directory>/<reviewId>.json; refuses malformed reviews."""
    problems = check_review(review)
    if any(not p.startswith("DIGEST_STALE") for p in problems):
        raise ValueError(f"review not storable: {problems}")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{review['reviewId']}.json"
    path.write_text(json.dumps(review, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return path


def load_reviews(directory):
    directory = Path(directory)
    if not directory.is_dir():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("REV-*.json"))]
