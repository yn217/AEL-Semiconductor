"""PatternSignature normalization (docs/82 7.1), pair classification (docs/82 7.2)
and MergeProposal for equivalence merges (docs/82 7.3).

Missing evidence yields "unknown" in classification. Merge proposals and approvals never mutate their inputs."""
import copy
import hashlib
import json
import re

FIELDS = ("profileId", "scopeRef", "preconditionRefs", "stimulusSequence", "temporalRelations",
          "resourceRelations", "expectedChecks", "obligationRefs", "semanticVersion")
LIST_FIELDS = ("preconditionRefs", "stimulusSequence", "temporalRelations", "resourceRelations",
               "expectedChecks", "obligationRefs")
STRING_FIELDS = ("profileId", "scopeRef", "semanticVersion")
NATURAL_KEYS = ("text", "description", "naturalLanguage")
REF_KEYS = ("from", "to")
SYMMETRIC_KINDS = ("same_edge",)


def _is_ref_key(key):
    return key in REF_KEYS or key.endswith("Ref") or key.endswith("Refs")


def _collect_ids(value, ids):
    if isinstance(value, dict):
        if isinstance(value.get("id"), str) and value["id"] not in ids:
            ids[value["id"]] = "#%d" % len(ids)
        for child in value.values():
            _collect_ids(child, ids)
    elif isinstance(value, list):
        for child in value:
            _collect_ids(child, ids)


def _rewrite(value, ids, key=None):
    if isinstance(value, dict):
        out = {k: _rewrite(v, ids, k) for k, v in value.items() if k != "id"}
        if out.get("kind") in SYMMETRIC_KINDS and all(isinstance(out.get(k), str) for k in REF_KEYS):
            out["from"], out["to"] = sorted((out["from"], out["to"]))
        return out
    if isinstance(value, list):
        return [_rewrite(v, ids, key) for v in value]
    if isinstance(value, str) and key is not None and _is_ref_key(key):
        return ids.get(value, value)
    return value


def _search_text(value, parts):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in NATURAL_KEYS and isinstance(child, str):
                parts.append(re.sub(r"\s+", " ", child).strip())
            else:
                _search_text(child, parts)
    elif isinstance(value, list):
        for child in value:
            _search_text(child, parts)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _unknown(diagnostics):
    return dict(status="unknown", canonical=None, digest=None, searchKey=None, diagnostics=diagnostics)


def normalize_signature(signature):
    """Return {status, canonical, digest, searchKey, diagnostics}.

    status is "ok" or "unknown". Ordered arrays are never reordered; only
    same_edge relation endpoints are sorted. IDs are replaced by first-appearance
    labels. Natural-language text stays verbatim in the digest; its
    whitespace-normalized form goes only to searchKey (retrieval aid).
    """
    diagnostics = []
    if not isinstance(signature, dict):
        diagnostics.append("signature is not an object")
    else:
        for name in FIELDS:
            if name not in signature:
                diagnostics.append("missing field: " + name)
        for name in STRING_FIELDS:
            if name in signature and not (isinstance(signature[name], str) and signature[name]):
                diagnostics.append("invalid field: " + name)
        for name in LIST_FIELDS:
            if name in signature and not isinstance(signature[name], list):
                diagnostics.append("invalid field: " + name)
        for name in sorted(set(signature) - set(FIELDS)):
            diagnostics.append("unexpected field: " + name)
    if diagnostics:
        return _unknown(diagnostics)
    try:
        ids = {}
        for name in LIST_FIELDS:
            _collect_ids(signature[name], ids)
        canonical = {name: _rewrite(signature[name], ids, name) for name in FIELDS}
        text = _json(canonical)
    except (TypeError, ValueError) as error:
        return _unknown(["not canonicalizable: %s" % error])
    parts = []
    _search_text(signature, parts)
    return dict(status="ok", canonical=canonical,
                digest=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                searchKey=" ".join(parts), diagnostics=[])


def compare_exact(left, right):
    """exact only on identical digests; otherwise unknown/not_exact, never a guess."""
    a, b = normalize_signature(left), normalize_signature(right)
    if a["status"] != "ok" or b["status"] != "ok":
        return dict(result="unknown", differingFields=[], diagnostics=a["diagnostics"] + b["diagnostics"])
    if a["digest"] == b["digest"]:
        return dict(result="exact", differingFields=[], diagnostics=[])
    diff = [n for n in FIELDS if a["canonical"][n] != b["canonical"][n]]
    return dict(result="not_exact", differingFields=diff, diagnostics=[])


CLASSES = ('exact', 'equivalence_candidate', 'left_included', 'right_included',
           'partial_overlap', 'distinct', 'unknown')
_SIGNATURE_KEYS = ('profileId', 'scopeRef', 'preconditionRefs', 'stimulusSequence', 'temporalRelations',
                   'resourceRelations', 'expectedChecks', 'obligationRefs', 'semanticVersion',
                   'reachabilityAssumptionRefs')
# Lists whose order is meaningful must never be sorted; the rest are sets.
_UNORDERED = ('preconditionRefs', 'obligationRefs', 'reachabilityAssumptionRefs', 'resourceRelations')


def _canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def _normal(signature):
    result = {}
    for key in _SIGNATURE_KEYS:
        value = signature.get(key)
        if key in _UNORDERED and isinstance(value, list):
            value = sorted(value, key=_canon)
        if key == 'expectedChecks' and isinstance(value, list):
            value = sorted((_without_id(c) for c in value), key=_canon)
        result[key] = value
    return result


def _without_id(check):
    return {k: v for k, v in check.items() if k != 'id'}


def signature_hash(signature):
    return hashlib.sha256(_canon(_normal(signature)).encode('utf-8')).hexdigest()


def _check_key(check):
    return _canon([check.get('observationRef'), check.get('time')])


def _pair_checks(left, right):
    matched, rest_left, rest_right = [], list(left), list(right)
    for a in left:
        for b in rest_right:
            if _canon(_without_id(a)) == _canon(_without_id(b)):
                matched.append([a.get('id'), b.get('id')])
                rest_left.remove(a)
                rest_right.remove(b)
                break
    return matched, rest_left, rest_right


def _usable(result, snapshot_id, profile_id):
    """Return (status, reason). Only decided results of the same snapshot/profile count."""
    if not isinstance(result, dict):
        return None, 'solver result missing'
    for key, expected in (('snapshotId', snapshot_id), ('profileId', profile_id)):
        if result.get(key) is not None and expected is not None and result[key] != expected:
            return None, 'solver result %s differs' % key
    if result.get('assumptionStatus') in ('inconsistent', 'unknown'):
        return None, 'assumptions %s' % result['assumptionStatus']
    if result.get('status') not in ('sat', 'unsat'):
        return None, 'solver status %s' % result.get('status')
    return result['status'], None


def classify(left, right, solver_results=None, snapshot_id=None):
    """left/right: PatternSignature plus 'id'. solver_results: {'leftInRight': SolverResult of P and not Q,
    'rightInLeft': SolverResult of Q and not P}; unsat means that direction holds on the condition domain."""
    solver_results = solver_results or {}
    refs = [r['taskId'] for r in solver_results.values() if isinstance(r, dict) and r.get('taskId')]
    scope = _canon([left.get('scopeRef'), right.get('scopeRef')])
    out = dict(leftId=left.get('id'), rightId=right.get('id'), scopeDigest=hashlib.sha256(scope.encode()).hexdigest(),
               matchedCheckpointPairs=[], unmatchedLeft=[], unmatchedRight=[], solverResultRefs=refs,
               direction=None)

    def done(classification, rationale, **extra):
        return dict(out, classification=classification, rationale=rationale, **extra)

    a, b = _normal(left), _normal(right)
    if _canon(a) == _canon(b):
        matched, _, _ = _pair_checks(left.get('expectedChecks') or [], right.get('expectedChecks') or [])
        return done('exact', 'normalized signatures are identical', matchedCheckpointPairs=matched)
    for key, text in (('profileId', 'profile'), ('scopeRef', 'scope'), ('semanticVersion', 'semantic version'),
                      ('reachabilityAssumptionRefs', 'reachability assumptions')):
        if a[key] != b[key]:
            return done('unknown', '%s differs; not compared' % text)
    for key in ('stimulusSequence', 'temporalRelations', 'resourceRelations'):
        if a[key] != b[key]:
            return done('distinct', '%s differs (order-sensitive comparison)' % key)

    matched, ul, ur = _pair_checks(left.get('expectedChecks') or [], right.get('expectedChecks') or [])
    out.update(matchedCheckpointPairs=matched, unmatchedLeft=[c.get('id') for c in ul],
               unmatchedRight=[c.get('id') for c in ur])
    if ul or ur:
        named_l = [c for c in ul if c.get('observationRef') is not None]
        named_r = [c for c in ur if c.get('observationRef') is not None]
        if {_check_key(c) for c in named_l} & {_check_key(c) for c in named_r}:
            return done('unknown', 'same observation and time carry different expectations')
        if {c.get('observationRef') for c in named_l} & {c.get('observationRef') for c in named_r}:
            return done('unknown', 'same observation point is checked at different times')
        if matched:
            return done('partial_overlap', 'same stimulus; expectations or observations are missing on one side')
        if not named_l and not named_r:
            return done('partial_overlap', 'same stimulus; checks lack observation identity and differ; not merged')
        return done('distinct', 'same stimulus but no expectation is shared')
    if a['obligationRefs'] != b['obligationRefs']:
        return done('partial_overlap', 'same stimulus and checks; obligations differ')

    if a['preconditionRefs'] == b['preconditionRefs']:
        return done('equivalence_candidate', 'same stimulus, checks and preconditions; needs independent review')
    results = {}
    for name in ('leftInRight', 'rightInLeft'):
        status, reason = _usable(solver_results.get(name), snapshot_id, left.get('profileId'))
        if status is None:
            return done('unknown', 'condition difference undecided: %s (%s)' % (reason, name))
        results[name] = status
    lir, ril = results['leftInRight'] == 'unsat', results['rightInLeft'] == 'unsat'
    if lir and ril:
        return done('equivalence_candidate', 'condition difference unsat both ways; needs independent review',
                    direction='both')
    if lir:
        return done('left_included', 'left conditions are included in right; needs independent review',
                    direction='left_in_right')
    if ril:
        return done('right_included', 'right conditions are included in left; needs independent review',
                    direction='right_in_left')
    return done('unknown', 'conditions are incomparable in both directions')



def _query(solver, name, left, right):
    if not callable(solver):
        return None
    return solver(dict(task=name, left=left, right=right))


def classify_pair(left, right, solver=None, snapshot_id=None):
    """Classify two signatures. `solver(task)` returns {status: sat|unsat|...}; any undecided answer gives unknown.
    Without a solver, strict subsets of preconditionRefs (a conjunction) decide inclusion syntactically."""
    results = {}
    if callable(solver):
        for name in ('leftInRight', 'rightInLeft'):
            results[name] = _query(solver, name, left, right)
            status, _ = _usable(results[name], snapshot_id, left.get('profileId'))
            if status is None:
                out = classify(left, right, results, snapshot_id)
                return dict(out, classification='unknown',
                            rationale='solver result undecided: %s' % name)
    else:
        lp, rp = left.get('preconditionRefs'), right.get('preconditionRefs')
        if isinstance(lp, list) and isinstance(rp, list) and set(lp) != set(rp):
            if set(lp) < set(rp):
                results = dict(leftInRight=dict(status='sat'), rightInLeft=dict(status='unsat'))
            elif set(rp) < set(lp):
                results = dict(leftInRight=dict(status='unsat'), rightInLeft=dict(status='sat'))
    return classify(left, right, results, snapshot_id)


def propose_merge(left, right, survivor='left', approved=False, legacyEvidence=None, ids=None,
                  refutations=()):
    """Candidate only: never merges. Original obligations, ids and old evidence are kept as-is;
    refuted or non-equivalent pairs are blocked."""
    if survivor not in ('left', 'right'):
        raise ValueError('survivor must be left or right')
    ids = ids or {}
    result = classify_pair(left, right)
    refuted = sorted({r for r in refutations if r in (ids.get('left'), ids.get('right'))})
    blockers = []
    if result['classification'] not in ('exact', 'equivalence_candidate'):
        blockers.append('classification is %s' % result['classification'])
    if refuted:
        blockers.append('refuted: %s' % ', '.join(refuted))
    if left.get('obligationRefs') != right.get('obligationRefs'):
        blockers.append('obligations differ; each must be mapped and reviewed')
    return dict(state='proposed', autoMerge=False, approvalGranted=False, humanApprovalRequired=True,
                survivor=survivor, classification=result['classification'],
                originalIds=[i for i in (ids.get('left'), ids.get('right')) if i],
                originalObligations=dict(left=list(left.get('obligationRefs') or []),
                                         right=list(right.get('obligationRefs') or [])),
                legacyEvidence=copy.deepcopy(legacyEvidence or {}), migratedResults=False,
                blockers=blockers)


STATES = ("proposed", "approved", "rejected")


def _ids(value, name):
    if (not isinstance(value, list) or not value
            or not all(isinstance(x, str) and x for x in value)
            or len(set(value)) != len(value)):
        raise ValueError(name + " must be a non-empty list of unique ids")
    return list(value)


def create_merge_proposal(proposal_id, survivor_id, source_ids, obligation_map,
                          old_evidence=(), impact_links=(), profile_id=None,
                          semantic_version=None):
    """Build a proposal. Gaps are reported in `unresolved`, never guessed."""
    if not isinstance(proposal_id, str) or not proposal_id:
        raise ValueError("proposal_id is required")
    if not isinstance(survivor_id, str) or not survivor_id:
        raise ValueError("survivor_id is required")
    sources = _ids(source_ids, "source_ids")
    if survivor_id in sources:
        raise ValueError("survivor must not be listed as a replaced source")
    mapping = []
    for item in obligation_map:
        if not (isinstance(item, dict) and item.get("sourceId") in sources
                and item.get("sourceObligation") and item.get("survivorExpectation")):
            raise ValueError("Invalid obligation/expectation mapping")
        mapping.append(dict(sourceId=item["sourceId"],
                            sourceObligation=item["sourceObligation"],
                            survivorExpectation=item["survivorExpectation"]))
    evidence = []
    for item in old_evidence:
        if not (isinstance(item, dict) and item.get("sourceId") in sources
                and item.get("ref")):
            raise ValueError("Invalid old evidence")
        evidence.append(dict(sourceId=item["sourceId"], ref=item["ref"]))
    links = []
    for item in impact_links:
        if not (isinstance(item, dict) and item.get("ref")):
            raise ValueError("Invalid impact link")
        links.append(dict(ref=item["ref"], kind=item.get("kind")))
    unresolved = []
    covered = {m["sourceId"] for m in mapping}
    for source in sources:
        if source not in covered:
            unresolved.append(dict(sourceId=source, reason="no obligation/expectation mapping"))
    if not profile_id:
        unresolved.append(dict(reason="profile_id unknown"))
    if not semantic_version:
        unresolved.append(dict(reason="semantic_version unknown"))
    return dict(id=proposal_id, state="proposed", survivorId=survivor_id,
                sourceIds=sources, obligationMap=mapping, oldEvidence=evidence,
                impactLinks=links, profileId=profile_id,
                semanticVersion=semantic_version, unresolved=unresolved)


def new_catalog(pattern_ids):
    return dict(patterns={p: dict(status="active") for p in pattern_ids},
                aliases={}, replacements=[], history=[], legacyEvidence=[])


def approve(proposal, catalog, approver, catalog_profile_id=None,
            catalog_semantic_version=None):
    """Return (new_catalog, new_proposal). Raises ValueError on refusal."""
    if proposal.get("state") != "proposed":
        raise ValueError("Proposal is not pending")
    if not isinstance(approver, dict) or approver.get("kind") != "human" or not approver.get("id"):
        raise ValueError("Merge requires approval by a human reviewer")
    if proposal["unresolved"]:
        raise ValueError("Proposal has unresolved items")
    if (catalog_profile_id != proposal["profileId"]
            or catalog_semantic_version != proposal["semanticVersion"]):
        raise ValueError("Profile or semantic version mismatch")
    patterns = catalog["patterns"]
    for pid in [proposal["survivorId"]] + proposal["sourceIds"]:
        if patterns.get(pid, {}).get("status") != "active":
            raise ValueError("Pattern is not active: " + pid)
    result = copy.deepcopy(catalog)
    survivor = proposal["survivorId"]
    for source in proposal["sourceIds"]:
        result["patterns"][source] = dict(status="superseded", supersededBy=survivor)
        result["aliases"][source] = survivor
        result["replacements"].append(dict(
            proposalId=proposal["id"], from_=source, to=survivor,
            obligationMap=[m for m in proposal["obligationMap"] if m["sourceId"] == source]))
    for item in proposal["oldEvidence"]:
        result["legacyEvidence"].append(dict(
            ref=item["ref"], sourceId=item["sourceId"], survivorId=survivor,
            migratedToSurvivor=False))
    result["history"].append(dict(event="merge_approved", proposalId=proposal["id"],
                                  approver=approver["id"], survivorId=survivor,
                                  sourceIds=list(proposal["sourceIds"]),
                                  impactLinks=copy.deepcopy(proposal["impactLinks"])))
    approved = dict(proposal, state="approved", approvedBy=approver["id"])
    return result, approved


def reject(proposal, reviewer):
    if proposal.get("state") != "proposed":
        raise ValueError("Proposal is not pending")
    if not isinstance(reviewer, dict) or reviewer.get("kind") != "human" or not reviewer.get("id"):
        raise ValueError("Rejection requires a human reviewer")
    return dict(proposal, state="rejected", rejectedBy=reviewer["id"])


def resolve(catalog, pattern_id):
    """Follow aliases to the surviving id; unknown ids return None."""
    seen = set()
    while pattern_id in catalog["aliases"]:
        if pattern_id in seen:
            return None
        seen.add(pattern_id)
        pattern_id = catalog["aliases"][pattern_id]
    return pattern_id if pattern_id in catalog["patterns"] else None
