"""Combination exploration candidates for the 45 interrupt contract (section 9.3).

Candidates are enumerated only from explicitly declared sources. No priority,
clear-vs-set or mask rule is inferred: an expectation without a source anchor,
or a trigger/mask/clear declaration that is missing, stays "unknown".
"""
from itertools import combinations, product
from hashlib import sha256
import json
import re

FAMILIES = ("event_mask", "event_clear", "unmask_pending", "multi_source", "level_continuation", "reset_event")
MASK_FAMILIES = ("event_mask", "unmask_pending")
SLOTS = ("pending", "irq", "cause", "other_source_pending")
TRIGGERS = ("edge", "level")
MASK_STAGES = ("pending", "notify", "pending_gate", "notify_gate")
REACHABILITY = ("reachable", "unreachable", "unknown")
ID = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")


def _require_id(value, label):
    if not isinstance(value, str) or not ID.match(value):
        raise ValueError("Invalid " + label)
    return value


def _single_applicability(family, source):
    trigger = source.get("triggerKind")
    if family == "level_continuation":
        if trigger == "edge":
            return "not_applicable", "triggerKind=edge"
        if trigger not in TRIGGERS:
            return "unknown", "triggerKind undeclared"
        return "applicable", None
    if trigger not in TRIGGERS:
        return "unknown", "triggerKind undeclared"
    if family in MASK_FAMILIES and source.get("maskStage") not in MASK_STAGES:
        return "unknown", "maskStage undeclared"
    rule = source.get("clearRule")
    if family == "event_clear" and not (isinstance(rule, str) and rule.strip()):
        return "unknown", "clearRule undeclared"
    return "applicable", None


def enumerate_candidates(sources):
    """One candidate per family and source (pairs for multi_source), sorted by id."""
    ids = []
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("Source must be an object")
        ids.append(_require_id(source.get("id"), "source id"))
        for key in ("profileId", "snapshotId"):
            if source.get(key) is not None and not isinstance(source[key], str):
                raise ValueError("Invalid " + key + ": " + source["id"])
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate source id")
    by_id = {source["id"]: source for source in sources}
    result = []
    for source in sorted(sources, key=lambda s: s["id"]):
        for family in FAMILIES:
            if family == "multi_source":
                continue
            applicability, reason = _single_applicability(family, source)
            result.append(dict(id=family + ":" + source["id"], family=family,
                               sourceRefs=[source["id"]], applicability=applicability,
                               reason=reason))
    for left, right in combinations(sorted(ids), 2):
        pair = (by_id[left], by_id[right])
        undeclared = any(s.get("triggerKind") not in TRIGGERS for s in pair)
        result.append(dict(id="multi_source:%s+%s" % (left, right), family="multi_source",
                           sourceRefs=[left, right], applicability="unknown" if undeclared else "applicable",
                           reason="triggerKind undeclared" if undeclared else None))
    return sorted(result, key=lambda c: c["id"])


def event_interaction_vectors(source, *, profile, snapshot):
    """Expand simultaneous event/mask/clear/reset and prior-pending stimuli.

    These are proposed input combinations. No pending, IRQ, cause or retention
    outcome is inferred from the trigger or mask stage.
    """
    if not isinstance(source, dict):
        raise ValueError("Source must be an object")
    sid = _require_id(source.get("id"), "source id")
    _require_id(profile, "profile")
    _require_id(snapshot, "snapshot")
    if source.get("profileId") != profile or source.get("snapshotId") != snapshot:
        raise ValueError("Source profile or snapshot differs from the plan")
    rows = []
    for event, mask_before, masked, clear, reset, pending in product((False, True), repeat=6):
        stimulus = dict(event=event, maskBefore=mask_before, masked=masked, clear=clear, reset=reset,
                        pendingBefore=pending)
        identity = json.dumps([sid, profile, snapshot, stimulus], sort_keys=True, separators=(",", ":"))
        rows.append(dict(id="IRQV-" + sha256(identity.encode()).hexdigest()[:20].upper(),
                         sourceRefs=[sid], profile=profile, snapshot=snapshot, stimulus=stimulus,
                         explorationState="unexplored", reachability="unknown", behaviorVerified=False,
                         expectations={slot: dict(state="unknown", value=None) for slot in SLOTS}))
    return rows


def _evidence_current(proof, profile, snapshot):
    """With no snapshot/profile on the plan, any evidence counts (legacy). Otherwise it must name the same ones."""
    if snapshot is None and profile is None:
        return True
    if not isinstance(proof, dict):
        return False
    return (snapshot is None or proof.get("snapshot") == snapshot) and (profile is None or proof.get("profile") == profile)


def build_plan(sources, expectations=(), explored=(), excluded=None, obligation_map=None,
               known_obligations=(), profile=None, snapshot=None, reachability=None):
    """Return candidates with separate expectation slots, exploration state and obligation links.

    expectations: dicts {candidateId, slot, value, sourceAnchorRefs}.
    explored: candidate ids with executed exploration evidence, or {id: {snapshot, profile}} naming what produced it.
    When the plan names a snapshot/profile, evidence without a matching binding is "stale_evidence", not "explored".
    A source declared under another snapshot/profile is never "unexplored": "unknown", or "stale_evidence" with evidence.
    excluded: {candidateId: {reason, sourceAnchorRefs, approvedBy}} approved out-of-scope decisions.
    obligation_map: {candidateId: obligationId} against known_obligations (docs/09).
    reachability: {candidateId: reachable|unreachable|unknown}, kept apart from applicability and exploration state.
    """
    candidates = {c["id"]: c for c in enumerate_candidates(sources)}
    foreign = {s["id"] for s in sources
               if (profile is not None and s.get("profileId") != profile)
               or (snapshot is not None and s.get("snapshotId") != snapshot)}
    slots = {key: {slot: dict(state="unknown", value=None, reason="no_expectation") for slot in SLOTS}
             for key in candidates}
    for item in expectations:
        key, slot = item["candidateId"], item["slot"]
        if key not in candidates or slot not in SLOTS:
            raise ValueError("Unknown expectation target")
        if slots[key][slot]["reason"] != "no_expectation":
            raise ValueError("Duplicate expectation for " + key + "/" + slot)
        value, refs = item.get("value"), item.get("sourceAnchorRefs", [])
        if any(s in foreign for s in candidates[key]["sourceRefs"]):
            slots[key][slot] = dict(state="unknown", value=None, reason="source_mismatch")
        elif value is None or isinstance(value, str) and not value.strip():
            slots[key][slot] = dict(state="unknown", value=None, reason="missing_value")
        elif not isinstance(refs, (list, tuple)) or not refs or any(not isinstance(r, str) or not ID.fullmatch(r) for r in refs):
            slots[key][slot] = dict(state="unknown", value=None, reason="missing_basis")
        else:
            slots[key][slot] = dict(state="defined", value=value, reason=None, sourceAnchorRefs=list(refs))
    evidence = dict(explored) if isinstance(explored, dict) else {}
    explored, excluded = set(explored), dict(excluded or {})
    if not explored <= set(candidates) or not set(excluded) <= set(candidates):
        raise ValueError("Unknown candidate in exploration state")
    for key, approval in excluded.items():
        if not isinstance(approval, dict) or not isinstance(approval.get("reason"), str) or not approval["reason"].strip():
            raise ValueError("Exclusion needs a reason: " + key)
        refs = approval.get("sourceAnchorRefs")
        if not isinstance(refs, (list, tuple)) or not refs or any(not isinstance(r, str) or not ID.fullmatch(r) for r in refs):
            raise ValueError("Exclusion needs a source anchor: " + key)
        if not isinstance(approval.get("approvedBy"), str) or not approval["approvedBy"].strip():
            raise ValueError("Exclusion needs an approver: " + key)
        for binding in ("snapshot", "profile"):
            if binding in approval and not isinstance(approval[binding], str):
                raise ValueError("Invalid exclusion " + binding + ": " + key)
        if key in explored:
            raise ValueError("Candidate is both explored and excluded: " + key)
    reach = dict(reachability or {})
    if not set(reach) <= set(candidates) or any(state not in REACHABILITY for state in reach.values()):
        raise ValueError("Invalid reachability state")
    obligation_map, known = dict(obligation_map or {}), set(known_obligations)
    if not set(obligation_map) <= set(candidates):
        raise ValueError("Obligation map names an unknown candidate")
    rows = []
    for key, cand in candidates.items():
        bound = "mismatch" if foreign & set(cand["sourceRefs"]) else "matched"
        approval = excluded.get(key)
        stale_exclusion = approval is not None and (
            (snapshot is not None and approval.get("snapshot", snapshot) != snapshot)
            or (profile is not None and approval.get("profile", profile) != profile))
        if key in excluded:
            state = "stale_evidence" if stale_exclusion else "excluded"
        elif cand["applicability"] == "not_applicable":
            state = "not_applicable"
        elif cand["applicability"] == "unknown":
            state = "unknown"
        elif bound == "mismatch":
            state = "stale_evidence" if key in explored else "unknown"
        elif key in explored:
            state = "explored" if _evidence_current(evidence.get(key), profile, snapshot) else "stale_evidence"
        else:
            state = "unexplored"
        obligation = obligation_map.get(key)
        link = "unmapped" if obligation is None else "mapped" if obligation in known else "dangling"
        rows.append(dict(cand, explorationState=state,
                         exclusionReason=approval["reason"] if approval else cand["reason"],
                         exclusionApproval=approval,
                         expectations=slots[key], obligationId=obligation if link == "mapped" else None,
                         obligationLink=link, registry="33-35", profile=profile, snapshot=snapshot,
                         sourceBinding=bound, reachability=reach.get(key, "unknown"), behaviorVerified=False))
    return rows
