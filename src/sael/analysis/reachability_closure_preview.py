"""Finite-state closure preview for EXT-128. Never authorizes exclusions."""
import time
from hashlib import sha256

from sael.analysis.bounded_solver import _combinations, _from_shown, _show, _size, _truth
from sael.analysis.solver_reachability import normalize_transition_model, run_reachability


def reach_with_closure(task, expressions, models):
    """Run the existing bounded check, then check finite reachable-set closure.

    A closure result applies only to the supplied finite domains and approved
    transition assumptions. The bound limits expansion depth. Outgoing edges
    at the last depth are checked to establish closure, without extending the
    reported witness bound.
    """
    started = time.monotonic()
    result = run_reachability(task, expressions, models)
    result["closureScope"] = "finite_model_only"
    result["closureVersion"] = "finite-closure-1"
    if result.get("inputDigest"):
        result["closureInputDigest"] = sha256(
            (result["closureVersion"] + ":" + result["inputDigest"]).encode()).hexdigest()
    # Only assumptions selected by the transition model participate in the run.
    if isinstance(task, dict) and isinstance(models, dict):
        raw_model = models.get(task.get("transitionModelRef"))
        model, _ = normalize_transition_model(raw_model)
        refs = (model or {}).get("assumptionRefs") or []
        selected = {r for r in refs if isinstance(r, str)} if isinstance(refs, list) else set()
        for item in result.get("assumptions", []):
            item["used"] = item.get("reviewState") == "approved" and item.get("id") in selected
    empty = [d for d in result.get("diagnostics", []) if d.get("code") == "INITIAL_SET_EMPTY"]
    if empty and result["status"] == "unknown":
        reason = "initial_undecided" if empty[0].get("undecided") else "initial_set_empty"
        return dict(result, closureDiagnostic=reason, assumptionStatus="unknown")
    if not isinstance(task, dict) or result["status"] not in ("bounded_no_witness", "unreachable_proven_scoped"):
        return result

    model, errors = normalize_transition_model(models.get(task["transitionModelRef"]))
    if errors or not model:
        return dict(result, status="unknown", closureDiagnostic="model_unresolved")
    states, inputs = model.get("states") or {}, model.get("inputs") or {}
    initial, transition = model.get("initial"), model.get("transition")
    if not states or not initial or not transition:
        return dict(result, status="unknown", closureDiagnostic="model_incomplete")
    if set(states) & set(inputs) or any(str(n).startswith("next_") for n in (*states, *inputs)):
        return dict(result, status="unsupported", closureDiagnostic="ambiguous_variable_names")
    selected = set(model.get("assumptionRefs") or [])
    assumptions = [a["exprRef"] for a in task["assumptions"] if a["id"] in selected]
    rules = list(transition) + [expressions[r] for r in assumptions]
    deadline = started + task["timeoutMs"] / 1000
    limit, examined, diagnostics = task["resourceLimit"], 0, []
    names, input_names = sorted(states), sorted(inputs)
    domains, input_domains = [states[n] for n in names], [inputs[n] for n in input_names]

    def spend():
        nonlocal examined
        examined += 1
        return examined <= limit and time.monotonic() <= deadline

    def finish(status, reason, **extra):
        return dict(result, status=status, closureDiagnostic=reason, closureAssignments=examined,
                    closureDiagnostics=diagnostics, **extra)

    def key(values):
        return tuple(_show(v) for v in values)

    def bind(values):
        return {n: _from_shown(states[n], v) for n, v in zip(names, values)}

    try:
        for domain in domains + input_domains:
            _size(domain)
        visited = set()
        for values in _combinations(domains):
            if not spend():
                return finish("timeout", "closure_budget_exhausted")
            decisions = [_truth(p, dict(zip(names, values)), diagnostics) for p in initial]
            if any(d is None for d in decisions):
                return finish("unknown", "initial_undecided")
            if all(decisions):
                visited.add(key(values))
        if not visited:
            return finish("unknown", "initial_set_empty", assumptionStatus="unknown")
        frontier = set(visited)
        legal_edges = 0
        for depth in range(task["bound"] + 1):
            following = set()
            for current in sorted(frontier, key=repr):
                has_successor = False
                for move in _combinations(input_domains):
                    for successor in _combinations(domains):
                        if not spend():
                            return finish("timeout", "closure_budget_exhausted")
                        env = {**bind(current), **dict(zip(input_names, move)),
                               **{"next_" + n: v for n, v in zip(names, successor)}}
                        decisions = [_truth(p, env, diagnostics) for p in rules]
                        if any(d is None for d in decisions):
                            return finish("unknown", "transition_undecided")
                        if all(decisions):
                            legal_edges += 1
                            has_successor = True
                        if all(decisions) and key(successor) not in visited:
                            if depth == task["bound"]:
                                return finish("bounded_no_witness", "frontier_beyond_bound",
                                              frontierCount=1)
                            following.add(key(successor))
                if not has_successor:
                    diagnostics.append(dict(code="DEAD_END", depth=depth, state=list(current)))
            if not following:
                if selected and not legal_edges:
                    return finish("unknown", "assumptions_allow_no_reachable_transition",
                                  assumptionStatus="unknown")
                return finish("unreachable_proven_scoped", "finite_reachable_set_closed",
                              closureComplete=True, reachableStateCount=len(visited),
                              frontierCount=0, exclusionAllowed=False, independentlyChecked=False)
            visited.update(following)
            frontier = following
    except (ValueError, TypeError, KeyError) as exc:
        return finish("unsupported", "invalid_finite_model: " + str(exc))
    return finish("unknown", "closure_incomplete")
