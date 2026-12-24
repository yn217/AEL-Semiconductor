"""Fixed evaluation window for performance / clock-power results (REM-052, docs/47, 48, 40).

Candidate library only (no schema/API change). PVT, clock, profile and load are separate inputs;
measured and model values are separate records and never merged; a result is applicable only to the
window whose key equals its own, and synthesis results are never carried over to a real SoC.
Missing inputs stay `unknown`; nothing is defaulted.
"""
import hashlib
import json

PVT_FIELDS = ("process", "voltage", "temperature")
CLOCK_FIELDS = ("clockRef", "frequency")
KINDS = ("measured", "model")
ENVIRONMENTS = ("soc", "emulation", "rtlSim", "synthesis")


def _present(v):
    return isinstance(v, str) and v != ""


def make_window(window_id, *, snapshot_id, profile_id, pvt, clock, load, environment):
    """Build a window. Each group is kept separate; absent fields become 'unknown' and are listed."""
    if environment not in ENVIRONMENTS:
        raise ValueError("invalid environment")
    groups = dict(
        pvt={f: pvt.get(f) if _present(pvt.get(f)) else "unknown" for f in PVT_FIELDS},
        clock={f: clock.get(f) if _present(clock.get(f)) else "unknown" for f in CLOCK_FIELDS},
        profile=profile_id if _present(profile_id) else "unknown",
        load=load if _present(load) else "unknown",
    )
    missing = [g + "." + f for g in ("pvt", "clock") for f, v in groups[g].items() if v == "unknown"]
    missing += [g for g in ("profile", "load") if groups[g] == "unknown"]
    body = dict(groups, snapshotId=snapshot_id, environment=environment)
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf8")).hexdigest()[:16]
    return dict(id=window_id, key=key, fixed=not missing, missing=missing, **body)


def make_result(window, kind, quantity, value, source):
    """A measured or model value bound to the window it was obtained under."""
    if kind not in KINDS:
        raise ValueError("kind must be measured or model")
    if not _present(source):
        raise ValueError("source required")
    return dict(windowId=window["id"], windowKey=window["key"], kind=kind, quantity=quantity,
                value=value, source=source, environment=window["environment"])


def applicability(result, target):
    """Whether `result` may be used for `target`: (ok, reason)."""
    if not target["fixed"]:
        return False, "target window not fixed: " + ",".join(target["missing"])
    if result["windowKey"] != target["key"]:
        if result["environment"] == "synthesis" and target["environment"] == "soc":
            return False, "synthesis result is not valid for a real SoC"
        return False, "window key mismatch (PVT/clock/profile/load/snapshot differ)"
    return True, "ok"


def judge(item, target):
    """applicability for a record that may lack window binding fields (windowKey/environment): (ok, reason)."""
    if not isinstance(target, dict) or "key" not in target or "fixed" not in target:
        return False, "evaluation window invalid"
    if not _present(item.get("windowKey")):
        return False, "result has no evaluation window binding"
    return applicability(dict(item, environment=item.get("environment")), target)


def report(results, target):
    """Measured and model values side by side but never merged or substituted for each other."""
    out = dict(measured=[], model=[], rejected=[])
    for r in results:
        ok, why = applicability(r, target)
        (out[r["kind"]] if ok else out["rejected"]).append(r if ok else dict(r, reason=why))
    return out
