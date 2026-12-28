"""Verify historical and current DIR-06 batch moves without running test bodies.

Use --record only to explicitly capture unreviewed revisions after a test edit.
"""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import dir06_batch_revisions as revisions
from tools.test_inventory import SKIP_PY


def check(root=ROOT):
    ledger = json.loads((root / revisions.LEDGER).read_text(encoding="utf8"))["entries"]
    recorded = json.loads((root / revisions.REVISIONS).read_text(encoding="utf8"))
    historical = revisions.historical_ledger(root)
    errors = []
    if ledger[:len(historical)] != historical:
        errors.append("Historical ledger changed")
    if (recorded["historical_commit"] != revisions.HISTORICAL
            or recorded["historical_ledger_sha256"] != revisions.HISTORICAL_LEDGER_SHA256
            or recorded["pending_move_baseline"] != revisions.PENDING_BASELINE
            or recorded["pending_entries_sha256"] != revisions.entries_digest(ledger[len(historical):])):
        errors.append("Historical or pending baseline mismatch")
    anchors = recorded["move_anchors"]
    if set(anchors) != {e["old_path"] for e in historical} or any(
            not re.fullmatch(r"[0-9a-f]{40}", sha) for sha in anchors.values()):
        return errors + ["Invalid historical move anchors"]
    errors.extend(revisions.verify_sources(root, ledger, anchors, revisions.PENDING_BASELINE))
    current = {r["new_path"]: r for r in recorded["revisions"]}
    if len(current) != len(recorded["revisions"]) or set(current) - {e["new_path"] for e in ledger}:
        errors.append("Duplicate or unknown revision")
    reused = {r["old_path"]: r for r in recorded["reused_paths"]}
    if len(reused) != len(recorded["reused_paths"]) or set(reused) - {e["old_path"] for e in ledger}:
        errors.append("Duplicate or unknown reused path")
    expressions = {path: revisions.PENDING_BASELINE + ":tests/" + path for path in reused}
    originals = revisions.git_objects(root, list(expressions.values()))
    for entry in ledger:
        old, new = (root / "tests" / entry[key] for key in ("old_path", "new_path"))
        reuse = reused.get(entry["old_path"])
        if reuse:
            original = originals[expressions[entry["old_path"]]]
            if (not old.is_file() or original is None
                    or revisions.digest(old.read_bytes()) != reuse["sha256"]
                    or revisions.digest(original) != reuse["sha256"]
                    or reuse["sha256"] == entry["sha256_before"]):
                errors.append("Reused path changed: " + entry["old_path"])
        elif old.exists():
            errors.append("path: " + entry["old_path"])
        if not new.is_file():
            errors.append("path: " + entry["new_path"])
            continue
        data = new.read_bytes()
        revision = current.get(entry["new_path"])
        if revision:
            if revision["review_state"] != "unreviewed":
                errors.append("Invalid review state: " + entry["new_path"])
            if revision["collection_delta"] != revisions.collection_delta(entry["collection"], revision["collection"]):
                errors.append("Invalid collection delta: " + entry["new_path"])
        expected = revision or {"sha256": entry["sha256_after"],
                                "skip_markers": entry["skip_markers"], "collection": entry["collection"]}
        if revisions.digest(data) != expected["sha256"]:
            errors.append("hash: " + entry["new_path"])
        if len(SKIP_PY.findall(data.decode("utf8"))) != expected["skip_markers"]:
            errors.append("skip markers: " + entry["new_path"])
        try:
            if revisions.collect_scoped(new, entry) != expected["collection"]:
                errors.append("collection: " + entry["new_path"])
        except Exception as exc:
            errors.append("collection error: %s: %s" % (entry["new_path"], exc))
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true", help="capture current revisions as unreviewed")
    args = parser.parse_args()
    if args.record:
        recorded = revisions.record(ROOT)
        (ROOT / revisions.REVISIONS).write_text(
            json.dumps(recorded, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        print(json.dumps({"recordedRevisions": len(recorded["revisions"]), "testMethodsExecuted": False}))
        return 0
    errors = check()
    print(json.dumps({"errors": errors, "testMethodsExecuted": False}, ensure_ascii=False))
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
