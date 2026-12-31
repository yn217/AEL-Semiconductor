"""docs/53 9.4 / 9.2: Core-side view model for the Chiplet/Die link view. The Viewer draws these results and never recomputes
them. CANDIDATE contract (docs/53 9 is unadopted). Missing evidence is 'unknown'; 0 and False are real values."""
import json
from pathlib import Path

import chiplet_contract
from sael.analysis.chiplet_exploration import explore

UNKNOWN = "unknown"
CONTRACT_FIELDS = ("width", "payloadFormat", "creditUnit", "clockRelation")


def _val(v):
    return UNKNOWN if v is None else v


def _is_num(v):
    return type(v) is int


def compare_endpoints(link):
    ends = link.get("endpoints") or []
    if len(ends) != 2 or not isinstance(ends[0], dict) or not isinstance(ends[1], dict):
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
    matches = [r for r in rules or [] if isinstance(r, dict) and r.get("state") == link.get("trainingState")]
    rule = matches[0] if len(matches) == 1 and link.get("trainingState") is not None else None
    accept = rule.get("acceptAllowed") if rule else None
    recovery = rule.get("recovery") if rule else None
    return dict(linkId=link.get("id"), active=_val(link.get("active")), trainingState=_val(link.get("trainingState")),
                acceptAllowed=_val(accept), recovery=_val(recovery))


def lane_table(link):
    rows = [dict(id=l.get("id"), width=_val(l.get("width")), status=_val(l.get("status")),
                 repairMapping=_val(l.get("repairMapping"))) for l in link.get("lanes") or []]
    widths_known = bool(rows) and all(_is_num(r["width"]) and r["width"] > 0 for r in rows)
    total = sum(r["width"] for r in rows) if widths_known else UNKNOWN
    ends = link.get("endpoints") or []
    declared = None
    if len(ends) == 2 and all(isinstance(e, dict) for e in ends):
        w0, w1 = ends[0].get("width"), ends[1].get("width")
        if _is_num(w0) and w0 > 0 and _is_num(w1) and w1 == w0:
            declared = w0
    if declared is None or total == UNKNOWN or any(r["status"] == UNKNOWN for r in rows):
        degraded = UNKNOWN
    else:
        degraded = total < declared or any(r["status"] != "ok" for r in rows)
    return dict(linkId=link.get("id"), rows=rows, totalWidth=total, degraded=degraded)


def compare_logs(left, right, snapshot=None, profile=None):
    # Duplicate IDs cannot be paired uniquely, and absent values cannot match.
    # Evidence recorded for another snapshot/profile is shown as 'stale', never as a current match.
    def stale(e):
        if snapshot is not None and "snapshot" in e and e["snapshot"] != snapshot:
            return True
        return profile is not None and "profile" in e and e["profile"] != profile

    def unversioned(e):
        return (snapshot is not None and "snapshot" not in e) or (profile is not None and "profile" not in e)

    def index(log):
        out = {}
        for entry in log or []:
            if not isinstance(entry, dict) or entry.get("id") is None:
                continue
            out.setdefault(entry["id"], []).append(entry)
        return out
    left_by, right_by = index(left), index(right)
    seen, rows = set(), []
    for e in left or []:
        if not isinstance(e, dict):
            continue
        matches = right_by.get(e.get("id"), [])
        o = matches[0] if len(matches) == 1 else None
        seen.add(e.get("id"))
        uncertain = e.get("id") is None or len(left_by.get(e.get("id"), [])) > 1 or len(matches) > 1
        uncertain |= o is not None and ("value" not in e or "value" not in o)
        is_stale = stale(e) or (o is not None and stale(o))
        unproven = o is not None and (unversioned(e) or unversioned(o))
        rows.append(dict(id=e.get("id"), left=e, right=o,
                         result=UNKNOWN if uncertain or (unproven and not is_stale) else "stale" if is_stale else
                         "missing-right" if o is None else
                         ("match" if type(e["value"]) is type(o["value"]) and e["value"] == o["value"] else "mismatch")))
    for e in right or []:
        if not isinstance(e, dict):
            continue
        if e.get("id") not in seen:
            rows.append(dict(id=e.get("id"), left=None, right=e,
                             result=UNKNOWN if e.get("id") is None or len(right_by.get(e.get("id"), [])) > 1 else
                             "stale" if stale(e) else "missing-left"))
    return rows


def judge_link(link, rules):
    """docs/53 9.2 Core judgement (chiplet_contract.evaluate_link) on the fixture's fields; absent facts stay unknown."""
    state = link_state(link, rules)
    ends = [dict(width=e.get("width"), creditUnit=e.get("creditUnit"), format=e.get("payloadFormat"))
            if isinstance(e, dict) else e for e in link.get("endpoints") or []]
    return chiplet_contract.evaluate_link(dict(endpoints=ends, training=rules, recovery=link.get("recovery"),
                                               linkActive=link.get("active"), acceptAllowed=state["acceptAllowed"]))


def build_view(data, snapshot, profile):
    if not snapshot or not profile:
        raise ValueError("snapshot and profile are required")
    rules = data.get("trainingRules") or []
    links = [dict(id=l.get("id"), contract=compare_endpoints(l), state=link_state(l, rules), lanes=lane_table(l),
                  judgement=judge_link(l, rules),
                  sourceAnchorRefs=l.get("sourceAnchorRefs") or [], rtlAnchorRefs=l.get("rtlAnchorRefs") or [])
             for l in data.get("links") or []]
    logs = data.get("logs") or {}
    plan = data.get("exploration")
    exploration = None
    if isinstance(plan, dict):
        contract = dict(profileId=profile, snapshotId=snapshot, links=plan.get("links", []))
        if "obligationRecords" in plan:
            from sael.analysis.chiplet_exploration_preview import preview_chiplet
            preview = preview_chiplet(contract, plan["obligationRecords"], snapshot=snapshot, profile=profile,
                                      obligation_links=plan.get("obligationLinks"), exclusions=plan.get("exclusions"))
            exploration = dict(preview["exploration"], registered=preview["registered"], mapping=preview["mapping"],
                               rejected=preview["rejected"], behaviorVerified=False)
        else:
            exploration = explore(contract, plan.get("obligations", []), plan.get("registrations"), plan.get("exclusions"))
    return dict(snapshot=snapshot, profile=profile, dies=data.get("dies") or [], links=links,
                logs=compare_logs(logs.get("left"), logs.get("right"), snapshot, profile), exploration=exploration)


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
