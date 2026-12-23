"""docs/53 9.4 / 9.2: Core-side view model for the Chiplet/Die link view. The Viewer draws these results and never recomputes
them. CANDIDATE contract (docs/53 9 is unadopted). Missing evidence is 'unknown'; 0 and False are real values."""
import json
from pathlib import Path

UNKNOWN = "unknown"
CONTRACT_FIELDS = ("width", "payloadFormat", "creditUnit", "clockRelation")


def _val(v):
    return UNKNOWN if v is None else v


def _is_num(v):
    return type(v) is int


def compare_endpoints(link):
    ends = link.get("endpoints") or []
    if len(ends) < 2 or not isinstance(ends[0], dict) or not isinstance(ends[1], dict):
        return dict(linkId=link.get("id"), complete=False,
                    rows=[dict(field=f, a=UNKNOWN, b=UNKNOWN, result=UNKNOWN) for f in CONTRACT_FIELDS])
    a, b = ends[0], ends[1]
    rows = []
    for field in CONTRACT_FIELDS:
        av, bv = a.get(field), b.get(field)
        if av is None or bv is None:
            result = UNKNOWN
        else:
            result = "match" if type(av) is type(bv) and av == bv else "mismatch"
        rows.append(dict(field=field, a=_val(av), b=_val(bv), result=result))
    return dict(linkId=link.get("id"), complete=True, rows=rows)


def link_state(link, rules):
    """Link active and accept permission are separate; accept comes only from the matching TrainingRule."""
    rule = next((r for r in rules or [] if r.get("state") == link.get("trainingState")), None)
    accept = rule.get("acceptAllowed") if rule else None
    recovery = rule.get("recovery") if rule else None
    return dict(linkId=link.get("id"), active=_val(link.get("active")), trainingState=_val(link.get("trainingState")),
                acceptAllowed=_val(accept), recovery=_val(recovery))


def lane_table(link):
    rows = [dict(id=l.get("id"), width=_val(l.get("width")), status=_val(l.get("status")),
                 repairMapping=_val(l.get("repairMapping"))) for l in link.get("lanes") or []]
    widths_known = bool(rows) and all(_is_num(r["width"]) for r in rows)
    total = sum(r["width"] for r in rows) if widths_known else UNKNOWN
    ends = link.get("endpoints") or []
    declared = ends[0].get("width") if ends and isinstance(ends[0], dict) else None
    if declared is None or total == UNKNOWN or any(r["status"] == UNKNOWN for r in rows):
        degraded = UNKNOWN
    else:
        degraded = total < declared or any(r["status"] != "ok" for r in rows)
    return dict(linkId=link.get("id"), rows=rows, totalWidth=total, degraded=degraded)


def compare_logs(left, right):
    other = {e.get("id"): e for e in right or []}
    seen, rows = set(), []
    for e in left or []:
        o = other.get(e.get("id"))
        seen.add(e.get("id"))
        rows.append(dict(id=e.get("id"), left=e, right=o,
                         result="missing-right" if o is None else ("match" if e.get("value") == o.get("value") else "mismatch")))
    for e in right or []:
        if e.get("id") not in seen:
            rows.append(dict(id=e.get("id"), left=None, right=e, result="missing-left"))
    return rows


def build_view(data, snapshot, profile):
    if not snapshot or not profile:
        raise ValueError("snapshot and profile are required")
    rules = data.get("trainingRules") or []
    links = [dict(id=l.get("id"), contract=compare_endpoints(l), state=link_state(l, rules), lanes=lane_table(l),
                  sourceAnchorRefs=l.get("sourceAnchorRefs") or [], rtlAnchorRefs=l.get("rtlAnchorRefs") or [])
             for l in data.get("links") or []]
    logs = data.get("logs") or {}
    return dict(snapshot=snapshot, profile=profile, dies=data.get("dies") or [], links=links,
                logs=compare_logs(logs.get("left"), logs.get("right")))


def view_for(root, target_profile=None, target_snapshot=None):
    """Recorded candidate fixture under root/fixture.json -> view; None when unreadable. A different profile or snapshot
    returns a status with no judged rows (nothing is carried over as a pass)."""
    try:
        data = json.loads((Path(root) / "fixture.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("profile") or not data.get("snapshot"):
        return None
    meta = dict(fixtureId=data.get("fixtureId"), provenance=data.get("provenance", "unspecified"),
                snapshot=data["snapshot"], profile=data["profile"], dies=[], links=[], logs=[])
    if target_profile is not None and target_profile != data["profile"]:
        return dict(meta, status="profile_mismatch",
                    reason="fixture profile %r != requested %r" % (data["profile"], target_profile))
    if target_snapshot is not None and target_snapshot != data["snapshot"]:
        return dict(meta, status="snapshot_mismatch",
                    reason="fixture snapshot %r != requested %r" % (data["snapshot"], target_snapshot))
    return dict(meta, status="ok", **build_view(data, data["snapshot"], data["profile"]))
