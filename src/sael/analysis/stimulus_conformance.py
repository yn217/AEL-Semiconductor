"""Fixed-anchor stimulus conformance (EXT-130 candidate, docs/stimulus-conformance-contract.md v0.67).

Synthetic, same-domain explicit-cell matching only. No correlation solver, strict extra
stimulus detection, or actual waveform adapter. The DUT checkpoint is not evaluated.
"""

ORDER = ("conflict", "precondition_not_met", "mismatch", "unknown", "pending")
PHASES = {"pre_sample": 0, "pre": 0, "sampled": 1, "sample": 1, "post": 2}


def _key(x):
    return (x.get("domain"), x.get("instance"), x.get("edge"), x.get("phase"), x.get("signal"))


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _valid_cell(cell):
    return (isinstance(cell, dict) and
            all(isinstance(cell.get(k), str) and cell[k] for k in ("domain", "instance", "signal")) and
            _is_int(cell.get("edge")) and cell["edge"] >= 0 and cell.get("phase") in PHASES)


def evaluate(case):
    """Return {status, diagnostics}. Plan kind 'present' (default) compares the sampled value;
    kind 'accept' additionally requires outcome == 'accepted'. Observed outcome 'rejected' is a
    mismatch and 'timeout' is unknown; neither is ever matched."""
    if case.get("current") is not True:
        return {"status": "stale", "diagnostics": []}
    if not case.get("plan"):
        return {"status": "error", "diagnostics": []}
    if any(not _valid_cell(p) or not _is_int(p.get("value")) for p in case["plan"]):
        return {"status": "error", "diagnostics": []}
    observations = case.get("observations", [])
    if any(not _valid_cell(o) for o in observations):
        return {"status": "unknown", "diagnostics": []}
    index = {}
    for o in observations:
        index.setdefault(_key(o), []).append(o)
    closed = case.get("windowClosed") is True
    diagnostics = []
    used = set()
    for p in case["plan"]:
        obs = index.get(_key(p), [])
        kind = p.get("kind", "present")
        if kind not in ("present", "accept"):
            status = "unknown"
        elif obs and (_key(p), kind) in used:
            status = "conflict"
        elif not obs:
            status = "unknown" if closed else "pending"
        else:
            used.add((_key(p), kind))
            outcomes = {o.get("outcome") for o in obs}
            values = {o.get("value") for o in obs}
            if len(values) > 1 or len(outcomes) > 1:
                status = "conflict"
            elif kind == "accept" and "timeout" in outcomes:
                status = "unknown"
            else:
                v = next(iter(values))
                if not _is_int(v):
                    status = "unknown"
                elif v != p["value"]:
                    status = "precondition_not_met" if p["phase"] == "pre_sample" else "mismatch"
                elif kind == "accept" and "rejected" in outcomes:
                    status = "mismatch"
                elif kind == "accept" and "accepted" not in outcomes:
                    status = "unknown"
                else:
                    status = "matched"
        diagnostics.append({"edge": p["edge"], "signal": p["signal"], "phase": p["phase"],
                            "kind": kind, "status": status})
    # Explicit dependencies are checked in the observed domain/edge/phase coordinates.
    ids = {p["id"]: i for i, p in enumerate(case["plan"]) if "id" in p}
    if len(ids) != sum("id" in p for p in case["plan"]):
        return {"status": "conflict", "diagnostics": diagnostics}
    for i, p in enumerate(case["plan"]):
        for ref in p.get("dependsOn", []):
            j = ids.get(ref)
            status = "unknown"
            if j is not None and diagnostics[i]["status"] == diagnostics[j]["status"] == "matched":
                q = case["plan"][j]
                if p.get("domain") == q.get("domain") and p.get("phase") in PHASES and q.get("phase") in PHASES:
                    status = "matched" if (q["edge"], PHASES[q["phase"]]) < (p["edge"], PHASES[p["phase"]]) else "mismatch"
            diagnostics.append(dict(edge=p["edge"], signal=p["signal"], phase=p["phase"],
                                    kind="dependency", dependencyRef=ref, status=status))
    overall = next((s for s in ORDER if any(d["status"] == s for d in diagnostics)), "matched")
    return {"status": overall, "diagnostics": diagnostics}
