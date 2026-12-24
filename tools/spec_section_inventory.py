"""Inventory numbered specification sections and validate digest-bound review records.

This is a tracking aid. A reviewed record is a human assertion, not semantic proof.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

DOCUMENT = re.compile(r"^(\d{2,3})-.+\.md$")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def review_bytes(raw):
    """Match Git text checkout line endings across Windows and Unix."""
    return raw.replace(b"\r\n", b"\n")


def sections(path, raw):
    """Partition every source line once, including text preceding the first heading."""
    lines = raw.decode("utf8").splitlines(keepends=True)
    starts = [(0, "preamble", 0)]
    fence = None
    for i, line in enumerate(lines):
        stripped = line.rstrip("\r\n")
        marker = FENCE.match(stripped)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        heading = HEADING.match(stripped)
        if heading:
            item = (i, heading[2].rstrip("#").rstrip(), len(heading[1]))
            if i == 0:
                starts[0] = item
            else:
                starts.append(item)
    result = []
    for n, (start, title, level) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(lines)
        if start == end:
            continue
        content = "".join(lines[start:end]).encode("utf8")
        result.append(dict(id=f"{path}#section-{n + 1}", title=title, level=level,
                           startLine=start + 1, endLine=end, sectionDigest=digest(review_bytes(content))))
    return result


def inventory(root, receipts=()):
    """Preserve duplicate document numbers by using relative paths as identities."""
    root = Path(root)
    records = {}
    for receipt in receipts:
        if not isinstance(receipt, dict) or not isinstance(receipt.get("sectionId"), str):
            raise ValueError("Invalid review record")
        key = receipt["sectionId"]
        if key in records:
            raise ValueError("Duplicate review record: " + key)
        if receipt.get("state") not in ("reviewed", "finding", "unresolved"):
            raise ValueError("Invalid review state: " + key)
        records[key] = receipt
    documents, seen = [], set()
    for file in sorted((root / "docs").glob("*.md")):
        if not DOCUMENT.fullmatch(file.name):
            continue
        path = file.relative_to(root).as_posix()
        raw = file.read_bytes()
        document_digest = digest(review_bytes(raw))
        items = sections(path, raw)
        for item in items:
            key = item["id"]
            seen.add(key)
            review = records.get(key)
            state = "unread"
            if review:
                if review.get("documentDigest") != document_digest or review.get("sectionDigest") != item["sectionDigest"]:
                    state = "stale"
                elif not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
                    state = "unresolved"
                elif not isinstance(review.get("evidenceRefs"), list) or not review["evidenceRefs"] or not all(
                        isinstance(ref, str) and ref.strip() for ref in review["evidenceRefs"]):
                    state = "unresolved"
                elif review["state"] == "finding" and (
                        not isinstance(review.get("findingRefs"), list) or not review["findingRefs"] or
                        not all(isinstance(ref, str) and ref.strip() for ref in review["findingRefs"])):
                    state = "unresolved"
                else:
                    state = review["state"]
            item["state"] = state
            if review:
                item["review"] = review
        documents.append(dict(path=path, documentDigest=document_digest, sections=items))
    counts = {}
    for doc in documents:
        for item in doc["sections"]:
            counts[item["state"]] = counts.get(item["state"], 0) + 1
    numbers = {int(DOCUMENT.fullmatch(Path(doc["path"]).name)[1]) for doc in documents}
    return dict(documents=documents, counts=counts, missingDocumentNumbers=sorted(set(range(1, 101)) - numbers),
                unknownReviewIds=sorted(set(records) - seen))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--reviews", type=Path, help="JSON array of review records")
    args = parser.parse_args()
    reviews = json.loads(args.reviews.read_text("utf8")) if args.reviews else []
    if not isinstance(reviews, list):
        parser.error("reviews must be an array")
    print(json.dumps(inventory(args.root, reviews), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
