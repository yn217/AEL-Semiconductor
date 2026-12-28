"""Read-only, scoped IP boundary comparison (EXT-106).

Uses the interface contract evaluator for structural and handshake checks.
Results describe the supplied connection only. They confer no approval and do
not establish whole-system compatibility or RTL conformance.
"""
from . import interface_contract as interface


def _scope(record):
    return (record.get("snapshot", record.get("baseSnapshotId")),
            record.get("profile", record.get("profileId")))


def _anchors(record):
    return record.get("sourceAnchors") or record.get("sourceAnchorRefs") or []


def _status(findings):
    states = {f["status"] for f in findings}
    return "mismatch" if "mismatch" in states else "unknown" if "unknown" in states or not states else "ok"


def _source(record):
    return {**{k: record[k] for k in ("id", "instanceRef", "sourceText") if k in record},
            "sourceAnchors": _anchors(record)}


def _nonempty_contracts(guarantee, assumption, context):
    """Reject vacuous inclusion over an impossible guarantee or assumption."""
    from sael.analysis.bounded_solver import solve

    expressions = context.get("expressions", {})
    results = []
    for clause in (guarantee, assumption):
        predicate = expressions.get(clause.get("predicateRef"))
        if not isinstance(predicate, str) or not predicate:
            return False, results
        try:
            result = solve(dict(id="ip-boundary-feasibility", kind="satisfiability",
                                variables=context["variables"], queries=[predicate],
                                domain=context.get("domain", []),
                                assumptions=context.get("assumptions", []),
                                maxAssignments=context.get("resourceLimit", 10000),
                                timeoutMs=context.get("timeoutMs", 1000)))
        except (TypeError, ValueError, KeyError):
            return False, results
        results.append(result)
        if result["status"] != "sat" or result["assumptionStatus"] != "consistent":
            return False, results
    return True, results


def compare_boundary(binding, endpoints, clauses=(), solver_context=None, reverse_binding=None):
    """Preview a direct boundary. Reverse traffic requires its own explicit binding.

    Clauses use the existing interface contract's guarantee/assumption fields.
    Missing or unapproved semantic evidence stays unknown. No input is modified.
    Adapter evaluation is outside this direct-boundary preview.
    """
    endpoints = list(endpoints)
    clauses = list(clauses)
    sources = {}
    result = {"bindingRef": binding.get("id"), "scope": "direct_boundary",
              "sources": sources, "findings": [], "reverseCoverage": "not_requested"}

    def unknown(reason):
        return {**result, "status": "unknown", "reason": reason}

    pair = []
    for side in ("producer", "consumer"):
        ref = binding.get(side + "Ref")
        matches = [e for e in endpoints if ref and e.get("id") == ref]
        if len(matches) != 1:
            sources[side] = None
            pair.append(None)
        else:
            sources[side] = _source(matches[0])
            pair.append(matches[0])
    if any(e is None for e in pair):
        return unknown("endpoint_unresolved_or_ambiguous")
    if not all(e.get("instanceRef") for e in pair) or pair[0]["instanceRef"] == pair[1]["instanceRef"]:
        return unknown("distinct_instances_unconfirmed")
    scope = _scope(binding)
    if not all(scope) or any(_scope(e) != scope for e in pair):
        return unknown("scope_unconfirmed_or_differs")
    if not all(_anchors(e) for e in pair):
        return unknown("source_unconfirmed")
    if not all(e.get("sourceText") for e in pair):
        return unknown("source_text_unconfirmed")
    if binding.get("adapterRef"):
        return unknown("adapter_contract_not_supported")

    normalized = [{**e, "snapshot": scope[0], "profile": scope[1]} for e in pair]
    normalized_binding = {**binding, "snapshot": scope[0], "profile": scope[1]}
    # Clauses are handled separately so that an absent semantic proof cannot
    # be hidden by a successful structural check.
    checked = interface.evaluate_binding(normalized_binding, normalized)
    wanted = {"direction", "width", "bitMapping", "domain", "reset", "protocolVersion", "handshake"}
    findings = [f for f in checked["findings"] if f["check"] in wanted]
    for field, supported in (("signedness", ("signed", "unsigned")),
                             ("byteOrder", ("little", "big")),
                             ("protocolRef", None)):
        a, b = (e.get(field) for e in pair)
        known = bool(a and b) and (supported is None or (a in supported and b in supported))
        status = "unknown" if not known else "ok" if a == b else "mismatch"
        findings.append({"bindingRef": binding.get("id"), "check": field, "status": status,
                         "reason": field + ("_unknown" if status == "unknown" else
                                           "_equal" if status == "ok" else "_differs"),
                         "producer": a, "consumer": b})

    p, c = pair
    guarantees = [x for x in clauses if x.get("kind") == "guarantee" and x.get("endpointRef") == p["id"]]
    assumptions = [x for x in clauses if x.get("kind") == "assumption" and x.get("endpointRef") == c["id"]]
    semantic = {"bindingRef": binding.get("id"), "check": "contract", "status": "unknown",
                "reason": "clause_missing_or_composition_unspecified"}
    if len(guarantees) == len(assumptions) == 1:
        g, a = guarantees[0], assumptions[0]
        semantic["clauseRefs"] = [g.get("id"), a.get("id")]
        if _scope(g) != scope or _scope(a) != scope or not _anchors(g) or not _anchors(a):
            semantic["reason"] = "clause_scope_or_source_unconfirmed"
        elif any(x.get("lifecycle", x.get("reviewState")) != "approved" for x in (g, a)):
            semantic["reason"] = "unapproved_clause"
        elif solver_context is not None and any(
                x.get("reviewState") != "approved" or x.get("id") in (g.get("id"), a.get("id"))
                for x in solver_context.get("assumptions", [])):
            semantic["reason"] = "environment_assumption_unconfirmed"
        else:
            g, a = ({**x, "snapshot": scope[0], "profile": scope[1]} for x in (g, a))
            verdict = interface.compatibility(g, a, solver_context)
            semantic.update(status={"compatible": "ok", "incompatible": "mismatch"}.get(
                verdict["verdict"], "unknown"), reason=verdict["basis"], assessment=verdict)
            if verdict["verdict"] == "compatible":
                if solver_context is None:
                    semantic.update(status="unknown", reason="contract_feasibility_unconfirmed")
                else:
                    feasible, evidence = _nonempty_contracts(g, a, solver_context)
                    semantic["feasibility"] = evidence
                    if not feasible:
                        semantic.update(status="unknown", reason="contract_feasibility_unconfirmed")
    findings.append(semantic)
    source_refs = {side: {"endpointRef": e["id"], "sourceAnchors": _anchors(e)}
                   for side, e in zip(("producer", "consumer"), pair)}
    result["findings"] = [{**f, "sourceRefs": source_refs} for f in findings]
    result["status"] = _status(findings)
    if reverse_binding is not None:
        result["reverseCoverage"] = "requested"
        reverse_refs = [reverse_binding.get(side + "Ref") for side in ("producer", "consumer")]
        reverse_pairs = [[e for e in endpoints if ref and e.get("id") == ref] for ref in reverse_refs]
        if (_scope(reverse_binding) != scope or any(len(m) != 1 for m in reverse_pairs) or
                [m[0].get("instanceRef") for m in reverse_pairs] != [c["instanceRef"], p["instanceRef"]]):
            reverse = {"status": "unknown", "reason": "reverse_scope_or_endpoints_differ"}
        else:
            reverse = compare_boundary(reverse_binding, endpoints, clauses, solver_context)
        result["reverse"] = reverse
        result["status"] = _status([{"status": result["status"]}, {"status": reverse["status"]}])
    return result
