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
        threshold = member.get('atLeast', 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 0 or type(threshold) is not int or threshold < 1:
            return "unknown"
        return "hit" if count >= threshold else "below_threshold"
    return {"not_collected": "unmeasured", "unsupported": "unmeasured"}.get(member.get("status"), "unknown")


def _obligations(member):
    return tuple(sorted(member.get("obligationRefs") or ()))


def _side_summary(side):
    normal = [m for m in side["members"] if m.get("kind", "normal") == "normal"]
    states = [_state(m) for m in normal]
    complete = side.get("inventoryComplete") is True
    known_all = bool(normal) and all(s in ("hit", "below_threshold") for s in states)
    covered = states.count("hit")
    return dict(denominator=len(normal) if complete else None, observedMembers=len(normal), covered=covered,
                belowThreshold=states.count("below_threshold"),
                unmeasured=states.count("unmeasured"), unknown=states.count("unknown"),
                excluded=len(side["members"]) - len(normal), inventoryComplete=complete,
                referenceRate=round(100 * covered / len(normal), 2) if complete and known_all else None)


def compare(baseline, candidate):
    for side in (baseline, candidate):
        if any(m.get("kind") not in ("normal", "ignore", "illegal", "not_applicable") for m in side["members"]):
            raise ValueError("coverage member kind must be explicit")
    """Return separate counts for added/removed/excluded/modified/unmeasured and hit transitions."""
    mismatched = [k for k in SCOPE_KEYS
                  if baseline.get("scope", {}).get(k) != candidate.get("scope", {}).get(k)]
    missing_scope = [k for k in SCOPE_KEYS if not baseline.get('scope', {}).get(k)
                     or not candidate.get('scope', {}).get(k)]
    old = {m["id"]: m for m in baseline["members"]}
    new = {m["id"]: m for m in candidate["members"]}
    if len(old) != len(baseline['members']) or len(new) != len(candidate['members']):
        raise ValueError('duplicate coverage member id')
    added, removed, modified, newly_excluded, newly_included = [], [], [], [], []
    unobserved_baseline, unobserved_candidate, unresolved_definition = [], [], []
    common, unmeasured, unknown = [], [], []
    for mid in sorted(old.keys() | new.keys()):
        o, n = old.get(mid), new.get(mid)
        if o is None:
            (added if baseline.get('inventoryComplete') is True else unobserved_baseline).append(mid)
        elif n is None:
            (removed if candidate.get('inventoryComplete') is True else unobserved_candidate).append(mid)
        elif not o.get('definitionDigest') or not n.get('definitionDigest'):
            unresolved_definition.append(mid)
        elif (o.get("definitionDigest") != n.get("definitionDigest") or o.get("atLeast", 1) != n.get("atLeast", 1)
              or _obligations(o) != _obligations(n)):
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
    comparable = not mismatched and not missing_scope
    for mid in common if comparable else ():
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
    reasons = [f"scope_mismatch:{k}" for k in mismatched]
    reasons += [f'scope_missing:{k}' for k in missing_scope]
    if unresolved_definition:
        reasons.append('definition_identity_unknown')
    both_complete = baseline.get("inventoryComplete") is True and candidate.get("inventoryComplete") is True
    if not both_complete:
        reasons.append("inventory_incomplete")
    if known < len(common):
        reasons.append("common_set_not_fully_measured")
    if not common:
        reasons.append("common_set_empty")
    rate_delta = None
    if comparable and both_complete and common and not unresolved_definition and known == len(common):
        covered_old = len(transitions["retained_hit"]) + len(transitions["lost_hit"])
        covered_new = len(transitions["retained_hit"]) + len(transitions["gained_hit"])
        rate_delta = round(100 * (covered_new - covered_old) / len(common), 2)
    base, cand = _side_summary(baseline), _side_summary(candidate)
    old_normal = {k for k, v in old.items() if v.get("kind", "normal") == "normal"}
    new_normal = {k for k, v in new.items() if v.get("kind", "normal") == "normal"}
    denominator_changed = None
    if both_complete:
        if old_normal != new_normal or any(k in old_normal & new_normal for k in modified):
            denominator_changed = True
        elif not unresolved_definition:
            denominator_changed = False
    return dict(
        baseline=base, candidate=cand,
        denominatorChanged=denominator_changed,
        comparable=comparable,
        common=dict(eligible=len(common) if comparable else 0, known=known, unmeasured=sorted(unmeasured), unknown=sorted(unknown),
                    hitTransitions={k: sorted(v) for k, v in transitions.items()}, rateDelta=rate_delta),
        outsideCommon=dict(added=added, removed=removed, modified=modified,
                           newlyExcluded=newly_excluded, newlyIncluded=newly_included,
                           unobservedBaseline=unobserved_baseline, unobservedCandidate=unobserved_candidate,
                           unresolvedDefinition=unresolved_definition),
        blockedReasons=reasons,
        status="eligible_scoped" if rate_delta is not None else "partial" if comparable and known else "needs_review")
