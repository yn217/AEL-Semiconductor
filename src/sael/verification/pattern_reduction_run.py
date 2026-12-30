"""Persisted pattern-reduction candidate run with its evidence mapping (REM-043).

Runs the finite-set references in pattern_reduction and gap_refutation over a caller-supplied job,
saves the result as a digest-protected JSON record, and never modifies the pattern store.
No external solver or independent oracle is involved; results stay candidates.
"""

import hashlib
import json
import os
import re
import sys
import tempfile
from itertools import combinations

from sael.verification.pattern_detection_evidence import evaluate_detection
from gap_refutation import ENGINE_VERSION as REFUTATION_ENGINE_VERSION, refute
from pattern_reduction import (COMBINE_GUARD_FIELDS, build_merge_proposal, classify_stimulus, compare_pattern_signatures,
                               greedy_reduce, reduction_diff, reduction_gate, scope_mismatch, unresolved_refutation_keys,
                               valid_covers, quality_metrics)

RUN_SCHEMA = "pattern-reduction-run-0.1"
PATTERN_REDUCTION_VERSION = "pattern-reduction-0.1"
LIMITATIONS = ["no_external_solver", "no_independent_oracle", "plan_only", "store_not_modified"]
REPRODUCE = "python -m unittest discover -s tests/unit -p test_pattern_reduction_run.py"
RERUN = "python -m pattern_reduction_run rerun <record.json>"
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _refutation_summary(refutations):
    return [dict(obligationRef=r["obligationRef"], verdict=r["verdict"], witnessCount=len(r["witnesses"]),
                 queueCount=len(r["queue"]), limitations=r["limitations"], solverStatus=r["solverStatus"],
                 witnesses=r["witnesses"], queue=r["queue"], scope=r.get("scope"),
                 checkpointReview=r.get("checkpointReview", [])) for r in refutations]


def _pairwise_relations(patterns, universe, comparison_scope=None):
    out = []
    for a, b in combinations(sorted(patterns, key=lambda p: p["id"]), 2):
        mapping = classify_stimulus(valid_covers(a), valid_covers(b), legal=set(universe))
        # Obligation IDs are not stimulus values. Keep the two relations separate.
        rel = classify_stimulus(a.get('stimulusSet'), b.get('stimulusSet'))
        comparison = dict(comparison_scope or {}, leftRef=a['id'], rightRef=b['id'])
        signature = compare_pattern_signatures(a, b, comparison)
        out.append(dict(left=a["id"], right=b["id"], result=rel["result"],
                        relationBasis="declared_stimulus_set", obligationMappingRelation=mapping,
                        stimulusRelation=rel, patternComparison=signature))
    return out


def evaluate(job):
    """Return the run record for `job`; raises ValueError only for an invalid runId."""
    run_id = job.get("runId")
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.match(run_id):
        raise ValueError("runId must be 1-64 characters of [A-Za-z0-9_-]")
    scope = job.get("scopeDigest")
    base = dict(schema=RUN_SCHEMA, runId=run_id, scopeDigest=scope, inputDigest=_sha(job), input=job,
                snapshotId=job.get("snapshotId"), profileId=job.get("profileId"),
                engineVersions=dict(patternReduction=PATTERN_REDUCTION_VERSION,
                                    gapRefutation=REFUTATION_ENGINE_VERSION),
                limitations=list(LIMITATIONS), reproduce=REPRODUCE, rerun=RERUN)

    def unknown(reason, **extra):
        return dict(base, status="unknown", reason=reason, **extra)

    if not isinstance(scope, str) or not scope:
        return unknown("scopeDigest unresolved")
    if job.get('comparisonScope') is not None and not isinstance(job['comparisonScope'], dict):
        return unknown('comparisonScope unresolved')
    patterns = job.get("patterns") or []
    ids = [p.get("id") for p in patterns]
    if not patterns or None in ids or len(set(ids)) != len(ids):
        return unknown("pattern ids missing or duplicated")
    try:
        if any(item["obligation"].get("scopeDigest", scope) != scope for item in job.get("refutations", [])):
            return unknown("refutation scope differs")
        refutations = [refute(item["obligation"], item.get("checkpoints", [])) for item in job.get("refutations", [])]
    except (KeyError, TypeError) as e:
        return unknown("refutation input unresolved: %s" % e)
    universe = job.get("universe") or []
    mandatory = job.get("mandatory") or []
    try:
        reduction = greedy_reduce(universe, patterns, mandatory)
    except ValueError as e:
        return unknown(str(e), refutations=_refutation_summary(refutations))

    selected = reduction["selected"]
    removed = sorted(set(ids) - set(selected))
    proposal = build_merge_proposal(run_id + ":merge", removed, selected, patterns, scope, refutations)
    mutation = job.get("mutation")
    detection = None
    if isinstance(mutation, dict) and "cases" in mutation:
        detection = evaluate_detection(mutation["cases"], scope_digest=scope, snapshot_id=job.get("snapshotId"),
                                       profile_id=job.get("profileId"), before_ids=ids, after_ids=selected)
        before = {r["id"]: r["before"] for r in detection["cases"] if r["validity"] == "valid"}
        after = {r["id"]: r["after"] for r in detection["cases"] if r["validity"] == "valid"}
    else:
        before = (mutation or {}).get("before") or {}
        after = (mutation or {}).get("after") or {}
    gate = reduction_gate(proposal, before, after, refutations)
    reasons = list(gate["reasons"])
    if detection is not None:
        reasons.extend(detection["reasons"])
    if mutation is None:
        reasons.append("mutation evidence not provided")
    reasons += ["refutation unresolved: " + k for k in sorted(unresolved_refutation_keys(refutations))]
    comparison = job.get("comparisonScope")
    if comparison is not None:
        reasons += ["scope differs: %s (%s)" % (p["id"], ", ".join(mismatch))
                    for p in patterns if (mismatch := scope_mismatch(comparison, dict(p, **p.get("scope", {}))))]
    reasons += ["%s unresolved: %s" % (p["id"], ", ".join(f for f in COMBINE_GUARD_FIELDS if not p.get(f)))
                for p in patterns if any(not p.get(f) for f in COMBINE_GUARD_FIELDS)]
    diff = reduction_diff(universe, ids, selected, patterns, mandatory)
    if diff["unsatisfiedAfter"]:
        reasons.append("obligations unsatisfied after reduction: " + ", ".join(diff["unsatisfiedAfter"]))
    reasons = sorted(set(reasons))
    supplied_quality = job.get("qualityEvidence")
    quality_bound = (isinstance(supplied_quality, dict) and
                     all(job.get(k) and supplied_quality.get(k) == job[k]
                         for k in ("snapshotId", "profileId", "scopeDigest")) and
                     isinstance(supplied_quality.get("counts"), dict))
    quality = quality_metrics(universe, [p for p in patterns if p["id"] in selected],
                              quality_counts=supplied_quality["counts"] if quality_bound else None)
    quality["suppliedEvidenceStatus"] = "bound" if quality_bound else "unknown"
    return dict(base, status="ok", selected=selected, removedPatterns=removed, mandatory=sorted(mandatory),
                pairwiseRelations=_pairwise_relations(patterns, universe, job.get("comparisonScope")),
                refutations=_refutation_summary(refutations), obligationMappings=proposal["obligationMappings"],
                proposal=proposal, reductionDiff=diff, detectionEvidence=detection,
                quality=quality,
                gate=dict(approvable=not reasons, reasons=reasons),
                approvable=not reasons and proposal["approvable"])


def save_run(record, run_dir):
    """Write a new record; an existing run is never overwritten."""
    run_id = record.get("runId")
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("invalid runId")
    os.makedirs(run_dir, exist_ok=True)
    body = {k: v for k, v in record.items() if k != "recordDigest"}
    stored = dict(body, recordDigest=_sha(body))
    payload = json.dumps(stored, ensure_ascii=False, indent=2, sort_keys=True)
    path = os.path.join(run_dir, run_id + ".json")
    # Publish a complete file without replacing a concurrent writer's record.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=run_dir, delete=False) as f:
        tmp = f.name
        try:
            f.write(payload)
        except BaseException:
            f.close()
            os.unlink(tmp)
            raise
    try:
        os.link(tmp, path)
    finally:
        os.unlink(tmp)
    return path


def load_run(path):
    with open(path, encoding="utf-8") as f:
        record = json.load(f)
    body = {k: v for k, v in record.items() if k != "recordDigest"}
    if record.get("recordDigest") != _sha(body):
        raise ValueError("record digest mismatch: " + path)
    return record


def rerun_matches(path):
    """Re-evaluate the stored input and report whether the saved result is reproduced."""
    stored = load_run(path)
    body = {k: v for k, v in stored.items() if k != "recordDigest"}
    fresh = json.loads(json.dumps(evaluate(stored["input"]), ensure_ascii=False))
    return fresh == json.loads(json.dumps(body, ensure_ascii=False))


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or args[0] != "rerun":
        print("usage: python -m pattern_reduction_run rerun <record.json>", file=sys.stderr)
        return 2
    try:
        matched = rerun_matches(args[1])
    except (OSError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print("reproduced" if matched else "not reproduced")
    return 0 if matched else 1


if __name__ == "__main__":
    raise SystemExit(main())
