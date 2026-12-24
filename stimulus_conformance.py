"""Fixed-anchor stimulus conformance (EXT-130 candidate, docs/stimulus-conformance-contract.md v0.67).

Synthetic, same-domain explicit-cell matching only. No correlation solver, strict extra
stimulus detection, or actual waveform adapter. The DUT checkpoint is not evaluated.
"""

ORDER = ("conflict", "precondition_not_met", "mismatch", "unknown", "pending")


def _key(x):
    return (x.get("domain"), x.get("instance"), x.get("edge"), x.get("phase"), x.get("signal"))


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def evaluate(case):
    """Return {status, diagnostics}. Plan kind 'present' (default) compares the sampled value;
    kind 'accept' additionally requires outcome == 'accepted'. Observed outcome 'rejected' is a
    mismatch and 'timeout' is unknown; neither is ever matched."""
    if not case.get("current"):
        return {"status": "stale", "diagnostics": []}
    if not case.get("plan"):
        return {"status": "error", "diagnostics": []}
    index = {}
    for o in case.get("observations", []):
        index.setdefault(_key(o), []).append(o)
    closed = bool(case.get("windowClosed"))
    diagnostics = []
    for p in case["plan"]:
        obs = index.get(_key(p), [])
        kind = p.get("kind", "present")
        if not obs:
            status = "unknown" if closed else "pending"
        else:
            outcomes = {o.get("outcome") for o in obs}
            values = {o.get("value") for o in obs}
            if len(values) > 1 or len(outcomes) > 1:
                status = "conflict"
            elif "timeout" in outcomes:
                status = "unknown"
            else:
                v = next(iter(values))
                if not _is_int(v):
                    status = "unknown"
                elif v != p["value"]:
                    status = "precondition_not_met" if p["phase"] == "pre_sample" else "mismatch"
                elif "rejected" in outcomes:
                    status = "mismatch"
                elif kind == "accept" and "accepted" not in outcomes:
                    status = "unknown"
                else:
                    status = "matched"
        diagnostics.append({"edge": p["edge"], "signal": p["signal"], "phase": p["phase"],
                            "kind": kind, "status": status})
    overall = next((s for s in ORDER if any(d["status"] == s for d in diagnostics)), "matched")
    return {"status": overall, "diagnostics": diagnostics}
