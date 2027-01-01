"""Local, unapproved revisions of canonical decision records.

The source record remains immutable. Validation uses the canonical schema and
the same reference checks as project loading.
"""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

import model_loader
from sael.core.decision_drafts import DecisionDraftConflict, _path, _json
from sael.combination.decision_table import DecisionTablePreview


class _References:
    ref = model_loader.Model.ref
    check_decision_table = model_loader.Model.check_decision_table

    def __init__(self, model):
        self.records, self.profiles, self.errors = model.records, model.profiles, []

    def report(self, rule, entity, message, **kwargs):
        self.errors.append((rule, message))


def source(model, table_id):
    from sael.combination.canonical_combination_read import records
    table = records(model, "DecisionTable").get(table_id)
    if table is None:
        raise KeyError(table_id)
    return table, model_loader.digest(table)


def validate(model, table, original):
    if not isinstance(table, dict) or len(_json(table).encode("utf8")) > 1024 * 1024:
        raise ValueError("Invalid or oversized decision record")
    model_loader.validate(table)
    if (table["kind"] != "DecisionTable" or table["id"] != original["id"]
            or table["profileId"] != model.profile or table["baseSnapshotId"] != model.snapshot_id
            or table["lifecycle"] != "draft"):
        raise ValueError("Decision identity, snapshot or lifecycle differs")
    refs = _References(model)
    refs.check_decision_table(table)
    if refs.errors:
        raise ValueError("Invalid decision references: " + "; ".join(msg for _, msg in refs.errors[:8]))
    DecisionTablePreview(table)


def load(model, table_id):
    original, base_digest = source(model, table_id)
    path = _path(model.root)
    row = None
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_record_revision'").fetchone():
                row = db.execute("SELECT payload FROM decision_record_revision WHERE table_id=? AND profile=? "
                                 "ORDER BY revision DESC LIMIT 1", (table_id, model.profile)).fetchone()
    if row:
        payload = json.loads(row[0])
        return dict(payload, stale=payload["baseDigest"] != base_digest or payload["snapshotId"] != model.snapshot_id,
                    currentBaseDigest=base_digest,
                    currentSource=dict(original, lifecycle="draft", baseSnapshotId=model.snapshot_id))
    draft = dict(original, lifecycle="draft", baseSnapshotId=model.snapshot_id)
    return dict(table=draft, revision=0, baseDigest=base_digest, snapshotId=model.snapshot_id, stale=False)


def save(model, table_id, *, snapshot, base_digest, revision, table, reason, rebase=False):
    original, current_digest = source(model, table_id)
    if snapshot != model.snapshot_id or base_digest != current_digest:
        raise DecisionDraftConflict("Source or snapshot changed")
    if (type(revision) is not int or revision < 0 or type(rebase) is not bool
            or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 2000):
        raise ValueError("Invalid revision or reason")
    validate(model, table, original)
    path = _path(model.root)
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS decision_record_revision (table_id TEXT, profile TEXT, "
                   "revision INTEGER, payload TEXT NOT NULL, PRIMARY KEY(table_id,profile,revision))")
        row = db.execute("SELECT revision,payload FROM decision_record_revision WHERE table_id=? AND profile=? "
                         "ORDER BY revision DESC LIMIT 1", (table_id, model.profile)).fetchone()
        current = row[0] if row else 0
        previous = json.loads(row[1]) if row else None
        if current != revision:
            if (current == revision + 1 and previous and previous["snapshotId"] == snapshot
                    and previous["baseDigest"] == base_digest and previous["table"] == table
                    and previous["reason"] == reason.strip() and previous["rebase"] == rebase):
                return previous
            raise DecisionDraftConflict("Draft revision changed")
        changed = bool(previous and (previous["baseDigest"], previous["snapshotId"]) != (base_digest, snapshot))
        if changed != rebase:
            raise DecisionDraftConflict("Explicit rebase required")
        payload = dict(table=table, revision=current + 1, baseDigest=base_digest, snapshotId=snapshot,
                       sourceBase=dict(original, lifecycle="draft", baseSnapshotId=model.snapshot_id),
                       reason=reason.strip(), rebase=rebase, status="draft",
                       createdAt=datetime.now(timezone.utc).isoformat())
        db.execute("INSERT INTO decision_record_revision VALUES (?,?,?,?)",
                   (table_id, model.profile, current + 1, _json(payload)))
        return payload


def preview(model, table_id, revision, start=0, size=20, *, filters=None, gaps=False, search=""):
    draft = load(model, table_id)
    if draft["revision"] != revision or draft["stale"]:
        raise DecisionDraftConflict("Draft revision unavailable")
    table = draft["table"]
    if type(size) is not int or not 1 <= size <= 100 or size * len(table["outputs"]) > 2000:
        raise ValueError("Invalid decision page size")
    from sael.combination.combination_preview import related_links, related_patterns
    preview = DecisionTablePreview(table)
    page = preview.page(start, size, filters, gaps, search)
    digest = model_loader.digest(table)
    review_digest = model_loader.digest([model.snapshot_id, model.profile, digest, revision])
    for row in page["rows"]:
        row["evaluationDigest"] = model_loader.digest([review_digest, row])
    ids = {a for row in page["rows"] for cell in row["cells"]
           for value in cell["expectationCandidates"] for a in value["sourceAnchorRefs"]}
    anchors = {}
    for key in ids:
        record = model.records.get(key)
        if record and record["kind"] == "Anchor" and key in model.resolved:
            anchors[key] = dict(artifact=record["artifact"], span=model.anchor_spans[key],
                                hash=getattr(model.sources.get(record["artifact"]), "hash", None))
    return dict(page, title=table["title"], sourceKind="record-draft", tableId=table_id,
                snapshotId=model.snapshot_id, profileId=model.profile,
                projectId=getattr(model, "config", {}).get("projectId"),
                previewDigest=digest, reviewDigest=review_digest, anchors=anchors,
                relatedLinks=related_links(model, anchors), relatedPatterns=related_patterns(model, anchors),
                axes=[a["id"] for a in table["axes"]], outputs=[o["id"] for o in table["outputs"]],
                partitions={a["id"]: [p["id"] for p in a["partitions"]] for a in table["axes"]})


def diff(model, table_id, revision):
    """Compare a saved record with its source and the immediately preceding draft."""
    from sael.combination.decision_diff import compare
    original, base_digest = source(model, table_id)
    draft = load(model, table_id)
    if type(revision) is not int or revision < 1 or draft["revision"] != revision or draft["stale"]:
        raise DecisionDraftConflict("Draft revision changed")

    def comparison(before, after):
        result = compare(before, after)
        excluded = {"axes", "outputs", "rules", "title"}
        result["recordFields"] = {
            key: dict(before=before.get(key), after=after.get(key))
            for key in sorted(before.keys() | after.keys())
            if key not in excluded and before.get(key) != after.get(key)
        }
        return result

    result = comparison(original, draft["table"])
    review = model.reviews.get(table_id, {})
    approved = original["lifecycle"] == "approved" and review.get("decision") == "approved"
    changed_fields = [field for field, changes in result["changes"].items()
                      if any(changes[state]["count"] for state in ("added", "removed", "changed"))]
    changed_fields.extend(key for key in result["recordFields"]
                          if key not in {"lifecycle", "baseSnapshotId", "revision"})
    if result["titleChange"] is not None:
        changed_fields.append("title")
    result.update(revision=revision, baseDigest=base_digest,
                  baseApprovals=dict(count=int(approved), ids=[table_id] if approved else []),
                  tableApprovalImpact=dict(requiresReview=bool(approved and changed_fields),
                                           changedFields=sorted(set(changed_fields))),
                  approvalNote="正規レコード全体の承認は候補に継承されません。候補版の再レビューが必要です。")
    if revision > 1:
        path = _path(model.root)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT payload FROM decision_record_revision WHERE table_id=? AND profile=? AND revision=?",
                             (table_id, model.profile, revision - 1)).fetchone()
        if not row:
            raise DecisionDraftConflict("Previous draft unavailable")
        previous = json.loads(row[0])
        result["previousVersion"] = dict(comparison(previous["table"], draft["table"]),
                                         fromRevision=revision - 1, toRevision=revision)
    return result
