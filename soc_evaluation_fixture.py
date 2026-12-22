"""Fault injection contract for the SoC evaluation fixture (docs/99 section 8.3).

Pure in-memory logic. Artifacts are {artifactRef: text}. Patches are
{"find": str, "replace": str} and must match exactly once. No priorities or
rules beyond the spec are inferred; insufficient evidence yields "unknown".
"""
import copy
import hashlib

MUTATION_FIELDS = ("id", "baseDigest", "targetArtifactRef", "patchRef",
                   "expectedFindingRefs", "negativeControlRef")
CATEGORIES = ("width_mismatch", "reset_order", "credit_leak",
              "same_id_ordering", "spec_expectation_missing", "stale_evidence")
STATIC = "static_spec"
RUNTIME = "runtime_fail"
FINDING_KINDS = (STATIC, RUNTIME)


def digest(text):
    data = text.encode("utf8") if isinstance(text, str) else bytes(text)
    return "sha256:" + hashlib.sha256(data).hexdigest()


def freeze_baseline(artifacts):
    per = {ref: digest(text) for ref, text in sorted(artifacts.items())}
    combined = digest("\n".join(f"{r}={d}" for r, d in per.items()))
    return {"artifactDigests": per, "baselineDigest": combined}


def validate_mutation(mutation, baseline):
    """Return a list of error codes; empty means valid."""
    if not isinstance(mutation, dict):
        return ["not_object"]
    errors = [f"missing:{f}" for f in MUTATION_FIELDS if mutation.get(f) in (None, "", [])]
    if errors:
        return errors
    for f in ("id", "baseDigest", "targetArtifactRef", "patchRef", "negativeControlRef"):
        if not isinstance(mutation[f], str):
            errors.append(f"not_single_value:{f}")
    refs = mutation["expectedFindingRefs"]
    if not isinstance(refs, list) or not all(isinstance(r, str) and r for r in refs):
        errors.append("bad:expectedFindingRefs")
    if "category" in mutation and mutation["category"] not in CATEGORIES:
        errors.append("unknown_category")
    if errors:
        return errors
    known = baseline["artifactDigests"].get(mutation["targetArtifactRef"])
    if known is None:
        errors.append("target_not_in_baseline")
    elif mutation["baseDigest"] != known:
        errors.append("base_digest_mismatch")
    return errors


def apply_mutation(artifacts, baseline, mutation, patches):
    """Apply exactly one mutation to a copy; the input artifacts are untouched."""
    if isinstance(mutation, (list, tuple)):
        raise ValueError("multiple_mutations_not_allowed")
    errors = validate_mutation(mutation, baseline)
    if errors:
        raise ValueError(",".join(errors))
    target = mutation["targetArtifactRef"]
    if digest(artifacts.get(target, "")) != mutation["baseDigest"]:
        raise ValueError("artifact_differs_from_baseline")
    patch = patches.get(mutation["patchRef"])
    if not isinstance(patch, dict) or not patch.get("find"):
        raise ValueError("patch_missing")
    text = artifacts[target]
    if text.count(patch["find"]) != 1:
        raise ValueError("patch_not_unique_match")
    mutated = copy.copy(artifacts)
    mutated[target] = text.replace(patch["find"], patch.get("replace", ""), 1)
    return mutated


def _refs(findings, kind=None):
    return {f["ref"] for f in findings if kind is None or f.get("kind") == kind}


def _brief(f):
    return {"ref": f["ref"], "kind": f["kind"], "location": f.get("location")}


def evaluate_detection(mutation, mutated_findings, control_findings):
    """Compare findings of the mutated run with the negative control run.

    None means the run was not executed: "unknown", never detected or clean.
    Static specification findings and runtime FAILs are kept separate.
    """
    mid = mutation["id"]
    if mutated_findings is None or control_findings is None:
        return {"mutationId": mid, "status": "unknown", "reason": "not_run",
                "missingExpected": list(mutation["expectedFindingRefs"])}
    for f in list(mutated_findings) + list(control_findings):
        if f.get("kind") not in FINDING_KINDS or not f.get("ref"):
            return {"mutationId": mid, "status": "unknown", "reason": "finding_kind_undefined",
                    "missingExpected": list(mutation["expectedFindingRefs"])}
    expected = mutation["expectedFindingRefs"]
    found = _refs(mutated_findings)
    missing = [r for r in expected if r not in found]
    return {
        "mutationId": mid,
        "status": "missed" if missing else "detected",
        "detections": [_brief(f) for f in mutated_findings if f["ref"] in expected],
        "staticFindings": sorted(_refs(mutated_findings, STATIC)),
        "runtimeFailures": sorted(_refs(mutated_findings, RUNTIME)),
        "missingExpected": missing,
        "falsePositives": [_brief(f) for f in control_findings],
        "negativeControlClean": not control_findings,
    }


def category_coverage(mutations):
    present = {m.get("category") for m in mutations}
    return {"covered": [c for c in CATEGORIES if c in present],
            "missing": [c for c in CATEGORIES if c not in present]}
