"""Strict evidence binding for docs/88 §7.1 candidate GoldSets and experiments.

Review and source records are supplied by the caller. This checks their declared
identity and contents, and does not authenticate reviewers or approve gold.
"""
import hashlib
import json

from model_loader import validate_ai_quality, check_gold_split, gold_context_leaks


def gold_digest(gold):
    body = {key: value for key, value in gold.items() if key != "digest"}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_gold_evidence(gold, *, snapshot_id, profile_id, sources, reviews):
    """Check a sealed GoldSet against original source bytes and independent reviews.

    sources maps refs to {snapshotId, profileId, text, contentDigest, origin}.
    reviews maps reviewer refs to {reviewerId, snapshotId, profileId, caseIds,
    sourceRefs, decision}. Unresolved evidence remains unknown.
    """
    validate_ai_quality(gold)
    if gold["kind"] != "GoldSet":
        raise ValueError("GoldSet required")
    errors, unknown = [], []
    if (gold["snapshotId"], gold["profileId"]) != (snapshot_id, profile_id):
        errors.append("snapshot or profile mismatch")
    if gold["digest"] != gold_digest(gold):
        errors.append("gold digest mismatch")
    for case in gold["cases"]:
        refs = set(case["sourceRefs"]) | {a["anchorRef"] for a in case["requiredAnchors"]}
        refs.update(ref for group in case["alternatives"] for ref in group)
        for ref in sorted(refs):
            source = sources.get(ref)
            if not isinstance(source, dict):
                unknown.append(case["id"] + ": source unavailable " + ref)
                continue
            if (source.get("snapshotId"), source.get("profileId")) != (snapshot_id, profile_id):
                errors.append(case["id"] + ": source version mismatch " + ref)
                continue
            if source.get("origin") != "source_document" or not isinstance(source.get("text"), str):
                unknown.append(case["id"] + ": original source unavailable " + ref)
                continue
            actual = "sha256:" + hashlib.sha256(source["text"].encode("utf-8")).hexdigest()
            if source.get("contentDigest") != actual:
                errors.append(case["id"] + ": source digest mismatch " + ref)
        approved = False
        for ref in gold["reviewerRefs"]:
            review = reviews.get(ref)
            if not isinstance(review, dict):
                continue
            if (review.get("reviewerId") != ref or ref == case["authorRef"]
                    or (review.get("snapshotId"), review.get("profileId")) != (snapshot_id, profile_id)):
                errors.append(case["id"] + ": reviewer identity or version mismatch " + ref)
                continue
            if (case["id"] in review.get("caseIds", [])
                    and set(case["sourceRefs"]) <= set(review.get("sourceRefs", []))
                    and review.get("decision") == "approved"):
                approved = True
        if not approved:
            unknown.append(case["id"] + ": independent source review unavailable")
    return dict(status="invalid" if errors else "unknown" if unknown else "ready",
                errors=sorted(set(errors)), unresolved=sorted(set(unknown)),
                disagreements=[dict(caseId=c["id"], records=c["disagreements"])
                               for c in gold["cases"] if c["disagreements"]])


def compare_experiment_inputs(runs, gold):
    """Require all A/B/C/D runs to use the same fixed inputs and trial settings.

    Each run is {experiment, inputDigest}; inputDigest identifies the common
    source/context input before baseline-specific processing.
    """
    try:
        validate_ai_quality(gold)
    except (ValueError, TypeError):
        return dict(status="unknown", reason="invalid gold")
    if gold.get("kind") != "GoldSet" or gold.get("digest") != gold_digest(gold):
        return dict(status="unknown", reason="gold digest mismatch")
    if not isinstance(runs, list) or len(runs) != 4:
        return dict(status="unknown", reason="A/B/C/D runs required")
    fields = ("goldDigest", "snapshotId", "profileId", "modelVersion", "templateDigest",
              "retrievalDigest", "policyDigest", "limits", "repeatCount", "seed", "temperature")
    seen, basis = set(), None
    for run in runs:
        if not isinstance(run, dict) or not run.get("inputDigest"):
            return dict(status="unknown", reason="input digest unavailable")
        experiment = run.get("experiment")
        try:
            validate_ai_quality(experiment)
        except (ValueError, TypeError):
            return dict(status="unknown", reason="invalid experiment")
        if (experiment.get("kind") != "Experiment" or experiment.get("goldDigest") != gold.get("digest")
                or experiment.get("snapshotId") != gold.get("snapshotId")
                or experiment.get("profileId") != gold.get("profileId")):
            return dict(status="unknown", reason="gold, snapshot or profile mismatch")
        kind = experiment["baselineKind"]
        if kind in seen:
            return dict(status="unknown", reason="duplicate baseline")
        seen.add(kind)
        current = json.dumps([run["inputDigest"]] + [experiment.get(f) for f in fields],
                             sort_keys=True, ensure_ascii=False, allow_nan=False)
        if basis is not None and current != basis:
            return dict(status="unknown", reason="experiment inputs or trial settings differ")
        basis = current
    return dict(status="comparable" if seen == set("ABCD") else "unknown")


def check_bound_split(development, evaluation):
    """Validate both sealed sets before checking target separation."""
    for gold in (development, evaluation):
        validate_ai_quality(gold)
        if gold.get("kind") != "GoldSet" or gold.get("digest") != gold_digest(gold):
            raise ValueError("gold digest mismatch")
    check_gold_split(development, evaluation)


def guarded_context(gold, context, *, purpose):
    """Reject gold leakage in generation and independent-refutation contexts."""
    if purpose not in ("generation", "refutation"):
        raise ValueError("unknown context purpose")
    validate_ai_quality(gold)
    if gold.get("kind") != "GoldSet" or gold.get("digest") != gold_digest(gold):
        raise ValueError("gold digest mismatch")
    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for key, item in value.items():
                yield from strings(key)
                yield from strings(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                yield from strings(item)
    leaks = gold_context_leaks(gold, list(strings(context)))
    if leaks:
        raise ValueError("gold content in " + purpose + " context")
    return context
