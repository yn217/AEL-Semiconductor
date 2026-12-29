"""Unprocessed SourceUnit work queue with a version-bound cursor (EXP-AT-02, EXP-D02, docs/35 sections 7 and 8).

Pure and candidate-only: nothing is written, sent or approved. Queue items are the inventory units that no anchor
fully covers (partial and unprocessed) plus unavailable specification artifacts (blocked). A run handles at most
`budget` items and returns the position it stopped at, so a stop at 50 of 120 leaves 70 queued instead of dropping them.
"""
import hashlib
from itertools import islice

DEFAULT_BUDGET = 50
HANDLED = ("proposed", "needs_review", "blocked", "failed")
EVALUATED = ("proposed", "needs_review")      # blocked and failed never count as evaluated (docs/35)


class StaleCursor(ValueError):
    pass


def _iter_items(rows, unavailable):
    for row in rows:
        if row["disposition"] != "extracted" or row.get("diagnostics"):
            yield dict(id=row["id"], kind="unit", disposition=row["disposition"])
    for artifact in sorted(unavailable):
        yield dict(id=str(artifact), kind="artifact", disposition="unavailable")


def _items(rows, unavailable):
    return list(_iter_items(rows, unavailable))


def queue_digest(inventory_digest, items):
    digest = hashlib.sha256((inventory_digest + "\n").encode("utf-8"))
    separator = b""
    for item in items:
        digest.update(separator)
        digest.update((item["id"] + ":" + item["disposition"]).encode("utf-8"))
        separator = b"\n"
    return digest.hexdigest()


def make_cursor(digest, position):
    return "%d.%s" % (position, digest[:16])


def _position(cursor, digest, total):
    if cursor is None:
        return 0
    head, dot, tail = cursor.partition(".") if isinstance(cursor, str) else ("", "", "")
    if not (dot and head.isascii() and head.isdigit() and len(head) < 10):
        raise ValueError("Malformed cursor")
    if tail != digest[:16]:
        raise StaleCursor("The inventory changed since this cursor was issued")
    position = int(head)
    if position > total:
        raise ValueError("Cursor is beyond the queue")
    return position


def run(inventory, handler, *, cursor=None, budget=DEFAULT_BUDGET, unavailable=()):
    """Handle up to `budget` queued items starting at `cursor`.

    `inventory` is a source_inventory.build() result. `handler(item)` returns one of HANDLED, or a
    (status, reason) pair. Any other value, or an exception, is recorded as failed and the run continues.
    """
    if not isinstance(budget, int) or isinstance(budget, bool) or budget < 1:
        raise ValueError("budget must be a positive integer")
    unavailable = tuple(unavailable)
    total = sum(row["disposition"] != "extracted" or bool(row.get("diagnostics"))
                for row in inventory["units"]) + len(unavailable)
    digest = queue_digest(inventory["inventoryDigest"], _iter_items(inventory["units"], unavailable))
    start = _position(cursor, digest, total)
    results = []
    for item in islice(_iter_items(inventory["units"], unavailable), start, start + budget):
        try:
            outcome = handler(item)
            status, reason = outcome if isinstance(outcome, tuple) else (outcome, None)
            if status not in HANDLED:
                status, reason = "failed", "invalid_handler_result"
        except Exception as error:  # a failing item must not stop independent items
            status, reason = "failed", type(error).__name__
        results.append(dict(id=item["id"], kind=item["kind"], status=status, reason=reason))
    stop = start + len(results)
    return dict(queueDigest=digest, total=total, start=start, results=results, remaining=total - stop,
                nextCursor=make_cursor(digest, stop) if stop < total else None,
                enumerationComplete=stop >= total)


def completion(inventory, results, *, unavailable=()):
    """Three-level completion from the accumulated results of every run on one inventory version."""
    items = _items(inventory["units"], unavailable)
    by_id = {}
    for result in results:
        by_id[result["id"]] = result["status"]       # a later retry replaces the earlier result
    unknown = sorted(set(by_id) - {item["id"] for item in items})
    if unknown:
        raise ValueError("Results for items outside the queue: " + ", ".join(unknown))
    counts = {status: 0 for status in HANDLED}
    for status in by_id.values():
        counts[status] += 1
    unhandled = [item["id"] for item in items if item["id"] not in by_id]
    evaluated = bool(inventory["unitCount"]) and not unhandled and all(by_id[item["id"]] in EVALUATED for item in items)
    return dict(counts=counts, unhandled=unhandled, enumerationComplete=not unhandled,
                evaluationComplete=evaluated and not unavailable,
                blocked=sorted(k for k, v in by_id.items() if v == "blocked"),
                failed=sorted(k for k, v in by_id.items() if v == "failed"))
