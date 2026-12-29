"""Fixed evaluation window for performance / clock-power results (REM-052, docs/47, 48, 40).

Candidate library only (no schema/API change). PVT, clock, profile and load are separate inputs;
measured and model values are separate records and never merged; a result is applicable only to the
window whose key equals its own, and synthesis results are never carried over to a real SoC.
Missing inputs stay `unknown`; nothing is defaulted.
"""
import hashlib
import json
import re
from decimal import Decimal

PVT_FIELDS = ("process", "voltage", "temperature")
CLOCK_FIELDS = ("clockRef", "frequency")
KINDS = ("measured", "model")
ENVIRONMENTS = ("soc", "emulation", "rtlSim", "synthesis")
TIME_UNITS = dict(ns=Decimal(1), us=Decimal(10) ** 3, ms=Decimal(10) ** 6, s=Decimal(10) ** 9)
TIME_PATTERN = re.compile(r"^(\d+(?:\.\d+)?)(ns|us|ms|s)$")


def _present(v):
    return isinstance(v, str) and v != ""


def _duration(v):
    """(record, nanoseconds) for '<number><ns|us|ms|s>'; a zero duration needs no unit. Anything else is None."""
    if v == "0" or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0):
        return dict(value="0", unit=None), Decimal(0)
    m = TIME_PATTERN.match(v) if isinstance(v, str) else None
    if m is None:
        return None
    return dict(value=m.group(1), unit=m.group(2)), Decimal(m.group(1)) * TIME_UNITS[m.group(2)]


def _key(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf8")).hexdigest()[:16]


def make_window(window_id, *, snapshot_id, profile_id, pvt, clock, load, environment):
    """Build a window. Each group is kept separate; absent fields become 'unknown' and are listed."""
    if environment is not None and environment not in ENVIRONMENTS:
        raise ValueError("invalid environment")
    groups = dict(
        pvt={f: pvt.get(f) if _present(pvt.get(f)) else "unknown" for f in PVT_FIELDS},
        clock={f: clock.get(f) if _present(clock.get(f)) else "unknown" for f in CLOCK_FIELDS},
        profile=profile_id if _present(profile_id) else "unknown",
        load=load if _present(load) else "unknown",
    )
    missing = [g + "." + f for g in ("pvt", "clock") for f, v in groups[g].items() if v == "unknown"]
    missing += [g for g in ("profile", "load") if groups[g] == "unknown"]
    if not _present(snapshot_id):
        missing.append("snapshotId")
    if environment is None:
        missing.append("environment")
    body = dict(groups, snapshotId=snapshot_id, environment=environment or "unknown")
    return dict(id=window_id, key=_key(body), fixed=not missing, missing=missing, **body)


def bind_measurement(window, spec):
    """Attach the docs/48 9.1 measurement window; each time has its own unit, start must precede end."""
    spec = spec if isinstance(spec, dict) else {}
    durations = {f: _duration(spec.get(f)) for f in ("warmup", "start", "end")}
    measurement = {f: d[0] if d else "unknown" for f, d in durations.items()}
    include = spec.get("includeIncomplete")
    measurement["includeIncomplete"] = include if isinstance(include, bool) else "unknown"
    # Rebinding replaces the previous measurement window, including its
    # missing-field diagnostics. Keep only the operating conditions here.
    missing = [field for field in window["missing"] if not field.startswith("measurement.")]
    missing += ["measurement." + f for f, v in measurement.items() if v == "unknown"]
    if durations["start"] and durations["end"] and durations["start"][1] >= durations["end"][1]:
        missing.append("measurement.range (start must precede end)")
    body = {f: window[f] for f in ("pvt", "clock", "profile", "load", "snapshotId", "environment")}
    body["measurement"] = measurement
    return dict(window, key=_key(body), fixed=not missing, missing=missing, measurement=measurement)


def window_from_spec(spec, snapshot_id, profile_id):
    """Window from a request object (pvt, clock, load, environment, measurement); anything absent stays unknown."""
    spec = spec if isinstance(spec, dict) else {}
    window = make_window("EW", snapshot_id=snapshot_id, profile_id=profile_id,
                         pvt=spec.get("pvt") if isinstance(spec.get("pvt"), dict) else {},
                         clock=spec.get("clock") if isinstance(spec.get("clock"), dict) else {},
                         load=spec.get("load"), environment=spec.get("environment"))
    return bind_measurement(window, spec.get("measurement"))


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
    if "measurement" not in target:
        return False, "target window has no measurement window (docs/48 9.1)"
    if not target["fixed"]:
        return False, "target window not fixed: " + ",".join(target["missing"])
    if result["environment"] == "synthesis" and target["environment"] == "soc":
        return False, "synthesis result is not valid for a real SoC"
    if result["windowKey"] != target["key"]:
        return False, "window key mismatch (PVT/clock/profile/load/snapshot differ)"
    if result["environment"] != target["environment"]:
        return False, "result environment differs from window"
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


def report_for(records, target, snapshot, profile, *, snapshot_field, profile_field):
    """Partition recorded values without treating a model estimate as a measurement."""
    out = dict(measured=[], model=[], rejected=[])
    for record in records:
        if not isinstance(record, dict):
            continue
        if record.get(snapshot_field) != snapshot or record.get(profile_field) != profile:
            why = "snapshot or profile differs from target"
        elif record.get("kind") not in KINDS:
            why = "result kind must be measured or model"
        elif not _present(record.get("source")) or record.get("value") is None:
            why = "result value or source missing"
        else:
            ok, why = judge(record, target)
            if ok:
                out[record["kind"]].append(record)
                continue
        out["rejected"].append(dict(record, reason=why))
    return out
