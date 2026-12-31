"""SEC-016 candidate: independent analysis pass planning, input isolation, result sets.

Candidate only. Independence is recorded per axis; nothing here proves statistical
or cognitive independence, and absence of new findings never proves completeness.
"""
from dataclasses import dataclass, field, replace
from hashlib import sha256
import json
import os

MODES = frozenset({"INDEPENDENT_EXTRACTION", "PERSPECTIVE_EXTRACTION", "ALTERNATIVE_DECOMPOSITION",
                   "NEGATIVE_REVIEW", "DIFFERENTIAL_REVIEW", "ADVERSARIAL_REVIEW"})
REFERENCES_PRIOR = frozenset({"DIFFERENTIAL_REVIEW", "ADVERSARIAL_REVIEW"})
STATES = frozenset({"PLANNED", "RUNNING", "INTERRUPTED", "COMPLETED", "QUARANTINED", "STALE"})
ALLOWED_KINDS = frozenset({"source", "term", "related_source", "perspective", "contract", "budget"})
FORBIDDEN_KINDS = frozenset({"prior_requirement", "judgment", "diagnostic", "extraction_count",
                             "review_comment", "prior_answer", "prior_summary"})
SECRET_KEYS = frozenset({"password", "secret", "token", "api_key", "credential", "credentials"})
UNKNOWN = "UNKNOWN"


class IsolationError(ValueError):
    pass


def _digest(obj):
    return "sha256-" + sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def build_package(items, *, allowed_files=()):
    """Build an input package; items are dicts with 'kind'. Returns package with digest and manifest.

    Source items are kept even when their text looks like a requirement: only items of
    prior-result kinds are rejected, never original-source content.
    """
    violations = []
    kept = []
    for i, it in enumerate(items):
        kind = it.get("kind")
        if kind in FORBIDDEN_KINDS or kind not in ALLOWED_KINDS:
            violations.append({"index": i, "kind": kind, "reason": "prior-result or unknown kind"})
            continue
        pending, secret, visited = [it], False, set()
        while pending:
            value = pending.pop()
            if isinstance(value, (dict, list)):
                if id(value) in visited:
                    continue
                visited.add(id(value))
            if isinstance(value, dict):
                if SECRET_KEYS & {str(k).lower() for k in value}:
                    secret = True
                    break
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
        if secret:
            violations.append({"index": i, "kind": kind, "reason": "secret-bearing field"})
            continue
        kept.append(it)
    if violations:
        raise IsolationError(json.dumps(violations, ensure_ascii=False))
    manifest = {"items": [_digest(it) for it in kept], "allowedFiles": sorted(allowed_files)}
    return {"items": kept, "manifest": manifest, "digest": _digest(manifest)}


def check_access(paths, forbidden_roots):
    """Reject paths under shared outputs/prior results. Only inspects the paths given."""
    bad = []
    roots = [os.path.normcase(os.path.realpath(str(r))) for r in forbidden_roots]
    for p in paths:
        norm = str(p).replace("\\", "/").rstrip("/")
        resolved = os.path.normcase(os.path.realpath(str(p)))
        for root in roots:
            try:
                inside = os.path.commonpath([resolved, root]) == root
            except ValueError:
                inside = False
            if inside:
                bad.append(norm)
                break
    return bad


def verify_package(package):
    manifest = package.get("manifest", {})
    if manifest.get("items") != [_digest(item) for item in package.get("items", [])] \
            or package.get("digest") != _digest(manifest):
        raise IsolationError("input package digest mismatch")


def independence_record(*, package_denied, session, model_relation, external_memory=UNKNOWN,
                        enforced=False):
    """Separate axes. 'enforced' only when the environment could actually restrict access."""
    return {
        "priorResultsAccess": ("DENIED_BY_PACKAGE" if enforced else "DECLARED_NOT_ENFORCED")
        if package_denied else UNKNOWN,
        "sessionIsolation": session if session in ("VERIFIED", "DECLARED") else UNKNOWN,
        "modelDiversity": model_relation if model_relation in ("SAME_MODEL", "DIFFERENT_MODEL") else UNKNOWN,
        "externalMemory": external_memory if external_memory in ("VERIFIED_NONE",) else UNKNOWN,
        "isolationStatus": "ENFORCED" if enforced else "UNVERIFIED",
        "blindInput": bool(package_denied),
    }


@dataclass(frozen=True)
class Pass:
    passId: str
    planId: str
    mode: str
    scopeDigest: str
    expectedObligationSetRef: str
    inputManifestRef: str
    modelProfileRef: str
    promptRevision: str
    segmentationRevision: str
    specVersion: str
    independence: dict
    state: str = "PLANNED"
    stage: str = "BLIND"
    attempts: tuple = ()
    obligations: tuple = ()  # obligation keys this pass is expected to cover
    packageDigest: str = ""

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError("unknown mode " + str(self.mode))
        if self.state not in STATES:
            raise ValueError("unknown state " + str(self.state))

    @property
    def counts_as_independent(self):
        return (self.mode == "INDEPENDENT_EXTRACTION" and self.state == "COMPLETED"
                and self.independence.get("blindInput") is True)


def expected_obligations(source_ids, perspectives):
    """Obligation keys (source x perspective), generated lazily."""
    return ((s, p) for s in source_ids for p in perspectives)


def obligation_pass_count(n_sources, n_perspectives, *, full_passes, partial_fraction=0.0, partial_passes=0):
    base = n_sources * n_perspectives
    partial = int(base * partial_fraction) * partial_passes
    return {"obligations": base, "fullPassObligations": base * full_passes,
            "partialPassObligations": partial, "total": base * full_passes + partial,
            "note": "pass-obligation count, not AI call count"}


def plan_passes(plan_id, *, spec_version, scope_digest, expected_set_ref, profiles, prompt_rev,
                seg_rev, max_passes, high_risk_set_ref=None):
    """Mechanically generate A/B independent passes, optional C perspective pass, D differential.

    D is generated as a pass that delegates to SEC-017/018; it never counts as independent.
    Unrun passes stay in the plan as PLANNED. Exceeding max_passes is reported, not hidden.
    """
    out = []
    for letter, prof in zip("AB", profiles[:2]):
        out.append(Pass("EXTRACT-" + letter, plan_id, "INDEPENDENT_EXTRACTION", scope_digest,
                        expected_set_ref, "INPUT-" + letter, prof, prompt_rev, seg_rev, spec_version,
                        independence_record(package_denied=False, session=UNKNOWN, model_relation=UNKNOWN)))
    if high_risk_set_ref:
        out.append(Pass("EXTRACT-C", plan_id, "PERSPECTIVE_EXTRACTION", _digest([scope_digest, high_risk_set_ref]),
                        high_risk_set_ref, "INPUT-C", profiles[-1], prompt_rev, seg_rev, spec_version,
                        independence_record(package_denied=False, session=UNKNOWN, model_relation=UNKNOWN)))
    out.append(Pass("DIFF-D", plan_id, "DIFFERENTIAL_REVIEW", scope_digest, expected_set_ref, "INPUT-D",
                    profiles[-1], prompt_rev, seg_rev, spec_version,
                    independence_record(package_denied=False, session=UNKNOWN, model_relation=UNKNOWN),
                    stage="COMPARE"))
    truncated = out[max_passes:]
    return {"passes": out[:max_passes], "unresolvedPasses": [p.passId for p in truncated],
            "limitReached": bool(truncated)}


def prepare_pass(p, package, *, session, enforced, external_memory=UNKNOWN, other_profiles=()):
    """Bind a validated package to a pass and record independence axes."""
    if p.mode in REFERENCES_PRIOR:
        raise IsolationError(p.mode + " references prior results and cannot receive a blind package")
    verify_package(package)
    model_rel = UNKNOWN
    if other_profiles:
        model_rel = "SAME_MODEL" if p.modelProfileRef in other_profiles else "DIFFERENT_MODEL"
    ind = independence_record(package_denied=True, session=session, model_relation=model_rel,
                              external_memory=external_memory, enforced=enforced)
    return replace(p, independence=ind, packageDigest=package["digest"])


def record_attempt(p, attempt_id):
    """A retry adds an attempt, never a new pass."""
    return replace(p, attempts=p.attempts + (attempt_id,))


def reclassify_if_contaminated(p, reasons):
    """A pass that saw prior results is quarantined and re-labelled non-independent."""
    if not reasons:
        return p
    ind = dict(p.independence, blindInput=False, priorResultsAccess="VIOLATED", isolationStatus="VIOLATED")
    return replace(p, state="QUARANTINED", mode="DIFFERENTIAL_REVIEW", independence=ind, stage="COMPARE")


def resume(p, package):
    """Resuming must keep the original isolation: the package digest must be unchanged."""
    if p.state != "INTERRUPTED" or p.independence.get("isolationStatus") == "VIOLATED":
        raise IsolationError("only an interrupted, non-contaminated pass can resume")
    verify_package(package)
    if not p.packageDigest or package["digest"] != p.packageDigest:
        raise IsolationError("package digest changed across resume")
    return replace(p, state="RUNNING")


def mark_stale(passes, current_spec_version):
    return [replace(p, state="STALE") if p.specVersion != current_spec_version else p for p in passes]


def negative_review_stage(p, stage):
    if p.mode != "NEGATIVE_REVIEW":
        raise ValueError("not a negative review pass")
    if stage not in ("BLIND", "COMPARE"):
        raise ValueError("stage")
    return replace(p, stage=stage,
                   independence=dict(p.independence, blindInput=(stage == "BLIND" and p.independence["blindInput"])))


class ResultSet:
    """Per-pass raw output kept separate; no formal requirement IDs shared across passes."""

    def __init__(self):
        self._raw = {}
        self._accepted = {}

    def add(self, pass_id, obligation, candidate):
        """candidate: {'ref','basis':'EXPLICIT'|'INFERRED', ...}; stored under the pass only."""
        self._raw.setdefault(pass_id, {}).setdefault(obligation, []).append(candidate)

    def accept(self, pass_id, obligation, ref, *, as_explicit=False):
        cands = self._raw.get(pass_id, {}).get(obligation, [])
        c = next((x for x in cands if x["ref"] == ref), None)
        if c is None:
            raise KeyError(ref)
        if as_explicit and c.get("basis") != "EXPLICIT":
            raise ValueError("inferred candidate cannot be promoted to an explicit requirement")
        self._accepted.setdefault(pass_id, set()).add((obligation, ref))

    def returned(self, pass_id):
        return {o for o, v in self._raw.get(pass_id, {}).items() if v}

    def comparable(self, passes, expected_by_set):
        """Obligations shared by the expected sets of COMPLETED, non-stale passes.

        Partial passes are never treated as full; coverage is reported per obligation
        key and no text matching is used (matching is delegated to SEC-017).
        """
        usable = [p for p in passes if p.state == "COMPLETED"]
        if not usable:
            return {"comparable": set(), "perPass": {}, "excludedPasses": [p.passId for p in passes]}
        sets = [set(expected_by_set[p.expectedObligationSetRef]) for p in usable]
        common = set.intersection(*sets)
        per = {p.passId: {"expected": len(s), "returned": len(self.returned(p.passId) & s),
                          "full": s == set.union(*sets)} for p, s in zip(usable, sets)}
        return {"comparable": common, "perPass": per,
                "excludedPasses": [p.passId for p in passes if p.state != "COMPLETED"]}

    def handoff(self, passes, expected_by_set):
        """Per-obligation presence for SEC-017: returned by which independent passes."""
        info = self.comparable(passes, expected_by_set)
        rows = {}
        for o in sorted(info["comparable"]):
            who = sorted(p.passId for p in passes if p.state == "COMPLETED" and o in self.returned(p.passId))
            rows[o] = who
        return {"rows": rows, "comparison": info["perPass"]}


def additional_pass_decision(*, new_valid_requirements, passes_run, max_passes):
    """Zero findings is at most a stop candidate and never a completeness claim."""
    return {"stopCandidate": new_valid_requirements == 0,
            "completenessClaim": False,
            "limitReached": passes_run >= max_passes,
            "unresolvedMustBeShown": passes_run >= max_passes,
            "note": "dependent errors across passes; no independence-product leak estimate"}


def independent_pass_count(passes):
    """Only completed blind INDEPENDENT_EXTRACTION passes; retries and others are not counted."""
    return sum(1 for p in passes if p.counts_as_independent)
