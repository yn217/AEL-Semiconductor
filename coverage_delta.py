"""Coverage delta between two versions with explicit denominator accounting.

EXT-134 candidate (docs/coverage-delta-analysis-contract.md, sections 6/8). Pure and
additive: no schema/API change, no measurement migration, no approval.

Side = {scope: {...}, inventoryComplete: bool, members: [Member]}
Member = {id, definitionDigest, kind: normal|ignore|illegal, atLeast, status, hitCount}
Matching is stable-ID + identical definitionDigest only; other pairs are never
compared by hit counts.
"""

SCOPE_KEYS = ("profile", "instance", "toolVersion", "runPlan")


def _state(member):
    if member.get("status") == "measured":
        count = member.get("hitCount")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            return "unknown"
        return "hit" if count >= member.get("atLeast", 1) else "below_threshold"
    return {"not_collected": "unmeasured", "unsupported": "unmeasured"}.get(member.get("status"), "unknown")


def _side_summary(side):
    normal = [m for m in side["members"] if m.get("kind", "normal") == "normal"]
    states = [_state(m) for m in normal]
    complete = bool(side.get("inventoryComplete"))
    known_all = bool(normal) and all(s in ("hit", "below_threshold") for s in states)
    covered = states.count("hit")
    return dict(denominator=len(normal), covered=covered, belowThreshold=states.count("below_threshold"),
                unmeasured=states.count("unmeasured"), unknown=states.count("unknown"),
                excluded=len(side["members"]) - len(normal), inventoryComplete=complete,
                referenceRate=round(100 * covered / len(normal), 2) if complete and known_all else None)


def compare(baseline, candidate):
    """Return separate counts for added/removed/excluded/modified/unmeasured and hit transitions."""
    mismatched = [k for k in SCOPE_KEYS
                  if baseline.get("scope", {}).get(k) != candidate.get("scope", {}).get(k)]
    old = {m["id"]: m for m in baseline["members"]}
    new = {m["id"]: m for m in candidate["members"]}
    added, removed, modified, newly_excluded, newly_included = [], [], [], [], []
    common, unmeasured, unknown = [], [], []
    for mid in sorted(old.keys() | new.keys()):
        o, n = old.get(mid), new.get(mid)
        if o is None:
            added.append(mid)
        elif n is None:
            removed.append(mid)
        elif o.get("definitionDigest") != n.get("definitionDigest") or o.get("atLeast", 1) != n.get("atLeast", 1):
            modified.append(mid)
        else:
            ok, nk = o.get("kind", "normal"), n.get("kind", "normal")
            if ok == "normal" and nk != "normal":
                newly_excluded.append(mid)
            elif ok != "normal" and nk == "normal":
                newly_included.append(mid)
            elif ok == "normal":
                common.append(mid)
    transitions = dict(retained_hit=[], lost_hit=[], gained_hit=[], retained_zero_or_below_threshold=[])
    for mid in common:
        so, sn = _state(old[mid]), _state(new[mid])
        if so == "unmeasured" or sn == "unmeasured":
            unmeasured.append(mid)
        elif so == "unknown" or sn == "unknown":
            unknown.append(mid)
        else:
            a, b = so == "hit", sn == "hit"
            key = ("retained_hit" if a and b else "lost_hit" if a else "gained_hit" if b
                   else "retained_zero_or_below_threshold")
            transitions[key].append(mid)
    known = sum(len(v) for v in transitions.values())
    comparable = not mismatched
    reasons = [f"scope_mismatch:{k}" for k in mismatched]
    both_complete = bool(baseline.get("inventoryComplete")) and bool(candidate.get("inventoryComplete"))
    if not both_complete:
        reasons.append("inventory_incomplete")
    if known < len(common):
        reasons.append("common_set_not_fully_measured")
    if not common:
        reasons.append("common_set_empty")
    rate_delta = None
    if comparable and both_complete and common and known == len(common):
        covered_old = len(transitions["retained_hit"]) + len(transitions["lost_hit"])
        covered_new = len(transitions["retained_hit"]) + len(transitions["gained_hit"])
        rate_delta = round(100 * (covered_new - covered_old) / len(common), 2)
    base, cand = _side_summary(baseline), _side_summary(candidate)
    return dict(
        baseline=base, candidate=cand,
        denominatorChanged=base["denominator"] != cand["denominator"],
        comparable=comparable,
        common=dict(eligible=len(common), known=known, unmeasured=sorted(unmeasured), unknown=sorted(unknown),
                    hitTransitions={k: sorted(v) for k, v in transitions.items()}, rateDelta=rate_delta),
        outsideCommon=dict(added=added, removed=removed, modified=modified,
                           newlyExcluded=newly_excluded, newlyIncluded=newly_included),
        blockedReasons=reasons,
        status="eligible_scoped" if rate_delta is not None else "partial" if comparable and known else "needs_review")
