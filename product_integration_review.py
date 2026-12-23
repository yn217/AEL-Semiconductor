"""Cross-review end criteria for docs/100 section 8.4 (candidate contract)."""
import json
from pathlib import Path

REVIEW_IDS = ("REV-01", "REV-02", "REV-03", "REV-04", "REV-05", "REV-06")
RESULTS = ("pass", "fail", "incomplete", "not_run")
FORBIDDEN_RATE_KEYS = {"releaseRate", "completionRate", "specCompleteness", "detailedCount", "detailedRatio"}
SCHEMA = Path(__file__).resolve().parent / "contracts" / "schemas" / "product-integration-candidate.schema.json"


def check_review(review, current_digests=None):
    """Return a list of problem codes; the list is empty only for a valid review."""
    if not isinstance(review, dict):
        return ["NOT_OBJECT"]
    problems = [f"FORBIDDEN_RATE:{k}" for k in sorted(FORBIDDEN_RATE_KEYS & review.keys())]
    if review.get("reviewId") not in REVIEW_IDS:
        problems.append("REVIEW_ID_UNKNOWN")
    targets = review.get("targetDigests")
    if not isinstance(targets, dict) or not targets:
        problems.append("TARGET_DIGEST_MISSING")
    elif current_digests is not None:
        for path, d in sorted(targets.items()):
            if current_digests.get(path) != d:
                problems.append(f"DIGEST_STALE:{path}")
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


def review_status(review, current_digests=None):
    problems = check_review(review, current_digests)
    if any(p.startswith("DIGEST_STALE") for p in problems):
        return "stale"
    if problems:
        return "unknown"
    if review["verification"]["result"] == "fail" or review["approval"]["state"] == "rejected":
        return "fail"
    if review["verification"]["result"] == "pass" and review["approval"]["state"] == "approved":
        return "pass"
    return "incomplete"


def summarize(reviews, current_digests=None):
    """Per-REV status. Missing or duplicated reviews are 'unknown'; no ratio is ever produced."""
    by_id = {}
    for r in reviews:
        rid = r.get("reviewId") if isinstance(r, dict) else None
        if rid in REVIEW_IDS:
            by_id[rid] = None if rid in by_id else r
    statuses = {rid: "unknown" if by_id.get(rid) is None else review_status(by_id[rid], current_digests)
                for rid in REVIEW_IDS}
    return {"reviews": statuses, "allPass": all(s == "pass" for s in statuses.values())}


def load_schema():
    return json.loads(SCHEMA.read_text(encoding="utf-8"))["$defs"]["crossReview"]
