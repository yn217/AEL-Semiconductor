"""Decision model for the spec review GUI (issue #650 GUI-008): obligations, decisions, aggregation.

Pure logic only. UI, persistence and eye-tracking evaluation are out of scope here.
"""
import hashlib
import json

REVIEW_KINDS = ("source_quality", "extraction_fidelity", "condition", "effect", "exception", "priority",
                "time", "numeric", "term", "reference", "table_figure", "cross_chapter", "change",
                "negative_determination", "ai_difference")
ENTRY_POINTS = ("chapter", "requirement", "source_element", "ai_finding", "change_diff", "open_item",
                "cross_chapter_conflict", "re_review")
STATES = ("pending", "approved", "rejected", "on_hold", "revision_requested", "expired")
# Operation candidates. The existing review enum mapping is not stated in the issue: "unknown" is kept explicit.
ACTIONS = {
    "approve": {"state": "approved", "reason": False},
    "reject": {"state": "rejected", "reason": True},
    "request_revision": {"state": "revision_requested", "reason": False},
    "hold": {"state": "on_hold", "reason": True},
    "request_evidence": {"state": "on_hold", "reason": True},
    "out_of_scope_candidate": {"state": "on_hold", "reason": True},
    "conflict_candidate": {"state": "on_hold", "reason": False},
    "request_re_review": {"state": "pending", "reason": False},
}
EXISTING_ENUM = "unknown"
PRIORITIES = ("P0", "P1", "P2", "P3")
NON_GROUPABLE = ("critical", "ambiguous", "conflict", "insufficient_evidence")
EQUIVALENCE_KEYS = ("meaning", "scope", "instance", "parameter", "clockReset", "exception", "priority", "evidence")


class DecisionError(ValueError):
    def __init__(self, code, message=""):
        super().__init__(code + (": " + message if message else ""))
        self.code = code


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf8")).hexdigest()


def make_obligation(target_id, target_digest, snapshot, profile, scope, kind, basis, assignee=None, priority="P2"):
    if kind not in REVIEW_KINDS:
        raise DecisionError("unknown_review_kind", kind)
    if priority not in PRIORITIES:
        raise DecisionError("unknown_priority", priority)
    if not basis:
        raise DecisionError("basis_required", "expected basis is required")
    ob = {"targetId": target_id, "targetDigest": target_digest, "snapshotId": snapshot, "profileId": profile,
          "scope": scope, "reviewKind": kind, "expectedBasis": basis, "assignee": assignee,
          "priority": priority, "state": "pending", "version": 0}
    ob["id"] = "RO-" + digest([target_id, target_digest, snapshot, profile, scope, kind])[:16]
    return ob


def decide(ob, action, *, expected_version, current_digest, approved_scope=None, reason="",
           idempotency_key=None, applied=None, ai_default=False):
    """Return the updated obligation. Raises DecisionError; the caller keeps its draft on failure."""
    if ai_default:
        raise DecisionError("ai_initial_approval", "AI conclusion cannot be the initial approval value")
    if action not in ACTIONS:
        raise DecisionError("unknown_action", action)
    if applied is not None and idempotency_key in applied:
        return applied[idempotency_key]
    if ob["version"] != expected_version:
        raise DecisionError("version_conflict", "expected %s, found %s" % (expected_version, ob["version"]))
    if current_digest != ob["targetDigest"]:
        raise DecisionError("stale_target", "target changed since it was shown; no automatic carry-over")
    if ACTIONS[action]["reason"] and not reason.strip():
        raise DecisionError("reason_required", action)
    if action == "approve":
        if not approved_scope:
            raise DecisionError("approved_scope_required", "state what is approved")
        if (not isinstance(approved_scope, (list, tuple)) or
                any(not isinstance(s, str) or s not in (*REVIEW_KINDS, "all") for s in approved_scope) or
                len(set(approved_scope)) != len(approved_scope) or
                ("all" in approved_scope and len(approved_scope) != 1)):
            raise DecisionError("invalid_approved_scope")
        # Each obligation represents one review kind. A broader scope must be
        # reviewed separately, even when the target ID is the same.
        if list(approved_scope) != [ob["reviewKind"]]:
            raise DecisionError("partial_not_whole", "approval must match the obligation's review kind")
    new = dict(ob, state=ACTIONS[action]["state"], version=ob["version"] + 1, reason=reason,
               approvedScope=list(approved_scope) if action == "approve" else None,
               approvedDigest=current_digest if action == "approve" else None)
    if applied is not None and idempotency_key:
        applied[idempotency_key] = new
    return new


def invalidate_on_change(obligations, changed_digests):
    """Old approvals are never inherited: an approval whose digest changed expires."""
    out = []
    for ob in obligations:
        if ob["state"] == "approved" and ob["approvedDigest"] in changed_digests:
            ob = dict(ob, state="expired", version=ob["version"] + 1)
        out.append(ob)
    return out


def aggregate(expected_ids, obligations, *, source_fully_analyzed=True, ai_finding_count=0):
    """Counts come from the expected set, never from AI finding counts; unprocessed targets stay visible."""
    expected_ids = set(expected_ids)
    by_id = {}
    for o in obligations:
        if o["id"] in by_id:
            raise DecisionError("duplicate_obligation", o["id"])
        by_id[o["id"]] = o
    counts = {s: 0 for s in STATES}
    counts["unprocessed"] = 0
    for i in expected_ids:
        o = by_id.get(i)
        if o is None:
            counts["unprocessed"] += 1
        else:
            counts[o["state"]] += 1
    return {"denominator": len(expected_ids), "provisionalDenominator": not source_fully_analyzed,
            "counts": counts, "aiFindingCount": ai_finding_count,
            "complete": bool(expected_ids) and source_fully_analyzed and counts["approved"] == len(expected_ids)}


def queue_order(obligations, mode="source"):
    """mode 'priority' sorts P0..P3 (stable, source order kept); 'source' keeps source order. Nothing is dropped."""
    if mode == "priority":
        return sorted(obligations, key=lambda o: PRIORITIES.index(o["priority"]))
    return list(obligations)


def next_target(queue, current_id, *, only_unprocessed=True):
    ids = [o["id"] for o in queue]
    start = ids.index(current_id) + 1 if current_id in ids else 0
    for o in queue[start:]:
        if not only_unprocessed or o["state"] in ("pending", "on_hold"):
            return o["id"]
    return None


def group_approval_preview(items, equivalence):
    """items: [{id, flags:[...]}]; equivalence: {key: bool}. Returns approvable ids and refusals."""
    missing = [k for k in EQUIVALENCE_KEYS if not equivalence.get(k)]
    if missing:
        return {"allowed": False, "reason": "equivalence_unconfirmed", "missing": missing, "approvable": [],
                "excluded": [i["id"] for i in items]}
    excluded = [i["id"] for i in items if set(i.get("flags", ())) & set(NON_GROUPABLE)]
    return {"allowed": True, "approvable": [i["id"] for i in items if i["id"] not in excluded],
            "excluded": excluded, "missing": []}


def sampling_result(sample_ids, outcomes):
    """Sampling is a result about the sample only and never approves the whole population."""
    return {"sampled": len(sample_ids), "outcomes": dict(outcomes), "populationApproved": False}


def ai_comparison(results, *, independence_known):
    """Agreement of AI results never becomes approval; unknown independence is stated."""
    verdicts = {r["verdict"] for r in results}
    return {"agree": len(verdicts) == 1, "independence": "known" if independence_known else "unknown",
            "approval": "pending_human", "initialApprovalValue": None}


def ai_results_for(results, snapshot_id, target_digest):
    cur = [r for r in results if r["snapshotId"] == snapshot_id and r["targetDigest"] == target_digest]
    old = [r for r in results if r not in cur]
    return {"current": cur, "isolated": old}


def view_for_source_first(ai_conclusion, source_first):
    return {"aiConclusion": None if source_first else ai_conclusion, "aiConclusionHidden": source_first}


def negative_determination(search_manifest):
    """"No requirement" candidates cannot be finalised unless the whole search range was explored."""
    if not search_manifest or search_manifest.get("unsearched"):
        return {"finalizable": False, "reason": "unsearched_range"}
    return {"finalizable": True, "reason": None}


def reference_chain(refs, start):
    """Follow references; report unresolved/cyclic/expired instead of looping."""
    seen, cur = [], start
    while True:
        if cur in seen:
            return {"status": "cyclic", "path": seen + [cur]}
        seen.append(cur)
        r = refs.get(cur)
        if r is None:
            return {"status": "unresolved", "path": seen}
        if r.get("expired"):
            return {"status": "expired", "path": seen}
        if r.get("to") is None:
            return {"status": "resolved", "path": seen}
        cur = r["to"]


def table_cell_kind(cell):
    """Distinguish blank, zero and don't-care."""
    if cell is None or str(cell).strip() == "":
        return "blank"
    if str(cell).strip() in ("x", "X", "-", "don't care", "dc"):
        return "dont_care"
    if str(cell).strip() in ("0", "0b0"):
        return "zero"
    return "value"


def shortcut_enabled(*, composing, command, existing_commands):
    """Shortcuts are off while an IME is composing and must not collide with existing commands."""
    if composing:
        return False
    return command not in existing_commands


def filter_removal_notice(ob, filter_state):
    """After a decision removes the target from the active filter, report it and offer return."""
    if ob["state"] not in filter_state.get("states", STATES):
        return {"removedFromFilter": True, "result": ob["state"], "returnTo": ob["id"]}
    return {"removedFromFilter": False, "result": ob["state"], "returnTo": ob["id"]}


def resume_state(queue, last_id):
    held = [o["id"] for o in queue if o["state"] == "on_hold"]
    return {"resumeAt": next_target(queue, last_id), "heldQueue": held}
