"""Review comment thread operations (docs/76 6.2). Pure functions: persistence and the formal schema are undecided.

Every operation returns a new thread; the Review approval records in reviews.py are never touched."""
from copy import deepcopy
from datetime import datetime, timezone

from reviews import Conflict


def _now():
    return datetime.now(timezone.utc).isoformat()


def _text(value, what):
    if not isinstance(value, str) or not value.strip() or len(value) > 20000:
        raise ValueError(f"{what} is required")
    return value


def _check(thread, expected):
    if type(expected) is not int or thread["revision"] != expected:
        raise Conflict("Thread revision changed; reload before posting")


def _next(thread, kind, actor, now, **extra):
    new = deepcopy(thread)
    new["revision"] += 1
    new["historyRefs"].append(dict(event=kind, actorId=actor, at=now, revision=new["revision"],
                                   fromStatus=thread["status"], **extra))
    return new


def create_thread(thread_id, snapshot_id, profile_id, anchor_refs, target_refs, actor, body, *, now=None):
    if not anchor_refs or not all(isinstance(a, str) and a for a in anchor_refs):
        raise ValueError("A thread requires a selected anchor")
    now = now or _now()
    return dict(id=thread_id, revision=1, baseSnapshotId=snapshot_id, profileId=profile_id,
                targetRefs=list(target_refs), anchorRefs=list(anchor_refs), status="open",
                comments=[dict(id=thread_id + "-C1", actorId=actor, createdAt=now, body=_text(body, "Comment body"), revision=1)],
                historyRefs=[dict(event="create", actorId=actor, at=now, revision=1, fromStatus=None)])


def reply(thread, expected_revision, actor, body, *, reply_to=None, now=None):
    _check(thread, expected_revision)
    now = now or _now()
    ids = {c["id"] for c in thread["comments"]}
    if reply_to is not None and reply_to not in ids:
        raise ValueError("Unknown reply target")
    new = _next(thread, "reply", actor, now)
    comment = dict(id=f"{thread['id']}-C{len(ids) + 1}", actorId=actor, createdAt=now,
                   body=_text(body, "Comment body"), revision=1)
    if reply_to:
        comment["replyTo"] = reply_to
    new["comments"].append(comment)
    return new


def resolve(thread, expected_revision, actor, reason, *, now=None):
    _check(thread, expected_revision)
    if thread["status"] not in {"open", "reopened"}:
        raise ValueError("Only an open thread can be resolved")
    new = _next(thread, "resolve", actor, now or _now(), reason=_text(reason, "Resolution reason").strip())
    new["status"] = "resolved"
    return new


def reopen(thread, expected_revision, actor, *, reason=None, now=None):
    _check(thread, expected_revision)
    if thread["status"] != "resolved":
        raise ValueError("Only a resolved thread can be reopened")
    extra = {"reason": reason.strip()} if isinstance(reason, str) and reason.strip() else {}
    new = _next(thread, "reopen", actor, now or _now(), **extra)
    new["status"] = "reopened"
    return new


def edit_comment(thread, expected_revision, actor, comment_id, body, *, now=None):
    _check(thread, expected_revision)
    now = now or _now()
    index = next((i for i, c in enumerate(thread["comments"]) if c["id"] == comment_id), None)
    if index is None:
        raise ValueError("Unknown comment")
    old = thread["comments"][index]
    if old["actorId"] != actor:
        raise PermissionError("Only the author can edit a comment")
    new = _next(thread, "edit", actor, now, commentId=comment_id,
                previousBody=old["body"], previousCommentRevision=old["revision"])
    new["comments"][index].update(body=_text(body, "Comment body"), revision=old["revision"] + 1, editedAt=now)
    return new


def mark_snapshot_change(thread, current_snapshot_id, candidates=None, *, now=None):
    """Flag a thread whose snapshot differs. Anchors stay where they were; candidates are suggestions only.

    candidates: {anchorId: [{"span": ..., "diff": ...}]}; an anchor without candidates is reported unknown."""
    if thread["baseSnapshotId"] == current_snapshot_id:
        return thread, []
    candidates = candidates or {}
    proposals = [dict(anchorId=a, status="candidates" if candidates.get(a) else "unknown",
                      candidates=list(candidates.get(a, []))) for a in thread["anchorRefs"]]
    if thread["status"] == "stale":
        return thread, proposals
    new = _next(thread, "stale", "system", now or _now(), currentSnapshotId=current_snapshot_id)
    new["status"] = "stale"
    return new, proposals


def accept_reanchor(thread, expected_revision, actor, old_anchor, new_anchor, *, now=None):
    """Explicit user confirmation is the only way an anchor moves."""
    _check(thread, expected_revision)
    if old_anchor not in thread["anchorRefs"] or not new_anchor:
        raise ValueError("Unknown anchor or empty replacement")
    new = _next(thread, "reanchor", actor, now or _now(), oldAnchor=old_anchor, newAnchor=new_anchor)
    new["anchorRefs"] = [new_anchor if a == old_anchor else a for a in thread["anchorRefs"]]
    return new
