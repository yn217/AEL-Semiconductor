"""Compare local RTL observations with scoped, approved specification constraints.

The Boolean subset is deliberately bounded. A match for a necessary condition
establishes only that constraint for this assignment, not protocol correctness.
"""
from itertools import product

from . import rtl_intent_extraction as rtl


def compare_candidate(candidate, spec, snapshot_id, profile_id):
    result = dict(result="unknown", evidenceRefs=[], requirementRefs=[], constraints=[],
                  classificationCandidates=[], classification=None, specChange=None,
                  adoption="separate design_proposal (79); not performed", reasons=[])
    if (not isinstance(candidate, dict) or not snapshot_id or not profile_id
            or (candidate.get("snapshotId"), candidate.get("profileId")) != (snapshot_id, profile_id)):
        result["reasons"].append("candidate snapshot or profile missing or mismatched")
        return result
    if spec is None:
        result.update(result="incomplete_search")
        result["reasons"].append("specification search evidence unavailable")
        return result
    if (not isinstance(spec, dict) or spec.get("approved") is not True
            or not spec.get("evidenceRef") or not snapshot_id or not profile_id
            or spec.get("snapshotId") != snapshot_id or spec.get("profileId") != profile_id):
        result["reasons"].append("approved, current specification evidence required")
        return result
    expectations = spec.get("expectations")
    if not isinstance(expectations, list):
        result["reasons"].append("structured expectations required")
        return result
    writes = set(candidate.get("writeRefs", ())) | set(candidate.get("effectRefs", ()))
    same_signal = [e for e in expectations if isinstance(e, dict) and e.get("signal") in writes]
    if not candidate.get("instanceRef") and any(e.get("instanceRef") for e in same_signal):
        result["reasons"].append("instance scope unresolved")
        return result
    relevant = [e for e in same_signal if not e.get("instanceRef") or e["instanceRef"] == candidate.get("instanceRef")]
    if not relevant:
        result.update(result="no_spec_found" if spec.get("searchComplete") is True else "incomplete_search")
        return result
    outcomes = []
    for item in relevant:
        kind = item.get("kind")
        assessment = dict(id=item.get("id"), evidenceRef=item.get("evidenceRef"), kind=kind,
                          outcome="unknown", reason=None, counterexample=None)
        result["constraints"].append(assessment)
        if not (item.get("id") and item.get("evidenceRef") and item.get("approved", True) is True and
                item.get("snapshotId", snapshot_id) == snapshot_id and item.get("profileId", profile_id) == profile_id and
                kind in ("necessary_guard", "guard_equivalent", "assignment_value")):
            outcomes.append("unknown")
            assessment["reason"] = "current approved structured evidence required"
            continue
        result["evidenceRefs"].append(item["evidenceRef"])
        value = candidate.get("assignedValue")
        guard = candidate.get("composedGuard", {}).get("text")
        expected = item.get("expression")
        when = item.get("when", "1")
        signals = item.get("booleanSignals")
        expressions = (guard, expected) if kind == "guard_equivalent" else (value, guard, expected, when)
        if not (all(isinstance(x, str) and x for x in expressions)
                and isinstance(signals, list) and all(isinstance(x, str) for x in signals)):
            outcomes.append("unknown")
            assessment["reason"] = "Boolean expressions or signal declarations missing"
            continue
        names = [rtl.free_names(x) for x in expressions]
        if any(n is None for n in names):
            outcomes.append("unknown")
            assessment["reason"] = "expression outside supported Boolean subset"
            continue
        variables = sorted(set().union(*names))
        if len(variables) > rtl.MAX_TRUTH_TABLE_SIGNALS or set(variables) - set(signals):
            outcomes.append("unknown")
            assessment["reason"] = "signal bound exceeded or undeclared signal"
            continue
        asserted, violation, unsupported = False, False, False
        for bits in product((0, 1), repeat=len(variables)):
            env = dict(zip(variables, bits))
            values = [rtl.evaluate(x, env, strict_bool=True) for x in expressions]
            if any(x is None for x in values):
                unsupported = True
                break
            if kind == "guard_equivalent":
                g, e = values
                asserted = True
                if bool(g) != bool(e):
                    violation = True
                    assessment["counterexample"] = dict(signals=env, guard=g, expected=e)
                    break
                continue
            v, g, e, condition = values
            if kind == "assignment_value" and g and condition:
                asserted = True
                if bool(v) != bool(e):
                    violation = True
                    assessment["counterexample"] = dict(signals=env, guard=g, actual=v, expected=e, when=condition)
                    break
            elif kind == "necessary_guard" and v and g and condition:
                asserted = True
                if not e:
                    violation = True
                    assessment["counterexample"] = dict(signals=env, guard=g, actual=v, expected=e, when=condition)
                    break
        outcome = "unknown" if unsupported or not asserted else "different" if violation else "same"
        assessment["outcome"] = outcome
        if outcome == "unknown":
            assessment["reason"] = "expression unsupported or no applicable assignment"
        outcomes.append(outcome)
        if outcome == "same":
            result["requirementRefs"].append(item["id"])
    if "different" in outcomes:
        result.update(result="diff_candidate", classificationCandidates=list(rtl.DIFF_CLASSIFICATION_CANDIDATES))
    elif outcomes and all(o == "same" for o in outcomes):
        result["result"] = "matches_candidate"
    else:
        result["reasons"].append("constraint not established for this local assignment")
    return result
