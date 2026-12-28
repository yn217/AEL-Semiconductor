"""Evaluate supplied mutation executions against a fixed reduction scope.

This module does not execute RTL or approve mutations. It checks the evidence
identities and keeps unreviewed, invalid and unexecuted cases visible.
"""
import hashlib
import json

from pattern_reduction import classify_mutation


def registered_plan_quality(model):
    """Project explicit current-profile links from the loaded project records.

    These are planned links, not executed coverage. Textual observables and
    conditions cannot establish structural mapping or partition completeness.
    """
    leaves = {r["id"]: r for r in model.by_kind.get("Requirement", [])
              if r.get("verificationScope") == "leaf" and r.get("lifecycle") != "deprecated"
              and model.profile in r.get("applicability", {}).get("profiles", [])}
    acceptance = {(rid, a["id"]) for rid, r in leaves.items() for a in r.get("acceptance", [])}
    obligations = {o["id"]: o for o in model.by_kind.get("VerificationObligation", [])
                   if o.get("profileId") == model.profile and o.get("lifecycle") != "deprecated"
                   and o.get("applicability") == "applicable" and o.get("viewpointVersion") == 1
                   and (o.get("requirementId"), o.get("acceptanceId")) in acceptance}
    linked = set()
    for pattern in model.by_kind.get("VerificationPattern", []):
        if (pattern.get("lifecycle") != "approved" or model.profile not in pattern.get("profiles", [])
                or model.reviews.get(pattern["id"], {}).get("decision") != "approved"):
            continue
        stimuli = {s["id"] for s in pattern.get("stimulus", [])}
        for checkpoint in pattern.get("expected", []):
            if (checkpoint.get("stimulusRef") in stimuli and checkpoint.get("timing")
                    and checkpoint.get("expected") and checkpoint.get("observables")):
                linked.update(set(checkpoint.get("obligationRefs", [])) & obligations.keys())
    requirements = {o.get("requirementId") for o in obligations.values()}
    refs = {a for rid in requirements for a in leaves.get(rid, {}).get("sourceAnchors", [])}
    anchors = {a["id"] for a in model.by_kind.get("Anchor", [])}
    resolved = refs & anchors
    return dict(profileId=model.profile, snapshotId=getattr(model, "snapshot_id", None),
                obligationMappingRate=len(linked) / len(obligations) if obligations else None,
                evidenceResolutionRate=len(resolved) / len(refs) if refs else None,
                conditionSplitRate=None, observationMappingRate=None, falseAlarmRate=None,
                mutationScore=None, executionCost=None, combinedScore=None,
                planned=dict(obligations=len(obligations), linked=len(linked),
                             unlinked=sorted(obligations.keys() - linked),
                             sourceRefs=len(refs), unresolvedSourceRefs=sorted(refs - resolved)),
                note="Explicit approved pattern links only; execution and detection are unmeasured.")


def pattern_set_digest(ids):
    raw = json.dumps(sorted(set(ids)), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def evaluate_detection(cases, *, scope_digest, snapshot_id, profile_id, before_ids, after_ids):
    """Compare paired control/mutant runs for each reviewed mutation.

    Each execution names its artifact, scope, condition digest and pattern-set
    digest. The condition digest describes the common test conditions, excluding
    the pattern selection being compared. Review is a separate supplied record.
    """
    reasons, rows, seen = [], [], set()
    if not isinstance(cases, list) or not cases or not all((scope_digest, snapshot_id, profile_id)):
        return dict(cases=[], scores={}, regressions=[], complete=False,
                    reasons=["mutation manifest or scope unresolved"])
    expected_sets = dict(before=pattern_set_digest(before_ids), after=pattern_set_digest(after_ids))
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]:
            reasons.append("mutation id unresolved")
            continue
        mid = case["id"]
        if mid in seen:
            reasons.append("duplicate mutation: " + mid)
            continue
        seen.add(mid)
        review = case.get("review") or {}
        reviewed = (isinstance(review, dict) and review.get("decision") == "approved"
                    and bool(review.get("reviewRef")) and bool(review.get("reviewerId"))
                    and bool(case.get("authorId")) and review["reviewerId"] != case["authorId"])
        validity = review.get("validity") if reviewed else None
        row = dict(id=mid, kind=case.get("mutationKind"), before="unknown", after="unknown",
                   validity=validity or "unresolved")
        rows.append(row)
        if (case.get("scopeDigest") != scope_digest or case.get("snapshotId") != snapshot_id
                or case.get("profileId") != profile_id or row["kind"] not in ("rtl", "spec")
                or not case.get("baselineDigest") or not case.get("mutatedArtifactDigest")
                or case["baselineDigest"] == case["mutatedArtifactDigest"]
                or not case.get("locationRef") or not isinstance(case.get("expectedDetectionRefs"), list)
                or not case["expectedDetectionRefs"]
                or not all(isinstance(ref, str) and ref for ref in case["expectedDetectionRefs"])):
            reasons.append(mid + ": mutation identity or scope unresolved")
            continue
        if validity == "equivalent":
            row.update(before="equivalent_candidate", after="equivalent_candidate")
            continue
        if validity == "invalid":
            row.update(before="invalid", after="invalid")
            continue
        if validity != "valid":
            reasons.append(mid + ": independent review required")
            continue
        condition = None
        for side in ("before", "after"):
            pair = case.get(side) or {}
            if not isinstance(pair, dict):
                reasons.append(mid + ": invalid execution")
                continue
            control, mutant = pair.get("control") or {}, pair.get("mutant") or {}
            if not all(isinstance(r, dict) for r in (control, mutant)):
                reasons.append(mid + ": invalid execution")
                continue
            runs = (control, mutant)
            valid = (all(r.get("scopeDigest") == scope_digest and r.get("snapshotId") == snapshot_id
                         and r.get("profileId") == profile_id and r.get("runRef")
                         and r.get("patternSetDigest") == expected_sets[side]
                         and r.get("conditionDigest") for r in runs)
                     and control.get("artifactDigest") == case["baselineDigest"]
                     and mutant.get("artifactDigest") == case["mutatedArtifactDigest"]
                     and control.get("runRef") != mutant.get("runRef")
                     and control.get("conditionDigest") == mutant.get("conditionDigest"))
            if valid:
                current = control["conditionDigest"]
                if condition is not None and condition != current:
                    valid = False
                condition = current
            if not valid:
                reasons.append(mid + ": " + side + " execution identity unresolved")
                continue
            row[side] = str(classify_mutation(case, control, mutant,
                                              compiled=mutant.get("compiled") is True))
        if row["before"] not in ("killed", "survived") or row["after"] not in ("killed", "survived"):
            reasons.append(mid + ": execution unresolved or invalid")
    regressions = sorted(r["id"] for r in rows if r["before"] == "killed" and r["after"] != "killed")
    reasons += [mid + ": detection regression" for mid in regressions]
    scores = {}
    for kind in ("rtl", "spec"):
        group = [r for r in rows if r["kind"] == kind]
        eligible = [r for r in group if r["validity"] == "valid"]
        unresolved = [r["id"] for r in group if r["validity"] not in ("valid", "equivalent", "invalid")
                      or (r["validity"] == "valid" and
                          (r["before"] not in ("killed", "survived") or r["after"] not in ("killed", "survived")))]
        scores[kind] = dict(denominator=len(eligible), unresolved=unresolved)
        for side in ("before", "after"):
            killed = sum(r[side] == "killed" for r in eligible)
            scores[kind][side] = dict(killed=killed, score=killed / len(eligible)
                                      if eligible and not unresolved else None)
    return dict(cases=rows, scores=scores, regressions=regressions, complete=not reasons,
                reasons=sorted(set(reasons)))
