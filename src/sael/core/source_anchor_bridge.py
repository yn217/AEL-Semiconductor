"""Connect verified AEL range anchors to Markdown source occurrences locally."""
import argparse
from bisect import bisect_right
import hashlib
import json
from pathlib import Path
import re

from document_structure import MAX_TEXT
from source_identity import Conflict, SourceLedger
from source_identity_import import stable_source_hash, structure_elements, registered_manifest_digest


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def normalized(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def source_line_starts(text):
    """Use the source index's LF/CRLF lines, including the final empty line.

    str.splitlines also splits Unicode separators such as U+2028, which are
    ordinary source characters for the indexed coordinate contract.
    """
    return [0] + [match.end() for match in re.finditer("\n", text)]


class IntervalIndex:
    """Find containing structural ranges without scanning the document per anchor."""

    def __init__(self, intervals):
        self.items = sorted(intervals)
        self.starts = [item[0] for item in self.items]
        self.size = 1
        while self.size < len(self.items):
            self.size *= 2
        self.ends = [-1] * (2 * self.size)
        for i, (_, end, _) in enumerate(self.items):
            self.ends[self.size + i] = end
        for i in range(self.size - 1, 0, -1):
            self.ends[i] = max(self.ends[2*i], self.ends[2*i+1])

    def containing(self, start, end):
        limit = bisect_right(self.starts, start)
        stack = [(1, 0, self.size)]
        while stack:
            node, left, right = stack.pop()
            if left >= limit or self.ends[node] < end:
                continue
            if right - left == 1:
                yield self.items[left]
                continue
            mid = (left + right) // 2
            stack.extend(((node*2, left, mid), (node*2+1, mid, right)))


def preview(model, ledger, manifest, path):
    """Only map verified anchors of the exact registered Markdown source."""
    path = Path(path).resolve()
    with path.open("rb") as stream:
        data = stream.read(MAX_TEXT + 1)
    if len(data) > MAX_TEXT:
        raise Conflict("Markdown exceeds bridge limit")
    source_hash = hashlib.sha256(data).hexdigest()
    if manifest.get("format") != "markdown" or source_hash != manifest["source"]["hash"]:
        raise Conflict("source does not match Markdown manifest")
    elements = structure_elements(manifest)
    doc, rev = manifest["documentId"], manifest["revisionId"]
    md = registered_manifest_digest(ledger.db, manifest, elements)
    registered = ledger.revision(doc, rev, md)
    if not registered or registered["source_hash"] != source_hash:
        raise Conflict("manifest is not registered with this source hash")
    raw = data.decode("utf8")
    lines = raw.split("\n")
    starts = source_line_starts(raw)
    rows = ledger.db.execute(
        "SELECT occurrence_id, locator FROM occurrences WHERE document_id=? AND revision_id=? AND manifest_digest=?",
        (doc, rev, md)).fetchall()
    intervals = []
    for row in rows:
        loc = json.loads(row["locator"])
        a, b = loc.get("startChar"), loc.get("endChar")
        if loc.get("kind") == "markdown" and isinstance(a, int) and isinstance(b, int) and 0 <= a < b <= len(raw):
            intervals.append((a, b, row["occurrence_id"]))
    index = IntervalIndex(intervals)
    results = []
    for anchor in model.by_kind["Anchor"]:
        art = anchor["artifact"]
        source = model.sources.get(art)
        if not source or source.path.resolve() != path:
            continue
        aid = anchor["id"]
        if (anchor["anchorKind"] != "range" or aid not in model.resolved
                or source.hash != source_hash
                or anchor["snapshot"]["contentHash"] not in (source.hash, source.lf_hash)):
            results.append(dict(anchorId=aid, status="UNVERIFIED"))
            continue
        span = anchor["snapshot"]["span"]
        try:
            first, last = span["startLine"] - 1, span["endLine"] - 1
            if not 0 <= first <= last < len(lines):
                raise ValueError()
            left, right = span["startColumn"] - 1, span["endColumn"] - 1
            if not (0 <= left <= len(lines[first].rstrip("\r\n"))
                    and 0 <= right <= len(lines[last].rstrip("\r\n"))):
                raise ValueError()
            a, b = starts[first] + left, starts[last] + right
            text_hash = anchor["locator"]["textHash"]
            if a >= b or digest(normalized(raw[a:b])) != text_hash:
                raise ValueError()
        except (ValueError, KeyError):
            results.append(dict(anchorId=aid, status="INVALID_SPAN"))
            continue
        matches = [(end - start, start, end, oid) for start, end, oid in index.containing(a, b)]
        if not matches:
            results.append(dict(anchorId=aid, status="UNMAPPED"))
            continue
        size = min(m[0] for m in matches)
        best = [m for m in matches if m[0] == size]
        if len(best) != 1:
            results.append(dict(anchorId=aid, status="AMBIGUOUS"))
            continue
        _, start, end, oid = best[0]
        results.append(dict(anchorId=aid, status="READY", occurrenceId=oid, span=span,
                            relativeStart=a-start, relativeEnd=b-start, textHash=text_hash,
                            elementRawHash=digest(raw[start:end])))
    return results


def commit(ledger, results, path, expected_hash):
    """Persist links and exact origin ranges together after rechecking the file."""
    ledger.db.execute("BEGIN IMMEDIATE")
    try:
        if stable_source_hash(Path(path)) != expected_hash:
            raise Conflict("source changed since preview")
        for r in results:
            if r["status"] != "READY":
                continue
            aid, oid = r["anchorId"], r["occurrenceId"]
            existing = ledger.db.execute(
                "SELECT * FROM anchor_ranges WHERE anchor_id=? AND occurrence_id=?", (aid, oid)).fetchone()
            values = (aid, oid, json.dumps(r["span"], sort_keys=True), r["relativeStart"],
                      r["relativeEnd"], r["textHash"], r["elementRawHash"])
            if existing and tuple(existing) != values:
                raise Conflict("existing anchor range differs")
            ledger.link_anchor(aid, oid)
            ledger.db.execute("INSERT OR IGNORE INTO anchor_ranges VALUES(?,?,?,?,?,?,?)", values)
        ledger.db.execute("COMMIT")
    except Exception:
        ledger.db.execute("ROLLBACK")
        raise


def resolve_range(ledger, anchor_id, path, revision, *, origin_revision=None):
    """Return a precise range only after verifying the target file and raw element."""
    return resolve_ranges(ledger, [anchor_id], path, revision, origin_revision=origin_revision)[0]


def resolve_ranges(ledger, anchor_ids, path, revision, *, origin_revision=None):
    """Resolve a batch against one verified source snapshot and coordinate index."""
    snapshot = None

    def read_snapshot():
        nonlocal snapshot
        if snapshot is None:
            with Path(path).open("rb") as stream:
                data = stream.read(MAX_TEXT + 1)
            if len(data) > MAX_TEXT:
                snapshot = (None, None, None)
            else:
                try:
                    raw = data.decode("utf8")
                except UnicodeDecodeError:
                    snapshot = (None, None, None)
                    return snapshot
                starts = source_line_starts(raw)
                snapshot = (hashlib.sha256(data).hexdigest(), raw, starts)
        return snapshot

    return [_resolve_range(ledger, aid, revision, origin_revision, read_snapshot) for aid in anchor_ids]


def _resolve_range(ledger, anchor_id, revision, origin_revision, read_snapshot):
    result = ledger.resolve_anchor(anchor_id, revision, origin_revision=origin_revision)
    if result.get("status") != "RESOLVED" or result.get("needsReevaluation"):
        return dict(result, rangeStatus="REVIEW_REQUIRED")
    origin = result["origin"]["occurrenceId"]
    mapping = ledger.db.execute("SELECT * FROM anchor_ranges WHERE anchor_id=? AND occurrence_id=?",
                                (anchor_id, origin)).fetchone()
    target = ledger.db.execute(
        "SELECT o.locator, r.source_hash FROM occurrences o JOIN revisions r ON "
        "r.document_id=o.document_id AND r.revision_id=o.revision_id AND r.manifest_digest=o.manifest_digest "
        "WHERE o.occurrence_id=?", (result["current"]["occurrenceId"],)).fetchone()
    if not mapping or not target:
        return dict(result, rangeStatus="REVIEW_REQUIRED")
    source_hash, raw, starts = read_snapshot()
    if source_hash != target["source_hash"]:
        return dict(result, rangeStatus="SOURCE_MISMATCH")
    loc = json.loads(target["locator"])
    a, b = loc.get("startChar"), loc.get("endChar")
    if (loc.get("kind") != "markdown" or not isinstance(a, int) or not isinstance(b, int)
            or not 0 <= a < b <= len(raw) or digest(raw[a:b]) != mapping["element_raw_hash"]):
        return dict(result, rangeStatus="REVIEW_REQUIRED")
    left, right = a + mapping["relative_start"], a + mapping["relative_end"]
    if not a <= left < right <= b or digest(normalized(raw[left:right])) != mapping["text_hash"]:
        return dict(result, rangeStatus="REVIEW_REQUIRED")
    first, last = bisect_right(starts, left) - 1, bisect_right(starts, right) - 1
    return dict(result, rangeStatus="VERIFIED", span=dict(startLine=first+1, startColumn=left-starts[first]+1,
                endLine=last+1, endColumn=right-starts[last]+1))


def main():
    import model_loader
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--commit", action="store_true")
    resolve = parser.add_mutually_exclusive_group()
    resolve.add_argument("--resolve-anchor", help="Read a verified range in the manifest revision")
    resolve.add_argument("--resolve-anchors", nargs="+", help="Read multiple verified ranges from one source snapshot")
    parser.add_argument("--origin-revision", nargs=2, metavar=("REVISION", "MANIFEST_DIGEST"))
    args = parser.parse_args()
    if (args.resolve_anchor or args.resolve_anchors) and args.commit:
        parser.error("range resolution and --commit cannot be combined")
    manifest = json.loads(args.manifest.read_text(encoding="utf8"))
    ledger = SourceLedger(args.db)
    try:
        if args.resolve_anchor or args.resolve_anchors:
            revision = (manifest["revisionId"], registered_manifest_digest(ledger.db, manifest))
            if args.resolve_anchors:
                results = resolve_ranges(ledger, args.resolve_anchors, args.source, revision,
                                         origin_revision=args.origin_revision)
                print(json.dumps(results, ensure_ascii=False, indent=2))
                return
            result = resolve_range(ledger, args.resolve_anchor, args.source, revision,
                                   origin_revision=args.origin_revision)
            print(json.dumps(result, ensure_ascii=False))
            return
        model = model_loader.load(args.project, verify=True)
        results = preview(model, ledger, manifest, args.source)
        if args.commit:
            commit(ledger, results, args.source, manifest["source"]["hash"])
        print(json.dumps(dict(committed=args.commit, anchors=results), ensure_ascii=False))
    finally:
        ledger.close()


if __name__ == "__main__":
    main()
