"""Clock/reset/CDC exploration candidates (docs/40 §8.3, candidate contract; no schema/API link).

Registers hand-listed combination candidates for the eight §8.3 categories, maps each to caller-given verification
obligations (docs/09), and reports unexplored apart from out_of_scope. Nothing is inferred: MTBF needs a technology
basis, an out_of_scope entry needs a reason, and an unmapped candidate is reported as unmapped, never as covered.
"""
CATEGORIES = ("clock_run_stop", "reset", "pulse_width_interval", "mode", "one_side_reset_in_flight",
              "stop_release", "mux_switch_request", "icg_enable_test_enable")
STATUSES = ("unexplored", "explored", "out_of_scope")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def register(candidates):
    """candidates: [{id, category, operands, status?, reason?, obligationRefs?}] -> normalised draft rows + errors.
    Status defaults to unexplored. Invalid rows are rejected with a code, not repaired."""
    rows, errors, seen = [], [], set()
    for item in candidates if isinstance(candidates, (list, tuple)) else ():
        item = item if isinstance(item, dict) else {}
        cid, status = item.get("id"), item.get("status", "unexplored")
        if not _text(cid) or cid in seen:
            errors.append(dict(id=cid, code="ID_INVALID_OR_DUPLICATE"))
            continue
        seen.add(cid)
        if item.get("category") not in CATEGORIES:
            errors.append(dict(id=cid, code="CATEGORY_UNKNOWN"))
        elif status not in STATUSES:
            errors.append(dict(id=cid, code="STATUS_UNKNOWN"))
        elif status == "out_of_scope" and not _text(item.get("reason")):
            errors.append(dict(id=cid, code="OUT_OF_SCOPE_REASON_MISSING"))
        elif not isinstance(item.get("operands"), dict) or not item["operands"]:
            errors.append(dict(id=cid, code="OPERANDS_MISSING"))
        else:
            refs = item.get("obligationRefs")
            refs = sorted({r for r in refs if _text(r)}) if isinstance(refs, (list, tuple)) else []
            rows.append(dict(id=cid, category=item["category"], operands=item["operands"], status=status,
                             reason=item.get("reason"), obligationRefs=refs, review="draft"))
    return dict(candidates=rows, errors=errors)


def mtbf(claim):
    """An MTBF figure is stated only with a technology basis (library/process reference); otherwise unknown."""
    claim = claim if isinstance(claim, dict) else {}
    basis = claim.get("technologyBasis")
    value = claim.get("mtbfSeconds")
    if not _text(basis):
        return dict(status="unknown", reason="technology basis missing")
    if type(value) not in (int, float) or value <= 0:
        return dict(status="unknown", reason="MTBF value missing or invalid", technologyBasis=basis)
    return dict(status="stated", mtbfSeconds=value, technologyBasis=basis, safetyClaim="none")


def coverage(candidates, obligations):
    """Per category: explored / unexplored / out_of_scope counts; categories with no candidate (notRegistered, which is
    not out_of_scope); candidates without an obligation (unmapped) or naming an unknown one."""
    known = {o for o in obligations if _text(o)} if isinstance(obligations, (list, tuple, set)) else set()
    reg = register(candidates)
    out = {c: dict(explored=0, unexplored=0, out_of_scope=0) for c in CATEGORIES}
    unmapped, bad_refs = [], []
    for row in reg["candidates"]:
        out[row["category"]][row["status"]] += 1
        if not row["obligationRefs"]:
            unmapped.append(row["id"])
        elif not set(row["obligationRefs"]) <= known:
            bad_refs.append(row["id"])
    return dict(categories=out, notRegistered=[c for c in CATEGORIES if sum(out[c].values()) == 0],
                unmapped=unmapped, unknownObligationRefs=bad_refs, errors=reg["errors"],
                complete=False if reg["errors"] else None)
