"""SEC-028 candidate: revision matching, change classification, conservative impact propagation,
evidence inheritance and a re-injection manifest. Pure and deterministic; AI output is never consulted
and nothing here approves or executes verification."""
import hashlib
import json
import re
from collections import deque

CHANGE_KINDS = {f"CHG-{i:03d}" for i in range(1, 25)}
IMPACT_STATES = ("DIRECT_CHANGED", "INDIRECT_IMPACT", "POTENTIAL_IMPACT", "UNCHANGED_PROVEN", "UNRESOLVED")
_KEYWORDS = (
    ("CHG-007", r"禁止|prohibit|must not|illegal"), ("CHG-008", r"例外|特例|exception|except"),
    ("CHG-009", r"優先|priorit"), ("CHG-015", r"reset|リセット"), ("CHG-016", r"clock|クロック"),
    ("CHG-017", r"handshake|valid|ready|interface"), ("CHG-013", r"\bstate\b|fsm|状態"),
    ("CHG-012", r"cycle|サイクル|timeout"), ("CHG-011", r"\bbit\b|width|幅"),
    ("CHG-005", r"\bwhen\b|\bif\b|full|empty|時|条件"), ("CHG-006", r"pointer|update|更新"),
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _norm(text):
    return re.sub(r"\s+", " ", text or "").strip()


def _tokens(text):
    return re.findall(r"[A-Za-z_][A-Za-z_0-9]*|\d+", text or "")


def _operators(text):
    return re.findall(r"===|!==|==|!=|<=|>=|&&|\|\||[<>!≤≥≠]", text or "")


def match_sources(old, new):
    """old/new: {sourceId: {text, parent?, lineage?:[oldIds]}}. Never matches by page or text similarity."""
    result, claimed = {}, {}
    for sid, rec in new.items():
        for origin in rec.get("lineage") or []:
            claimed.setdefault(origin, []).append(sid)
    for sid in sorted(set(old) | set(new)):
        o, n = old.get(sid), new.get(sid)
        if o is not None and n is not None:
            if o.get("text") is None or n.get("text") is None:
                state = "UNRESOLVED"
            elif len(claimed.get(sid, [])) > 1:
                state = "SPLIT"
            elif _norm(o["text"]) == _norm(n["text"]):
                context_keys = ("scope", "footnotes", "assets", "references", "definitions", "conditions", "profile")
                if any(o.get(k) != n.get(k) for k in context_keys):
                    state = "MODIFIED"
                else:
                    state = "UNCHANGED" if o.get("parent") == n.get("parent") else "MOVED"
            else:
                state = "MODIFIED"
            result[sid] = {"state": state, "old": sid, "new": sid}
        elif n is None:
            targets = claimed.get(sid, [])
            state = "SPLIT" if len(targets) > 1 else "MERGED" if len(targets) == 1 else "DELETED"
            result[sid] = {"state": state, "old": sid, "new": targets or None}
        else:
            origins = n.get("lineage") or []
            missing = [x for x in origins if x not in old]
            if not origins:
                state = "ADDED"
            elif missing:
                state = "UNRESOLVED"
            elif len(origins) > 1:
                state = "MERGED"
            elif len(claimed.get(origins[0], [])) > 1:
                state = "SPLIT"
            else:
                state = "AMBIGUOUS" if origins[0] in new else "MODIFIED"
            result[sid] = {"state": state, "old": origins or None, "new": sid}
    return result


def classify(state, old_text, new_text, parent_scope_changed=False):
    """Candidate kinds only; unmatched meaning falls to CHG-024."""
    kinds = set()
    if state == "ADDED":
        kinds.add("CHG-001")
    elif state == "DELETED":
        kinds.add("CHG-002")
    elif state == "MOVED":
        kinds.add("CHG-003")
        if parent_scope_changed:
            kinds.add("CHG-021")
    elif state in ("SPLIT", "MERGED"):
        kinds.add("CHG-023")
    elif state == "MODIFIED":
        # Token equality drops operators and non-ASCII text. It cannot establish
        # even a wording-only candidate when the actual text has changed.
        if _norm(old_text) == _norm(new_text):
            kinds.add("CHG-004")
        else:
            a, b = _tokens(old_text), _tokens(new_text)
            if _operators(old_text) != _operators(new_text):
                kinds.add("CHG-005")
            if [t for t in a if t.isdigit()] != [t for t in b if t.isdigit()]:
                kinds.add("CHG-010")
            changed = " ".join(set(a) ^ set(b))
            for kind, pattern in _KEYWORDS:
                if re.search(pattern, changed, re.I):
                    kinds.add(kind)
    if not kinds:
        kinds.add("CHG-024")
    return sorted(kinds)


def plan(old_rev, new_rev, edges, targets, *, graph_complete=True, max_nodes=10000,
         proven=None, scope_id="SCOPE", policy_revision="POL", change_set_id="CHSET"):
    """old_rev/new_rev: {revision, sources}. edges: [{from: dependent, to: dependency, ...}].
    targets: {id: {kind, terms?, searchScope?: [sourceIds]}} (NEGATIVE kinds use searchScope).
    proven: {targetId: {inputsDigest, dependencyDigest, evaluator, policy}} compatibility evidence."""
    proven = proven or {}
    matched = match_sources(old_rev["sources"], new_rev["sources"])
    changes, seeds = [], {}
    for sid, m in matched.items():
        if m["state"] == "UNCHANGED":
            continue
        o, n = old_rev["sources"].get(sid) or {}, new_rev["sources"].get(sid) or {}
        scope_moved = m["state"] == "MOVED" and (o.get("scope") != n.get("scope") or o.get("footnotes") != n.get("footnotes"))
        kinds = classify(m["state"], o.get("text"), n.get("text"), scope_moved)
        context_kinds = {"scope": "CHG-021", "profile": "CHG-021", "footnotes": "CHG-021",
                         "assets": "CHG-020", "references": "CHG-019", "definitions": "CHG-022",
                         "conditions": "CHG-005"}
        for key, kind in context_kinds.items():
            if o.get(key) != n.get(key):
                kinds.append(kind)
        if o.get("text") == n.get("text") and any(o.get(k) != n.get(k) for k in context_kinds):
            kinds = [k for k in kinds if k != "CHG-004"]
        if len(set(kinds)) > 1 and "CHG-024" in kinds and _norm(o.get("text")) == _norm(n.get("text")):
            kinds = [k for k in kinds if k != "CHG-024"]
        kinds = sorted(set(kinds))
        if m["state"] in ("AMBIGUOUS", "UNRESOLVED"):
            kinds = sorted(set(kinds) | {"CHG-024"})
        changes.append({"sourceId": sid, "matchState": m["state"], "kinds": kinds})
        seeds[sid] = m["state"]

    rev = {}
    for e in edges:
        rev.setdefault(e["to"], []).append(e)
    impacts, frontier, queue, seen = {}, [], deque(), {}
    for sid in sorted(seeds):
        impacts[sid] = {"targetRef": sid, "classification": "DIRECT_CHANGED", "pathRefs": [], "action": "REANALYZE"}
        seen[sid] = []
        queue.append(sid)
    while queue:
        cur = queue.popleft()
        for e in sorted(rev.get(cur, []), key=lambda x: str(x.get("id", x["from"]))):
            dep = e["from"]
            if dep in seen:
                continue
            if len(seen) >= max_nodes:
                frontier.append(dep)
                continue
            seen[dep] = seen[cur] + [e.get("id", f"{dep}->{cur}")]
            impacts.setdefault(dep, {"targetRef": dep, "classification": "INDIRECT_IMPACT",
                                     "pathRefs": seen[dep], "action": "REANALYZE"})
            queue.append(dep)

    added_terms = set()
    for sid, st in seeds.items():
        if st in ("ADDED", "MODIFIED", "MOVED", "SPLIT", "MERGED", "AMBIGUOUS", "UNRESOLVED"):
            added_terms |= {t for t in _tokens((new_rev["sources"].get(sid) or {}).get("text")) if not t.isdigit() and len(t) > 2}
    for tid, t in sorted(targets.items()):
        if tid in impacts:
            continue
        negative_hit = t.get("kind") == "NEGATIVE" and (set(t.get("searchScope") or []) & set(seeds) or
                                                      (added_terms & set(t.get("terms") or [])))
        term_hit = added_terms & set(t.get("terms") or [])
        if negative_hit or term_hit:
            impacts[tid] = {"targetRef": tid, "classification": "POTENTIAL_IMPACT", "pathRefs": [],
                            "action": "STALE_NEGATIVE" if negative_hit else "REANALYZE",
                            "reason": "new_relation_or_negative_dependency"}
    has_edge = {e["from"] for e in edges} | {e["to"] for e in edges}
    for tid in sorted(targets):
        if tid in impacts:
            continue
        ev = proven.get(tid)
        if not graph_complete:
            impacts[tid] = {"targetRef": tid, "classification": "POTENTIAL_IMPACT", "pathRefs": [],
                            "action": "REANALYZE", "reason": "graph_incomplete_fallback"}
        elif (tid in has_edge and ev and all(ev.get(k) for k in
              ("inputDigest", "dependencyDigest", "evaluator", "policy"))
              and ev["policy"] == policy_revision and not frontier):
            impacts[tid] = {"targetRef": tid, "classification": "UNCHANGED_PROVEN", "pathRefs": [],
                            "action": "INHERIT_CANDIDATE", "evidence": ev}
        else:
            impacts[tid] = {"targetRef": tid, "classification": "UNRESOLVED", "pathRefs": [],
                            "action": "HUMAN_OR_REANALYZE"}
    for sid in matched:
        if matched[sid]["state"] == "UNCHANGED" and sid not in impacts:
            impacts[sid] = {"targetRef": sid, "classification": "UNRESOLVED" if (not graph_complete or frontier) else "UNCHANGED_PROVEN",
                            "pathRefs": [], "action": "NONE"}
    state = "PARTIAL" if frontier else "REVIEW_PENDING"
    body = {"changeSetId": change_set_id, "oldRevision": old_rev["revision"], "newRevision": new_rev["revision"],
            "scopeId": scope_id, "changes": sorted(changes, key=lambda c: c["sourceId"]),
            "impacts": [impacts[k] for k in sorted(impacts)], "frontierRefs": sorted(set(frontier)),
            "policyRevision": policy_revision, "graphComplete": bool(graph_complete), "state": state}
    body["snapshotDigest"] = digest({"o": old_rev, "n": new_rev, "e": edges})
    return body


def inherit_evidence(change_plan, evidence, current):
    """evidence: [{id, target, kind: RESULT|AI_EXTRACTION|HUMAN_APPROVAL, dependencyDigest, artifactDigests, evaluator}].
    current: {target: {dependencyDigest, artifactDigests, evaluator}}. Old results are never copied as new results."""
    by_target = {i["targetRef"]: i for i in change_plan["impacts"]}
    out = []
    for ev in evidence:
        imp, cur = by_target.get(ev["target"]), current.get(ev["target"], {})
        proof = (imp or {}).get("evidence") or {}
        required = ("inputDigest", "dependencyDigest", "artifactDigests", "evaluator", "policy")
        if not imp or imp["classification"] != "UNCHANGED_PROVEN" or not proof:
            verdict, why = "STALE", "target not proven unchanged"
        elif (not all(ev.get(k) and cur.get(k) for k in required)
              or ev.get("policy") != change_plan["policyRevision"]
              or any(ev.get(k) != cur.get(k) for k in required)
              or any(proof.get(k) != cur.get(k) for k in ("inputDigest", "dependencyDigest", "evaluator", "policy"))):
            verdict, why = "STALE", "incomplete or incompatible proof"
        elif ev.get("dependencyDigest") != cur.get("dependencyDigest"):
            verdict, why = "STALE", "dependency digest differs"
        elif ev.get("artifactDigests") != cur.get("artifactDigests"):
            verdict, why = "STALE", "RTL/test/checker/config changed"
        elif ev.get("evaluator") != cur.get("evaluator"):
            verdict, why = "STALE", "evaluator incompatible"
        elif ev.get("kind") == "HUMAN_APPROVAL" and not cur.get("approvalPolicyAllows"):
            verdict, why = "STALE", "approval inheritance not allowed by policy"
        else:
            verdict, why = "INHERITED_CANDIDATE", "compatible"
        out.append({"oldEvidenceId": ev["id"], "kind": ev.get("kind"), "target": ev["target"], "verdict": verdict,
                    "reason": why, "newScope": change_plan["scopeId"], "dependencyDigest": cur.get("dependencyDigest"),
                    "policyRevision": change_plan["policyRevision"], "copiedAsNewResult": False})
    return out


def reinjection_manifest(change_plan, old_obligations, new_obligations):
    """Expectation-set diff: ADDED->PENDING, DELETED->SUPERSEDED (history kept), changed/impacted->STALE."""
    impacted = {i["targetRef"]: i["classification"] for i in change_plan["impacts"]
                if i["classification"] != "UNCHANGED_PROVEN"}
    items = []
    for oid in sorted(set(old_obligations) | set(new_obligations)):
        if oid not in new_obligations:
            items.append({"id": oid, "state": "SUPERSEDED", "denominator": False})
        elif oid not in old_obligations:
            items.append({"id": oid, "state": "PENDING", "denominator": True})
        elif oid in impacted:
            items.append({"id": oid, "state": "STALE", "denominator": True, "classification": impacted[oid]})
        else:
            items.append({"id": oid, "state": "INHERIT_CHECK", "denominator": True})
    provisional = bool(change_plan["frontierRefs"]) or change_plan["state"] == "PARTIAL"
    return {"items": items, "denominatorProvisional": provisional,
            "gatesInvalidated": True, "oldRevisionCoverageShown": False}


def apply_plan(change_plan, current_snapshot_digest, current_revision, approved, result_revision=None):
    """Atomic-style guard: refuse stale snapshots, unapproved plans, and late results from an old revision."""
    if result_revision is not None and result_revision != change_plan["newRevision"]:
        return {"applied": False, "reason": "late result from old revision"}
    if current_revision != change_plan["newRevision"] or current_snapshot_digest != change_plan["snapshotDigest"]:
        return {"applied": False, "reason": "snapshot changed concurrently"}
    if not approved:
        return {"applied": False, "reason": "approval required"}
    if change_plan["state"] == "PARTIAL":
        return {"applied": False, "reason": "unexplored frontier remains"}
    return {"applied": True, "reason": "ok"}


def compare_with_oracle(change_plan, oracle_affected):
    """Full-reanalysis oracle: ids whose result really changed. Missed = oracle ids the plan would have kept."""
    kept = {i["targetRef"] for i in change_plan["impacts"] if i["classification"] == "UNCHANGED_PROVEN"}
    reanalyze = {i["targetRef"] for i in change_plan["impacts"]} - kept
    missed = sorted(set(oracle_affected) & kept)
    return {"missed": missed, "reanalyzeCount": len(reanalyze), "ratio": len(reanalyze) / max(1, len(change_plan["impacts"]))}
