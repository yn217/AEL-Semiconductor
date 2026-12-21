"""Profile-to-profile configuration difference (docs/44 section 9.4).

Pure functions over already elaborated results and snapshot records. Anything the inputs cannot show is "unknown";
it is never reported as unchanged, not applicable, or passing."""
import re

UNKNOWN = "unknown"
_RANGE = re.compile(r"\[\s*(\d+)\s*:\s*(\d+)\s*\]")
_SCALAR = {"logic", "bit", "reg", "wire"}


def port_width(type_text):
    """Bit width of a port type string, or None when it is not a plain packed vector or scalar."""
    if not isinstance(type_text, str):
        return None
    ranges = _RANGE.findall(type_text)
    rest = _RANGE.sub("", type_text).strip()
    if rest not in _SCALAR:
        return None
    width = 1
    for high, low in ranges:
        width *= abs(int(high) - int(low)) + 1
    return width


def _usable(side):
    elab = side.get("elaboration")
    return isinstance(elab, dict) and elab.get("status") in ("elaborated", "partial") and not elab.get("truncated")


def _origin(side, name, parent):
    """Where a parameter value came from: only a top-level override is known from the profile alone."""
    overrides = (side.get("profile") or {}).get("parameterOverrides") or {}
    return "override" if parent is None and name in overrides else UNKNOWN


def _parameters(side):
    out = {}
    for item in side["elaboration"]["items"]:
        for name, value in sorted(item.get("parameters", {}).items()):
            out[(item["path"], name)] = dict(value=value, origin=_origin(side, name, item.get("parent")))
    return out


def _ports(side):
    out = {}
    for item in side["elaboration"]["items"]:
        for port in item.get("ports", []):
            out[(item["path"], port["name"])] = port
        if item.get("portCount", 0) > len(item.get("ports", [])):
            out[(item["path"], None)] = dict(truncated=True)
    return out


def _obligations(side):
    return {row["id"]: row for row in side.get("obligations", []) if row.get("profileId") == side.get("profileId")}


def _evidence(side):
    return {row["id"]: row for row in side.get("runs", []) if row.get("profileId") == side.get("profileId")}


def _state(obligation, runs):
    """Only a current run recorded for the same profile counts as executed."""
    if obligation is None:
        return UNKNOWN
    applicability = obligation.get("applicability")
    if applicability == "NA":
        return "notApplicable"
    if applicability != "applicable":
        return "undecided"
    return "runPresent" if any(r.get("freshness") == "current" for r in runs.values()) else "notExecuted"


def diff(base, target):
    """base/target: dict(snapshotId, profileId, profile, elaboration, obligations, runs)."""
    result = dict(base=dict(snapshotId=base.get("snapshotId"), profileId=base.get("profileId")),
                  target=dict(snapshotId=target.get("snapshotId"), profileId=target.get("profileId")))
    missing = [name for name, side in (("base", base), ("target", target)) if not _usable(side)]
    if missing:
        return dict(result, status=UNKNOWN, reason="elaboration unavailable: " + ", ".join(missing),
                    parameters=[], widths=[], instances=dict(added=[], removed=[], unselected=[]),
                    obligations=[], evidence=[])
    pa, pb = _parameters(base), _parameters(target)
    parameters = []
    for key in sorted(set(pa) | set(pb)):
        a, b = pa.get(key), pb.get(key)
        if a is None or b is None:
            change = "added" if a is None else "removed"
        elif a["value"] != b["value"]:
            change = "changed"
        else:
            continue
        parameters.append(dict(path=key[0], name=key[1], change=change, base=a and a["value"], target=b and b["value"],
                               baseOrigin=a and a["origin"], targetOrigin=b and b["origin"]))
    ta, tb = _ports(base), _ports(target)
    widths = []
    for key in sorted(k for k in set(ta) | set(tb) if k[1] is not None):
        a, b = ta.get(key), tb.get(key)
        if a is not None and b is not None and a["type"] == b["type"]:
            continue
        wa, wb = a and port_width(a["type"]), b and port_width(b["type"])
        if (a is not None and wa is None) or (b is not None and wb is None):
            change = UNKNOWN
        else:
            change = "added" if a is None else "removed" if b is None else "changed"
        widths.append(dict(path=key[0], port=key[1], change=change, baseType=a and a["type"], targetType=b and b["type"],
                           baseWidth=wa, targetWidth=wb))
    paths_a = {i["path"] for i in base["elaboration"]["items"]}
    paths_b = {i["path"] for i in target["elaboration"]["items"]}
    instances = dict(added=sorted(paths_b - paths_a), removed=sorted(paths_a - paths_b),
                     unselected=sorted(u["path"] for u in target["elaboration"].get("unselected", [])
                                       if u["path"] not in paths_b))
    oa, ob, ra, rb = _obligations(base), _obligations(target), _evidence(base), _evidence(target)
    obligations = []
    for oid in sorted(set(oa) | set(ob)):
        sa, sb = _state(oa.get(oid), ra), _state(ob.get(oid), rb)
        if sa != sb or sa in (UNKNOWN, "undecided"):
            obligations.append(dict(id=oid, base=sa, target=sb))
    evidence = [dict(id=rid, profileId=row["profileId"], freshness=row.get("freshness", UNKNOWN),
                     counts=row.get("freshness") == "current") for rid, row in sorted(rb.items())]
    partial = bool(base["elaboration"].get("unresolved") or target["elaboration"].get("unresolved")
                   or any(k[1] is None for k in list(ta) + list(tb)))
    return dict(result, status="compared", partial=partial, parameters=parameters, widths=widths,
                instances=instances, obligations=obligations, evidence=evidence)
