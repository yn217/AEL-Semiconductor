"""Local M3 candidate adapter for resolved, versioned solver tasks (docs/91 §8).

Expressions are typed ASTs accepted by formal_solver. No model is inferred
from RTL. Results are solver reports, not independently checked proofs.
"""
from time import monotonic

from . import formal_solver as backend


def _op(name, *args):
    return dict(op=name, args=list(args))


def _and(args):
    return _op("and", *args) if args else dict(op="lit", type={"kind": "bool"}, value=True)


def _query(kind, terms):
    if kind == "satisfiability":
        return terms["condition"]
    if kind == "overlap":
        return _op("and", terms["a"], terms["b"])
    if kind == "gap":
        guards = terms["guards"]
        if not isinstance(guards, list):
            raise ValueError("guards must be a list")
        return _op("not", _op("or", *guards)) if guards else dict(op="lit", type={"kind": "bool"}, value=True)
    if kind == "equivalence":
        return _op("ne", terms["a"], terms["b"])
    if kind == "inclusion":
        return _op("and", terms["a"], _op("not", terms["b"]))
    if kind == 'expectation_conflict':
        a, b = terms['expectations']
        if (not all(k in a and k in b for k in ('observation', 'type', 'time', 'value')) or
                any(a[k] != b[k] for k in ('observation', 'type', 'time'))):
            raise ValueError('expectations must share observation, type and time')
        return _op('and', terms['a'], terms['b'],
                   _op('ne', dict(op='lit', type=a['type'], value=a['value']),
                       dict(op='lit', type=b['type'], value=b['value'])))
    raise ValueError("unsupported condition kind")


def execute(task, solve=backend.solve):
    """Execute one resolved task. Caller supplies explicit domain and approved assumptions."""
    started = monotonic()
    result = dict(taskId=task.get("id"), scope="condition_only", status="unsupported",
                  assumptionStatus="unknown", inputDigest=backend.digest(task),
                  solverVersion=None, diagnostics=[], certificate="not_available",
                  lane="solver", executionEvidence=False)

    def finish(status, **fields):
        result.update(status=status, elapsedMs=round((monotonic()-started)*1000, 3), **fields)
        return result

    try:
        if not all(isinstance(task.get(k), str) and task[k] for k in
                   ("id", "snapshotId", "profileId", "modelDigest", "adapterVersion")):
            raise ValueError("explicit task identity, snapshot, profile, model and adapter version required")
        assumptions = task["assumptions"]
        if not isinstance(assumptions, list) or any(
            not isinstance(a, dict) or a.get("reviewState") != "approved" or
            not a.get("id") or not a.get("origin") or not isinstance(a.get("sourceAnchorRefs"), list)
            or not a["sourceAnchorRefs"]
            or any(not isinstance(ref, str) or not ref.strip() for ref in a["sourceAnchorRefs"])
            or "expression" not in a for a in assumptions
        ):
            raise ValueError("only explicitly approved assumptions with provenance are supported")
        if len({a["id"] for a in assumptions}) != len(assumptions):
            raise ValueError("duplicate assumption ID")
        kind = task["kind"]
        timeout = task['timeoutMs']
        if type(timeout) is not int or not 1 <= timeout <= 30000:
            raise ValueError('timeoutMs must be 1..30000')
        deadline = started + timeout / 1000

        def solve_with_budget(request):
            remaining = int((deadline - monotonic()) * 1000)
            if remaining <= 0:
                return dict(result="TIMEOUT", reason="task deadline")
            return solve(dict(request, timeoutMs=min(timeout, remaining)))

        common = dict(types=task["types"], assumptions=[task["domain"]] + [a["expression"] for a in assumptions],
                      timeoutMs=task["timeoutMs"], resourceLimit=task["resourceLimit"])
        if kind in ("reachability", "invariant_bounded"):
            result["scope"] = "bounded"
            model = task["transitionModel"]
            bound = task["bound"]
            if type(bound) is not int or not 0 <= bound <= 64:
                raise ValueError("bound must be 0..64")
            consistency_query = model["initial"]
            request = dict(common, kind="bmc", state=model["state"], bound=bound,
                           initial=model["initial"], transition=model["transition"], bad=task["target"])
            result["bound"] = bound
        else:
            consistency_query = _and([])
            request = dict(common, kind="static", query=_query(kind, task["terms"]))
        # Empty or inconsistent assumptions must not turn a downstream UNSAT into a proof.
        check = solve_with_budget(dict(common, kind="static", query=consistency_query))
        result["solverVersion"] = check.get("solver")
        if check["result"] != "SAT":
            if check["result"] == "UNSAT" or check.get("assumptionStatus") == "inconsistent":
                result["assumptionStatus"] = "inconsistent"
                result["diagnostics"].append("empty domain, assumptions or initial state")
                return finish("unknown")
            result["diagnostics"].append(check.get("reason", "consistency check did not finish"))
            return finish(_status(check["result"]))
        result["assumptionStatus"] = "consistent"
        raw = solve_with_budget(request)
        result["solverVersion"] = raw.get("solver", result["solverVersion"])
        if raw.get("inputDigest"):
            result["backendInputDigest"] = raw["inputDigest"]
        status = _status(raw["result"])
        if status == "sat":
            frames = raw["witness"] if result["scope"] == "bounded" else [raw["witness"]]
            # A solver model is not an independent proof. Replay scalar values
            # independently when supported, and retain UNKNOWN for other types.
            from sael.verification.formal_obligations import replay, replay_trace
            validation = (replay_trace(request, frames) if result["scope"] == "bounded" else
                          replay(_and(common["assumptions"] + [request["query"]]), task["types"], frames[0]))
            result["witnessReplay"] = validation
            if validation == "MISMATCH":
                result["diagnostics"].append("solver witness failed independent replay")
                return finish("error")
            result["witness"] = [dict(time=i if result["scope"] == "bounded" else None,
                values=[dict(id=n, type=task["types"][n], value=v) for n, v in frame.items()])
                for i, frame in enumerate(frames)]
            if "depth" in raw:
                result["depth"] = raw["depth"]
        elif status != "unsat":
            result["diagnostics"].append(raw.get("reason", raw["result"]))
        if status == "unsat" and result["scope"] == "bounded":
            result["interpretation"] = "bounded_no_witness"
        return finish(status)
    except (KeyError, TypeError, ValueError) as exc:
        result["diagnostics"].append(str(exc))
        return finish("unsupported")


REFERENCE_ARITY = {"satisfiability": 1, "overlap": 2, "equivalence": 2, "inclusion": 2,
                   'expectation_conflict': 2}


def _rejected(task, reason):
    return dict(taskId=task.get("id"), scope="condition_only", status="unsupported",
                assumptionStatus="unknown", inputDigest=backend.digest(task),
                solverVersion=None, diagnostics=[reason], certificate="not_available",
                lane="solver", executionEvidence=False)


def execute_reference(task, exprs, models, solve=backend.solve):
    """Run a docs/91 §8.2 SolverTask whose expressions are referenced by exprRef/queryExprRef.

    models: {modelDigest: dict(snapshotId, profileId, types, domain)}. A model whose snapshot or
    profile differs from the task is rejected, never mixed in."""
    model = models.get(task.get("modelDigest"))
    if not isinstance(model, dict):
        return _rejected(task, "MODEL_UNRESOLVED")
    if model.get("snapshotId") != task.get("snapshotId") or model.get("profileId") != task.get("profileId"):
        return _rejected(task, "MODEL_SCOPE_MISMATCH")
    if "domain" not in model or not isinstance(model.get("types"), dict):
        return _rejected(task, "MODEL_DOMAIN_OR_TYPES_UNDEFINED")
    kind = task.get("kind")
    bounded = kind in ("reachability", "invariant_bounded")
    if kind not in REFERENCE_ARITY and kind != "gap" and not bounded:
        return _rejected(task, "REFERENCE_KIND_UNSUPPORTED")
    refs = task.get("queryExprRef")
    refs = refs if isinstance(refs, list) else [refs]
    if any(r not in exprs for r in refs):
        return _rejected(task, "QUERY_UNRESOLVED")
    queries = [exprs[r] for r in refs]
    transition = None
    if bounded:
        if len(queries) != 1:
            return _rejected(task, "QUERY_ARITY_MISMATCH")
        transitions = model.get("transitionModels")
        transition = transitions.get(task.get("transitionModelRef")) if isinstance(transitions, dict) else None
        if not isinstance(transition, dict):
            return _rejected(task, "TRANSITION_MODEL_UNRESOLVED")
        if transition.get("snapshotId") != task.get("snapshotId") or transition.get("profileId") != task.get("profileId"):
            return _rejected(task, "TRANSITION_SCOPE_MISMATCH")
        state = transition.get("stateRefs")
        if (not isinstance(state, list) or not state or any(not isinstance(n, str) for n in state)
                or len(set(state)) != len(state) or any(n not in model.get("types", {}) for n in state)):
            return _rejected(task, "TRANSITION_STATE_UNDEFINED")
        if transition.get("initialExprRef") not in exprs or transition.get("transitionExprRef") not in exprs:
            return _rejected(task, "TRANSITION_EXPRESSION_UNRESOLVED")
        terms = {}
    elif kind == "gap":
        terms = dict(guards=queries)
    elif len(queries) != REFERENCE_ARITY[kind]:
        return _rejected(task, "QUERY_ARITY_MISMATCH")
    elif kind == "satisfiability":
        terms = dict(condition=queries[0])
    else:
        terms = dict(a=queries[0], b=queries[1])
        if kind == 'expectation_conflict':
            terms['expectations'] = task.get('expectations')
    assumptions = task.get("assumptions")
    if not isinstance(assumptions, list) or any(
            not isinstance(a, dict) or a.get("exprRef") not in exprs for a in assumptions):
        return _rejected(task, "ASSUMPTION_UNRESOLVED")
    inline = dict(task, assumptions=[dict(a, expression=exprs[a["exprRef"]]) for a in assumptions],
                  types=model["types"], domain=model["domain"], terms=terms)
    if bounded:
        inline.update(target=queries[0], transitionModel=dict(state=transition["stateRefs"],
            initial=exprs[transition["initialExprRef"]], transition=exprs[transition["transitionExprRef"]]))
    return execute(inline, solve=solve)


def _status(value):
    return {"SAT": "sat", "UNSAT": "unsat", "UNKNOWN": "unknown", "TIMEOUT": "timeout",
            "BLOCKED": "unsupported", "ERROR": "error", "CANCELED": "canceled"}.get(value, "error")
