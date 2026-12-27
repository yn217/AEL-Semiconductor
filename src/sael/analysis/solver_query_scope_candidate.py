"""91 §8.3 reference-query adapter for the existing solver task adapter."""
from itertools import combinations

from . import formal_solver, solver_task_adapter


def _op(name, *args):
    return {"op": name, "args": list(args)}


def _unknown(reason, **extra):
    return dict(status="unknown", assumptionStatus="unknown", scope="condition_only",
                diagnostics=[reason], lane="solver", executionEvidence=False, **extra)


def execute_query(task, expressions, models):
    """Resolve a static query. Expectation values are typed expression references.

    expectations maps each condition ref to observation, typeRef, time and
    valueRef. Only equal observation/type/time triples can conflict.
    """
    if task.get("kind") != "expectation_conflict":
        return solver_task_adapter.execute_reference(task, expressions, models)
    refs = task.get("queryExprRef")
    metadata = task.get("expectations")
    if (not isinstance(refs, list) or not 2 <= len(refs) <= 64 or
            not all(isinstance(ref, str) and ref for ref in refs) or
            not isinstance(metadata, dict) or len(set(refs)) != len(refs)):
        return _unknown("EXPECTATION_REFERENCES_INVALID")
    if any(not isinstance(ref, str) or ref not in expressions for ref in refs):
        return _unknown("CONDITION_UNRESOLVED")
    for ref in refs:
        e = metadata.get(ref)
        if (not isinstance(e, dict) or not all(k in e and e[k] is not None
                for k in ("observation", "typeRef", "time", "valueRef"))
                or not isinstance(e["valueRef"], str) or e["valueRef"] not in expressions):
            return _unknown("EXPECTATION_UNRESOLVED")

    # The adapter checks D and approved A before evaluating the query.
    # Introduce a local expression reference without mutating caller tables.
    local = dict(expressions)
    key = "__candidate_query_" + formal_solver.digest(task)
    if key in local:
        return _unknown("QUERY_REFERENCE_COLLISION")
    local[key] = {"op": "lit", "type": {"kind": "bool"}, "value": True}
    base = dict(task, kind="satisfiability", queryExprRef=[key])
    consistency = solver_task_adapter.execute_reference(base, local, models)
    if consistency["status"] != "sat":
        return dict(consistency, queryKind="expectation_conflict")

    pairs = []
    comparable = False
    for a, b in combinations(refs, 2):
        left, right = metadata[a], metadata[b]
        if all(left[k] == right[k] for k in ("observation", "typeRef", "time")):
            comparable = True
            pairs.append(_op("and", expressions[a], expressions[b],
                             _op("ne", expressions[left["valueRef"]], expressions[right["valueRef"]])))
    if not comparable:
        return _unknown("NO_COMPARABLE_EXPECTATIONS", queryKind="expectation_conflict")
    local[key] = pairs[0] if len(pairs) == 1 else _op("or", *pairs)
    result = solver_task_adapter.execute_reference(base, local, models)
    used = refs + [metadata[r]["valueRef"] for r in refs]
    used += [a["exprRef"] for a in task.get("assumptions", []) if isinstance(a, dict) and "exprRef" in a]
    return dict(result, queryKind="expectation_conflict",
                referenceDigest=formal_solver.digest(dict(task=task, model=models.get(task.get("modelDigest")),
                    expressions={ref: expressions.get(ref) for ref in used})))
