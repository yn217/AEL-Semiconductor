"""Local, versioned applicability assessments. Never edits canonical obligations."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

from model_loader import safe_path
from verification_plan import VIEWPOINT_ORDER


class Conflict(ValueError):
    pass


def viewpoint_gate(counts, denominator):
    """Readiness of the viewpoint axis only; other discovery axes remain separate."""
    if type(denominator) is not int or denominator <= 0:
        return dict(ready=False, status='unknown', remaining=None)
    assessed = counts.get('applicable', 0) + counts.get('NA', 0)
    if assessed < 0 or assessed > denominator:
        return dict(ready=False, status='invalid', remaining=None)
    remaining = denominator - assessed
    return dict(ready=remaining == 0, status='complete' if remaining == 0 else 'incomplete',
                remaining=remaining)


def _path(root):
    for suffix in ("", "-journal", "-wal", "-shm"):
        safe_path(root, ".sael-workbench/plan-assessments.sqlite" + suffix)
    return safe_path(root, ".sael-workbench/plan-assessments.sqlite")


def _key(model, requirement, acceptance, viewpoint):
    if not all(isinstance(v, str) for v in (requirement, acceptance, viewpoint)):
        raise ValueError("Invalid assessment target")
    req = model.records.get(requirement, {})
    if (req.get("kind") != "Requirement" or req.get("verificationScope") != "leaf"
            or req.get("lifecycle") == "deprecated" or model.profile not in req["applicability"]["profiles"]
            or acceptance not in {a["id"] for a in req["acceptance"]} or viewpoint not in VIEWPOINT_ORDER):
        raise ValueError("Invalid assessment target")
    return (model.profile, model.snapshot_id, requirement, acceptance, viewpoint)


def _latest(db, key):
    return db.execute("SELECT revision,payload FROM assessment WHERE profile=? AND snapshot=? "
        "AND requirement=? AND acceptance=? AND viewpoint=? ORDER BY revision DESC LIMIT 1", key).fetchone()


def load(model, requirement, acceptance, viewpoint):
    key = _key(model, requirement, acceptance, viewpoint)
    path = _path(model.root)
    row = None
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assessment'").fetchone():
                row = _latest(db, key)
    req = model.records[requirement]
    anchors = [a for a in req["sourceAnchors"] if a in model.resolved]
    return dict(revision=row[0] if row else 0, assessment=json.loads(row[1]) if row else None,
                sourceAnchorRefs=anchors, snapshotId=model.snapshot_id)


def iter_current(model, pairs=None):
    """Stream latest local entries for this snapshot from one read transaction."""
    path = _path(model.root)
    if not path.exists():
        return
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assessment'").fetchone():
            return
        query = """
            SELECT requirement,acceptance,viewpoint,payload FROM (
              SELECT requirement,acceptance,viewpoint,payload,
                ROW_NUMBER() OVER (PARTITION BY requirement,acceptance,viewpoint ORDER BY revision DESC) AS n
              FROM assessment WHERE profile=? AND snapshot=? {filter}
            ) WHERE n=1
        """
        filters = [(None, None)] if pairs is None else sorted(pairs)
        for pair in filters:
            clause = "" if pairs is None else "AND requirement=? AND acceptance=?"
            args = (model.profile, model.snapshot_id) + (() if pairs is None else tuple(pair))
            for r, a, v, payload in db.execute(query.format(filter=clause), args):
                yield (r, a, v), json.loads(payload)


def current(model):
    """Materialized form for callers that need the complete assessment map."""
    return dict(iter_current(model))


def projection(model, keys, visible_pairs):
    """Count all applicable entries while retaining only the requested page."""
    counts = dict(not_assessed=len(keys) * len(VIEWPOINT_ORDER), candidate=0, applicable=0, NA=0)
    visible = {}
    for key, value in iter_current(model):
        if key[:2] not in keys or key[2] not in VIEWPOINT_ORDER:
            continue
        status = state(value)
        if status != "not_assessed":
            counts["not_assessed"] -= 1
            counts[status] += 1
        if key[:2] in visible_pairs:
            visible[key] = status
    return counts, visible


def _stamp(model):
    path = _path(model.root)
    stamps = []
    for suffix in ("", "-wal"):
        try:
            stat = path.with_name(path.name + suffix).stat()
            stamps.append((stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
        except FileNotFoundError:
            stamps.append(None)
    return tuple(stamps)


class ProjectionCache:
    """Cache counts for one immutable model; page values remain database reads."""
    def __init__(self, model, keys):
        from threading import Lock
        self.model, self.keys = model, keys
        self.lock = Lock()
        self.stamp = self.counts = None

    def page(self, visible_pairs):
        with self.lock:
            before = _stamp(self.model)
            if self.counts is not None and before == self.stamp:
                counts = dict(self.counts)
                visible = {key: state(value) for key, value in iter_current(self.model, visible_pairs)
                           if key[:2] in self.keys and key[2] in VIEWPOINT_ORDER}
            else:
                counts, visible = projection(self.model, self.keys, visible_pairs)
            after = _stamp(self.model)
            if before == after:
                self.stamp, self.counts = after, dict(counts)
                return counts, visible
            # A concurrent commit crossed the read. Retry without cached counts.
            self.counts = None
            counts, visible = projection(self.model, self.keys, visible_pairs)
            return counts, visible


def state(assessment):
    if not assessment or assessment["status"] == "rejected":
        return "not_assessed"
    if assessment["status"] == "approved" and assessment["decision"] in ("applicable", "NA"):
        return assessment["decision"]
    return "candidate"


def submit(model, body):
    common = {"snapshotId", "requirementId", "acceptanceId", "viewpoint", "revision", "action"}
    action = body.get("action")
    fields = {"decision", "reason", "actor", "sourceAnchorRefs"} if action == "draft" else {"decision", "reason", "actor"}
    if action not in ("draft", "review") or set(body) != common | fields:
        raise ValueError("Invalid assessment request")
    if body["snapshotId"] != model.snapshot_id:
        raise Conflict("Snapshot changed")
    if (type(body["revision"]) is not int or body["revision"] < 0
            or any(not isinstance(body[k], str) or not 1 <= len(body[k].strip()) <= limit
                   for k, limit in (("reason", 2000), ("actor", 100)))):
        raise ValueError("Invalid revision, actor or reason")
    key = _key(model, body["requirementId"], body["acceptanceId"], body["viewpoint"])
    if action == "draft":
        refs = body["sourceAnchorRefs"]
        allowed = {anchor for anchor in model.records[body["requirementId"]]["sourceAnchors"] if anchor in model.resolved}
        if (body["decision"] not in ("applicable", "NA", "undecided") or not isinstance(refs, list)
                or not refs or any(not isinstance(r, str) or r not in allowed for r in refs)
                or len(set(refs)) != len(refs)):
            raise ValueError("Resolved requirement anchors and a valid decision are required")
    elif body["decision"] not in ("approved", "rejected"):
        raise ValueError("Invalid review decision")
    path = _path(model.root)
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS assessment (profile TEXT, snapshot TEXT, requirement TEXT, "
                   "acceptance TEXT, viewpoint TEXT, revision INTEGER, payload TEXT NOT NULL, "
                   "PRIMARY KEY(profile,snapshot,requirement,acceptance,viewpoint,revision))")
        row = _latest(db, key)
        revision = row[0] if row else 0
        if revision != body["revision"]:
            raise Conflict("Assessment revision changed")
        previous = json.loads(row[1]) if row else None
        if action == "review":
            if not previous or previous["status"] != "draft":
                raise Conflict("A current draft is required")
            if previous["actor"].casefold() == body["actor"].strip().casefold():
                raise ValueError("A different reviewer is required")
            result = dict(previous, status=body["decision"], reviewer=body["actor"].strip(),
                          reviewReason=body["reason"].strip())
        else:
            result = dict(status="draft", decision=body["decision"], actor=body["actor"].strip(),
                          reason=body["reason"].strip(), sourceAnchorRefs=refs)
        result.update(revision=revision+1, createdAt=datetime.now(timezone.utc).isoformat())
        db.execute("INSERT INTO assessment VALUES (?,?,?,?,?,?,?)", (*key, revision+1,
                   json.dumps(result, ensure_ascii=False, sort_keys=True)))
    return result
