"""docs/92 8.2 pipeline: per-stage status, include cycle check and snapshot publication gate.

Only stages the existing compile result can evidence are reported "done"; the rest are
"unsupported" and never inferred from other stages."""

STAGES = (
    (1, "include_resolution"), (2, "preprocess_macro_spans"), (3, "syntax_parse"),
    (4, "package_typedef_parameter"), (5, "instance_expansion"), (6, "generate_bind_interface"),
    (7, "connection_normalization"), (8, "process_dependencies"), (9, "publish"),
)
UNSUPPORTED = {2: "macro definition/call/expansion span mapping is not produced",
               7: "port actual to Connection normalization is not produced",
               8: "process and read/write/control dependency extraction is not produced"}


def include_cycles(edges):
    """Cycles in {file: [included files]}; each cycle starts and ends at the same file."""
    cycles, state, stack = [], {}, []

    def visit(node):
        state[node] = 1
        stack.append(node)
        for nxt in sorted(edges.get(node, ())):
            if state.get(nxt) == 1:
                cycles.append(stack[stack.index(nxt):] + [nxt])
            elif nxt not in state:
                visit(nxt)
        stack.pop()
        state[node] = 2

    for node in sorted(edges):
        if node not in state:
            visit(node)
    return cycles


def stage_report(result):
    """Stage list for one compile/run result; missing evidence yields unsupported/unknown, not done."""
    status = result.get("status")
    failed = status in ("error", None)
    unresolved = result.get("unresolved") or []
    cycles = include_cycles(result.get("includeEdges") or {})
    limited = status == "limit" or bool(result.get("truncated"))
    out = []
    for number, name in STAGES:
        row = dict(stage=number, name=name, state="done", reason=None)
        if number in UNSUPPORTED:
            row.update(state="unsupported", reason=UNSUPPORTED[number])
        elif number == 1 and cycles:
            row.update(state="failed", reason="include cycle", cycles=cycles)
        elif number == 3 and failed:
            row.update(state="failed", reason=result.get("diagnostics") or "parse failed")
        elif number == 4 and unresolved:
            row.update(state="failed" if failed else "partial", reason="unresolved references",
                       unresolved=unresolved)
        elif number == 4 and failed:
            row.update(state="unknown", reason="not evidenced after failure")
        elif number == 5 and failed:
            row.update(state="failed", reason="no hierarchy")
        elif number == 5 and limited:
            row.update(state="partial", reason=result.get("diagnostics") or "limit reached")
        elif number == 6:
            row.update(state="failed" if failed else "partial",
                       reason="generate if/for selection only; instance array, bind, interface/modport not reported separately",
                       unselected=len(result.get("unselected") or []))
        elif number == 9:
            ok = publishable(result)
            row.update(state="done" if ok else "failed", reason=None if ok else "quality check not met")
        out.append(row)
    return out


def publishable(result):
    """Only a fully elaborated, untruncated result without include cycles may become current."""
    return (result.get("status") == "elaborated" and not result.get("truncated")
            and not include_cycles(result.get("includeEdges") or {}))


def failed_scopes(result):
    """Enumerate scopes that did not elaborate."""
    scopes = [dict(kind=u["kind"], name=u.get("name"), file=u.get("file"), line=u.get("line"))
              for u in result.get("unresolved") or []]
    scopes += [dict(kind="include_cycle", cycle=c) for c in include_cycles(result.get("includeEdges") or {})]
    if result.get("status") in ("error", "limit"):
        scopes.append(dict(kind="run", status=result["status"], diagnostics=result.get("diagnostics")))
    return scopes


def publish(previous, result):
    """Return (current, outcome). A non-publishable result never replaces the previous snapshot."""
    if publishable(result):
        return result, dict(published=True, failedScopes=[], stages=stage_report(result))
    return previous, dict(published=False, failedScopes=failed_scopes(result),
                          stages=stage_report(result), protected=previous is not None)
