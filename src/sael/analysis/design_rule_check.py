"""Design-rule checks (docs/design-intent-rule-contract.md v0.42, EXT-102). CANDIDATE contract: unadopted, no schema/OpenAPI.

Library only: it never creates PASS/FAIL from candidates, never approves, never fills in a designer's rationale.
Statuses: pass / fail / not_applicable / unknown / not_run / stale. Prohibitions (forbid_*) and invariants are
reported under different diagnostic categories. A finite-trace pass is never a proof over all reachable states.
"""
import hashlib
import json

import expr_eval

PROHIBITIONS = ("forbid_event", "forbid_dependency")
KINDS = ("invariant", "hold", "transition") + PROHIBITIONS
PHASES = ("pre_sample", "sampled", "post_update")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def category(rule):
    return "prohibition_violation" if rule.get("kind") in PROHIBITIONS else "invariant_violation"


def validate_decision(decision):
    """Structural errors only; returns a list of codes (empty = well formed)."""
    errors, alts = [], decision.get("alternatives") or []
    selected = [a for a in alts if a.get("disposition") == "selected"]
    if len(selected) > 1:
        errors.append("MULTIPLE_SELECTED")
    chosen = decision.get("selectedAlternativeId")
    if chosen is None and selected:
        errors.append("SELECTED_WITHOUT_ID")
    if chosen is not None and [a.get("id") for a in selected] != [chosen]:
        errors.append("SELECTED_ID_MISMATCH")
    for alt in alts:
        if alt.get("disposition") not in ("selected", "rejected", "deferred"):
            errors.append("BAD_DISPOSITION")
        if alt.get("disposition") == "rejected" and not str(alt.get("tradeoffs") or "").strip():
            errors.append("REJECTED_WITHOUT_REASON")
    return errors


def _observation_fields_ok(obs):
    offset = obs.get("cycleOffset")
    return (isinstance(obs.get("domainRef"), str) and bool(obs["domainRef"])
            and isinstance(obs.get("event"), str) and bool(obs["event"])
            and isinstance(offset, int) and not isinstance(offset, bool))


def validate_rule(rule, decision):
    errors = []
    if rule.get("kind") not in KINDS:
        errors.append("BAD_KIND")
    if rule.get("severity") not in ("error", "warning"):
        errors.append("BAD_SEVERITY")
    if any(rule.get(key) != decision.get(key) for key in ("profileId", "componentRef", "instancePath")):
        errors.append("SCOPE_MISMATCH")
    if rule.get("decisionRef") != decision.get("id"):
        errors.append("DECISION_REF_MISMATCH")
    obs = rule.get("observation")
    if rule.get("kind") == "forbid_dependency":
        if obs is not None:
            errors.append("STRUCTURAL_RULE_HAS_OBSERVATION")
    elif not obs or obs.get("phase") not in PHASES or not _observation_fields_ok(obs):
        errors.append("BAD_OBSERVATION")
    return errors


def supersedes_cycle(decisions):
    """True when the supersedesRef chain among `decisions` (list of dicts) loops."""
    link = {d["id"]: d.get("supersedesRef") for d in decisions}
    for start in link:
        seen, node = set(), start
        while node is not None and node in link:
            if node in seen:
                return True
            seen.add(node)
            node = link[node]
    return False


def approval_valid(rule, decision, review):
    """Approval is valid only for a human review that matches the current semantic digests (no self-approval)."""
    if not review or review.get("state") != "approved" or review.get("reviewerType") != "human":
        return False
    return review.get("ruleDigest") == digest(rule) and review.get("decisionDigest") == digest(decision)


def _result(rule, status, code=None, message=None, **extra):
    out = dict(ruleId=rule.get("id"), kind=rule.get("kind"), status=status, ruleDigest=digest(rule),
               provenAllStates=False, diagnostics=[])
    if code:
        out["diagnostics"].append(dict(code=code, message=message))
    out.update(extra)
    return out


def _path(edges, source, target):
    graph, stack, seen = {}, [source], set()
    for a, b in edges:
        graph.setdefault(a, []).append(b)
    stack = list(graph.get(source, ()))
    while stack:
        node = stack.pop()
        if node == target:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(graph.get(node, []))
    return False


def _scoped_dependency(scope, graph):
    """Evaluate typed dependency edges without crossing an excluded FF boundary."""
    kind, traversal, cross = (scope.get(k) for k in ("dependencyKind", "traversal", "crossRegister"))
    if (not isinstance(kind, str) or not kind or traversal not in ("direct", "transitive")
            or type(cross) is not bool):
        return "unknown", "DEPENDENCY_SCOPE_UNKNOWN", None
    if graph.get("sliceRef") != scope.get("sliceRef") or not scope.get("sliceRef"):
        return "unknown", "GRAPH_SCOPE_MISMATCH", None
    edges = graph.get("edges")
    if not isinstance(edges, (list, tuple)) or any(
            not isinstance(e, dict) or not all(isinstance(e.get(k), str) and e[k]
                                              for k in ("from", "to", "kind"))
            or type(e.get("registerBoundary")) is not bool for e in edges):
        return "unknown", "GRAPH_INVALID", None
    adjacency = {}
    for e in edges:
        if e["kind"] == kind and (cross or not e["registerBoundary"]):
            adjacency.setdefault(e["from"], []).append(e["to"])
    start, target = scope["from"], scope["to"]
    stack, parents = [start], {start: None}
    while stack:
        node = stack.pop()
        for neighbor in adjacency.get(node, ()):
            if neighbor == target:
                path, cursor = [neighbor], node
                while cursor is not None:
                    path.append(cursor)
                    cursor = parents[cursor]
                return "fail", "prohibition_violation", list(reversed(path))
            if traversal == "transitive" and neighbor not in parents:
                parents[neighbor] = node
                stack.append(neighbor)
    if graph.get("complete") is True:
        return "pass", None, None
    return "unknown", "GRAPH_INCOMPLETE", None


def evaluate_rule(rule, observations=None, graph=None, environment_ok=True, scope_bindings=None):
    """observations: {(domainRef, cycleOffset, phase): bindings}; graph: {complete: bool, edges: [(src, dst)]}."""
    kind = rule.get("kind")
    if kind not in KINDS:
        return _result(rule, "unknown", "BAD_KIND", f"unsupported kind {kind!r}")
    if environment_ok is not True:
        return _result(rule, "unknown", "ENVIRONMENT_ASSUMPTION_VIOLATED",
                       "environment assumption violated; reported separately from rule failure")
    if kind == "forbid_dependency":
        scope = rule.get("scope") or {}
        if not all(isinstance(scope.get(key), str) and scope[key] for key in ("from", "to")):
            return _result(rule, "unknown", "SCOPE_UNKNOWN", "dependency endpoints are required")
        condition = (rule.get("condition") or "").strip()
        if condition:
            if scope_bindings is None:
                return _result(rule, "unknown", "CONDITION_UNKNOWN", "scope condition bindings are missing")
            cond = expr_eval.evaluate_condition(condition, scope_bindings)
            if cond["status"] != "value":
                return _result(rule, "unknown", "CONDITION_UNKNOWN", str(cond["diagnostics"]))
            if cond["value"]["value"] is False:
                return _result(rule, "not_applicable")
        if graph is None:
            return _result(rule, "not_run", "NO_GRAPH", "no dependency graph supplied")
        if any(k in scope for k in ("dependencyKind", "traversal", "crossRegister", "sliceRef")):
            status, code, path = _scoped_dependency(scope, graph)
            return _result(rule, status, code, "scoped dependency check" if code else None,
                           scope="typed_graph", witnessPath=path)
        edges = graph.get("edges")
        if not isinstance(edges, (list, tuple)) or any(
                not isinstance(edge, (list, tuple)) or len(edge) != 2
                or not all(isinstance(node, str) and node for node in edge) for edge in edges):
            return _result(rule, "unknown", "GRAPH_INVALID", "dependency edges are invalid")
        if _path(edges, scope.get("from"), scope.get("to")):
            return _result(rule, "fail", category(rule), "forbidden dependency path exists")
        if graph.get("complete") is True:
            return _result(rule, "pass", scope="complete_graph")
        return _result(rule, "unknown", "GRAPH_INCOMPLETE", "no path found but the graph is incomplete")
    if observations is None:
        return _result(rule, "not_run", "NO_OBSERVATION", "rule was not run")
    obs = rule.get("observation") or {}
    key = (obs.get("domainRef"), obs.get("cycleOffset"), obs.get("phase"))
    if key not in observations:
        if observations and not any(k[0] == key[0] for k in observations):
            return _result(rule, "unknown", "DOMAIN_MISMATCH", "observation is in a different clock/reset domain")
        return _result(rule, "unknown", "UNOBSERVED", "required observation is missing")
    bindings = observations[key]
    condition = (rule.get("condition") or "").strip()
    if condition:
        cond = expr_eval.evaluate_condition(condition, bindings)
        if cond["status"] == "value" and cond["value"]["value"] is False:
            return _result(rule, "not_applicable")
        if cond["status"] != "value":
            return _result(rule, "unknown", "CONDITION_UNKNOWN", str(cond["diagnostics"]))
    pred = expr_eval.evaluate_condition(rule.get("predicate") or "", bindings)
    if pred["status"] != "value":
        if pred["status"] == "unknown":
            return _result(rule, "unknown", "PREDICATE_UNKNOWN", str(pred["diagnostics"]))
        return _result(rule, "unknown", "NOT_EVALUABLE", "predicate is not in the permitted expression syntax")
    truth = pred["value"]["value"]
    violated = truth if kind == "forbid_event" else not truth
    if violated:
        return _result(rule, "fail", category(rule), "rule violated",
                       counterexample=dict(zip(("domainRef", "cycleOffset", "phase"), key)))
    return _result(rule, "pass", scope="observed_only")


def current_status(result, rule):
    """A stored result is stale once the rule's semantic digest changed."""
    return "stale" if result.get("ruleDigest") != digest(rule) else result["status"]


def rule_conflicts(rules):
    """Candidates only: a forbid_event and an invariant sharing a predicate text. No priority is decided."""
    return [dict(rules=[a["id"], b["id"]], status="candidate") for a in rules for b in rules
            if a["id"] < b["id"] and a.get("predicate") == b.get("predicate")
            and {a["kind"], b["kind"]} == {"forbid_event", "invariant"}]
