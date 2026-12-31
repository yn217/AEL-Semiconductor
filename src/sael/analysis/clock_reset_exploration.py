"""Clock/reset/CDC exploration candidates (docs/40 §8.3, candidate contract; no schema/API link).

Registers hand-listed combination candidates for the eight §8.3 categories, maps each to caller-given verification
obligations (docs/09), and reports unexplored apart from out_of_scope. Nothing is inferred: MTBF needs a technology
basis, an out_of_scope entry needs a reason, and an unmapped candidate is reported as unmapped, never as covered.
"""
from copy import deepcopy

CATEGORIES = ("clock_run_stop", "reset", "pulse_width_interval", "mode", "one_side_reset_in_flight",
              "stop_release", "mux_switch_request", "icg_enable_test_enable")
STATUSES = ("unexplored", "explored", "out_of_scope", "unknown")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def register(candidates):
    """candidates: [{id, category, operands, status?, reason?, obligationRefs?}] -> normalised draft rows + errors.
    Status defaults to unexplored. Invalid rows are rejected with a code, not repaired."""
    rows, errors, seen = [], [], set()
    for item in candidates if isinstance(candidates, (list, tuple)) else ():
        item = item if isinstance(item, dict) else {}
        cid, status = item.get("id"), item.get("status", item.get("explorationState", "unexplored"))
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
            row = dict(id=cid, category=item["category"], operands=deepcopy(item["operands"]), status=status,
                       reason=item.get("reason"), obligationRefs=refs, review="draft")
            for key in ("profileId", "specVersion", "snapshotId", "instancePath", "sourceAnchors",
                        "expectations", "unknownChannels"):
                if key in item:
                    row[key] = deepcopy(item[key])
            rows.append(row)
    return dict(candidates=rows, errors=errors)


_RS = ("run", "stop")
_AXES = {
    "clock_run_stop": (("source_clock", _RS), ("dest_clock", _RS)),
    "reset": (("source_reset", ("asserted", "deasserted")), ("dest_reset", ("asserted", "deasserted"))),
    "pulse_width_interval": (("pulse_width", ("below_min", "at_min", "above_min")),
                             ("pulse_interval", ("below_min", "at_min", "above_min"))),
    "one_side_reset_in_flight": (("reset_side", ("source", "dest")),
                                 ("transfer_phase", ("before_request", "request_in_flight", "response_in_flight"))),
    "stop_release": (("stopped_side", ("source", "dest", "both")),
                     ("release_timing", ("while_idle", "while_in_flight"))),
    "mux_switch_request": (("switch_timing", ("before_request", "during_request", "after_request")),),
    "icg_enable_test_enable": (("enable", (0, 1)), ("test_enable", (0, 1))),
}


def explore(profile_id, spec_version, modes=None, out_of_scope=None, pulse_limits=None):
    """Enumerate the docs/40 §8.3 combination candidates (axis values only; thresholds/expectations are not invented).

    Pulse min values and expected behaviour are not in the spec, so every row carries unknownChannels=["expected"].
    `mode` needs spec-defined mode names (`modes`); without them one `unknown` row is returned, not guessed.
    `out_of_scope` {category: reason} marks a whole category apart from unexplored. `complete` is never True."""
    if not _text(profile_id):
        raise ValueError("profile_id required")
    if modes is not None and (not isinstance(modes, (list, tuple)) or not all(_text(m) for m in modes)
                              or len(set(modes)) != len(modes)):
        raise ValueError("modes must contain distinct nonempty names")
    pulse_limits = {} if pulse_limits is None else pulse_limits
    if not isinstance(pulse_limits, dict) or set(pulse_limits) - {"pulse_width", "pulse_interval"}:
        raise ValueError("Invalid pulse limit axes")
    for limit in pulse_limits.values():
        if (not isinstance(limit, dict) or type(limit.get("minimum")) is not int
                or type(limit.get("step")) is not int or not 0 < limit["step"] <= limit["minimum"]
                or not _text(limit.get("unit")) or not isinstance(limit.get("sourceAnchors"), list)
                or not limit["sourceAnchors"] or not all(_text(a) for a in limit["sourceAnchors"])):
            raise ValueError("Pulse limits need a minimum, positive step, unit and source anchors")
    out_of_scope = out_of_scope or {}
    for cat, why in out_of_scope.items():
        if cat not in CATEGORIES or not _text(why):
            raise ValueError("out_of_scope needs a known category and a reason")
    import itertools
    rows = []
    for cat in CATEGORIES:
        if cat == "mode":
            names = [m for m in (modes or ()) if _text(m)]
            combos = [dict(mode=m) for m in names]
            combos = combos or [None]
        else:
            axes = _AXES[cat]
            combos = [dict(zip((a for a, _ in axes), vals)) for vals in itertools.product(*(v for _, v in axes))]
        for n, ops in enumerate(combos, 1):
            state, reason = "unexplored", None
            if cat == "pulse_width_interval":
                ops = dict(ops)
                for axis, limit in pulse_limits.items():
                    offset = {"below_min": -1, "at_min": 0, "above_min": 1}[ops[axis]]
                    ops[axis + "Value"] = limit["minimum"] + offset * limit["step"]
                    ops[axis + "Unit"] = limit["unit"]
                    ops[axis + "SourceAnchors"] = list(limit["sourceAnchors"])
            if cat in out_of_scope:
                state, reason = "out_of_scope", out_of_scope[cat]
            elif ops is None:
                state, reason, ops = "unknown", "mode names are not defined in the spec", dict(mode=None)
            rows.append(dict(id="CR-%s-%02d" % (cat, n), category=cat, operands=ops, profileId=profile_id,
                             specVersion=spec_version, explorationState=state, reason=reason,
                             unknownChannels=["expected"]))
    return dict(profileId=profile_id, specVersion=spec_version, candidates=rows, complete=None)


def mtbf(claim):
    """An MTBF figure is stated only with a technology basis (library/process reference); otherwise unknown."""
    claim = claim if isinstance(claim, dict) else {}
    basis = claim.get("technologyBasis")
    value = claim.get("mtbfSeconds")
    if not _text(basis):
        return dict(status="unknown", reason="technology basis missing")
    import math
    if type(value) not in (int, float) or value <= 0 or (type(value) is float and not math.isfinite(value)):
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
        counts = out[row["category"]]
        counts[row["status"]] = counts.get(row["status"], 0) + 1
        if not row["obligationRefs"]:
            unmapped.append(row["id"])
        elif not set(row["obligationRefs"]) <= known:
            bad_refs.append(row["id"])
    return dict(categories=out, notRegistered=[c for c in CATEGORIES if sum(out[c].values()) == 0],
                unmapped=unmapped, unknownObligationRefs=bad_refs, errors=reg["errors"],
                complete=False if reg["errors"] else None)
