"""PatternSignature normalization (docs/82 7.1), pair classification (docs/82 7.2)
and MergeProposal for equivalence merges (docs/82 7.3).

Missing evidence yields "unknown" in classification. Merge proposals and approvals never mutate their inputs."""
import copy
import hashlib
import json
import re
from collections import defaultdict, deque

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
        if isinstance(value.get("id"), str):
            if value["id"] in ids:
                raise ValueError("duplicate local id: " + value["id"])
            ids[value["id"]] = "#%d" % len(ids)
        for key in sorted(value):
            _collect_ids(value[key], ids)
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
    if isinstance(value, str) and key == "obligationRefs":
        return value  # External obligation identity is never a local node ID.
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
def _canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def _normal(signature):
    # Use the same canonical representation for indexing and comparison.
    if not isinstance(signature, dict) or set(signature) - set(FIELDS) - {'id', 'reachabilityAssumptionRefs'}:
        return None
    normalized = normalize_signature({k: signature[k] for k in FIELDS if k in signature})
    if normalized['status'] != 'ok':
        return None
    assumptions = signature.get('reachabilityAssumptionRefs')
    if assumptions is not None and not isinstance(assumptions, list):
        return None
    if any(not isinstance(c, dict) for c in signature['expectedChecks']):
        return None
    return dict(normalized['canonical'], reachabilityAssumptionRefs=assumptions)


def _without_id(check):
    return {k: v for k, v in check.items() if k != 'id'}


def _same_elements(x, y):
    return (isinstance(x, list) and isinstance(y, list)
            and sorted(map(_canon, x)) == sorted(map(_canon, y)))


def signature_hash(signature):
    normalized = _normal(signature)
    if normalized is None:
        raise ValueError('invalid signature')
    return hashlib.sha256(_canon(normalized).encode('utf-8')).hexdigest()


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


def _signature_checks(left, right, a, b):
    """Compare canonical checks while retaining original checkpoint IDs for review."""
    lc, rc = left['expectedChecks'], right['expectedChecks']
    available = defaultdict(deque)
    for j, check in enumerate(b['expectedChecks']):
        available[_canon(check)].append(j)
    matched_right = set()
    matched, ul = [], []
    for i, check in enumerate(a['expectedChecks']):
        matches = available.get(_canon(check))
        if not matches:
            ul.append(lc[i])
        else:
            j = matches.popleft()
            matched_right.add(j)
            matched.append([lc[i].get('id'), rc[j].get('id')])
    return matched, ul, [check for j, check in enumerate(rc) if j not in matched_right]


def _usable(result, snapshot_id, profile_id):
    """Return (status, reason). Only decided results of the same snapshot/profile count."""
    if not isinstance(result, dict):
        return None, 'solver result missing'
    for key, expected in (('snapshotId', snapshot_id), ('profileId', profile_id)):
        if not expected or not result.get(key):
            return None, 'solver result %s missing' % key
        if result[key] != expected:
            return None, 'solver result %s differs' % key
    if result.get('assumptionStatus') != 'consistent':
        return None, 'assumptions %s' % result.get('assumptionStatus')
    if result.get('status') not in ('sat', 'unsat'):
        return None, 'solver status %s' % result.get('status')
    return result['status'], None


def classify(left, right, solver_results=None, snapshot_id=None):
    """left/right: PatternSignature plus 'id'. solver_results: {'leftInRight': SolverResult of P and not Q,
    'rightInLeft': SolverResult of Q and not P}; unsat means that direction holds on the condition domain."""
    solver_results = solver_results or {}
    refs = [r['taskId'] for r in solver_results.values() if isinstance(r, dict) and r.get('taskId')]
    left_meta = left if isinstance(left, dict) else {}
    right_meta = right if isinstance(right, dict) else {}
    scope = _canon([left_meta.get('scopeRef'), right_meta.get('scopeRef')])
    out = dict(leftId=left_meta.get('id'), rightId=right_meta.get('id'), scopeDigest=hashlib.sha256(scope.encode()).hexdigest(),
               matchedCheckpointPairs=[], unmatchedLeft=[], unmatchedRight=[], solverResultRefs=refs,
               direction=None)

    def done(classification, rationale, **extra):
        return dict(out, classification=classification, rationale=rationale, **extra)

    a, b = _normal(left), _normal(right)
    if a is None or b is None:
        return done('unknown', 'signature is incomplete or invalid')
    if _canon(a) == _canon(b):
        matched, _, _ = _signature_checks(left, right, a, b)
        return done('exact', 'normalized signatures are identical', matchedCheckpointPairs=matched)
    for key, text in (('profileId', 'profile'), ('scopeRef', 'scope'), ('semanticVersion', 'semantic version'),
                      ('reachabilityAssumptionRefs', 'reachability assumptions')):
        if a[key] != b[key]:
            return done('unknown', '%s differs; not compared' % text)
    for key in ('stimulusSequence', 'temporalRelations', 'resourceRelations'):
        if a[key] != b[key]:
            return done('distinct', '%s differs (order-sensitive comparison)' % key)

    matched, ul, ur = _signature_checks(left, right, a, b)
    out.update(matchedCheckpointPairs=matched, unmatchedLeft=[c.get('id') for c in ul],
               unmatchedRight=[c.get('id') for c in ur])
    if ul or ur:
        named_l = [c for c in ul if c.get('observationRef') is not None]
        named_r = [c for c in ur if c.get('observationRef') is not None]
        if {_check_key(c) for c in named_l} & {_check_key(c) for c in named_r}:
            return done('unknown', 'same observation and time carry different expectations')
        if {_canon(c.get('observationRef')) for c in named_l} & {_canon(c.get('observationRef')) for c in named_r}:
            return done('unknown', 'same observation point is checked at different times')
        if matched:
            return done('partial_overlap', 'same stimulus; expectations or observations are missing on one side')
        if not named_l and not named_r:
            return done('partial_overlap', 'same stimulus; checks lack observation identity and differ; not merged')
        return done('distinct', 'same stimulus but no expectation is shared')
    if a['obligationRefs'] != b['obligationRefs']:
        if _same_elements(a['obligationRefs'], b['obligationRefs']):
            return done('unknown', 'obligationRefs differ only in order; the spec gives no ordering rule')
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
    Without a solver, condition inclusion is never decided (docs/82 gives no syntactic rule)."""
    structural = classify(left, right, snapshot_id=snapshot_id)
    if not structural['rationale'].startswith('condition difference undecided:'):
        return structural
    results = {}
    if callable(solver):
        for name in ('leftInRight', 'rightInLeft'):
            results[name] = _query(solver, name, left, right)
            status, _ = _usable(results[name], snapshot_id, left.get('profileId'))
            if status is None:
                out = classify(left, right, results, snapshot_id)
                return dict(out, classification='unknown',
                            rationale='solver result undecided: %s' % name)
    return classify(left, right, results, snapshot_id)


def replay_counterexample(left, right, witness, snapshot_id, evaluator):
    """Replay a proposed witness independently; never infer equivalence from no witness.

    The caller supplies an independent evaluator returning an explicit boolean
    for each signature under the same witness. Results are candidate evidence.
    """
    if not snapshot_id or not callable(evaluator) or left.get('profileId') != right.get('profileId'):
        return dict(status='unknown', reason='scope or independent evaluator unavailable')
    try:
        ld, rd = signature_hash(left), signature_hash(right)
        a, b = evaluator(left, copy.deepcopy(witness)), evaluator(right, copy.deepcopy(witness))
    except (ValueError, TypeError, KeyError):
        return dict(status='unknown', reason='witness could not be evaluated')
    if type(a) is not bool or type(b) is not bool:
        return dict(status='unknown', reason='independent evaluation undecided')
    return dict(status='refuted' if a != b else 'not_refuted', snapshotId=snapshot_id,
                profileId=left['profileId'], leftDigest=ld, rightDigest=rd,
                witness=copy.deepcopy(witness), evaluations=[a, b])


REVIEWABLE = ('exact', 'equivalence_candidate', 'left_included', 'right_included')


def build_hash_index(patterns):
    """Stage 1 index: signature_hash -> [pattern ids]. Patterns without a usable signature are skipped."""
    index = {}
    for p in patterns:
        if _normal(p) is None:
            continue
        index.setdefault(signature_hash(p), []).append(p.get('id'))
    return index


def _points(signature, key):
    return {_canon(c.get(key)) for c in signature.get('expectedChecks') or []
            if isinstance(c, dict) and c.get(key) is not None}


def _exclusion(target, other, observation_refs, times):
    """Stage 2 reason to leave `other` out, or None. Missing information never excludes."""
    for key, text in (('profileId', 'profile'), ('scopeRef', 'scope')):
        if target.get(key) != other.get(key):
            return '%s differs' % text
    if observation_refs:
        mine, theirs = _points(target, 'observationRef'), _points(other, 'observationRef')
        if mine and theirs and not mine & theirs:
            return 'no shared observation point'
    if times:
        mine, theirs = _points(target, 'time'), _points(other, 'time')
        if mine and theirs and not mine & theirs:
            return 'no shared time'
    return None


def find_candidates(target, pool, solver_results=None, snapshot_id=None, observation_refs=True, times=True):
    """Staged search over many patterns (docs/82 7.2): (1) hash, (2) filter, (3)(4) classify, (5) review pending.

    solver_results: {pool id: {'leftInRight': .., 'rightInLeft': ..}}. Every hit that could be merged starts as
    review.state 'pending_review'; nothing here confirms it."""
    solver_results = solver_results or {}
    target_ok = _normal(target) is not None
    target_hash = signature_hash(target) if target_ok else None
    candidates, excluded = [], []
    for other in pool:
        if not isinstance(other, dict):
            continue
        oid = other.get('id')
        if oid is not None and oid == target.get('id'):
            continue
        if target_hash and _normal(other) is not None and signature_hash(other) == target_hash:
            result = dict(classify(target, other), stage='hash')
        else:
            reason = _exclusion(target, other, observation_refs, times)
            if reason:
                excluded.append(dict(id=oid, reason=reason))
                continue
            result = dict(classify(target, other, solver_results.get(oid), snapshot_id), stage='classify')
        pending = result['classification'] in REVIEWABLE
        result['review'] = dict(state='pending_review' if pending else 'not_applicable')
        candidates.append(result)
    return dict(candidates=candidates, excluded=excluded)


def confirm_candidate(candidate, reviewer, author_id=None):
    """Stage 5 gate: only an independent human review confirms a reviewable candidate; returns a new dict."""
    if candidate.get('classification') not in REVIEWABLE:
        raise ValueError('classification %s cannot be confirmed' % candidate.get('classification'))
    if not isinstance(reviewer, dict) or reviewer.get('kind') != 'human' or not reviewer.get('id'):
        raise ValueError('Confirmation requires a human reviewer')
    if author_id is not None and reviewer['id'] == author_id:
        raise ValueError('Reviewer must be independent of the author')
    return dict(candidate, review=dict(state='confirmed', reviewer=reviewer['id']))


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
    if sorted(left.get('sourceRefs') or []) != sorted(right.get('sourceRefs') or []):
        blockers.append('evidence refs differ; not merged')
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


def bind_merge(proposal, snapshot_id, signatures, refutations=()):
    """Bind a proposal to the exact source versions and complete obligation inventory."""
    if not isinstance(snapshot_id, str) or not snapshot_id or not isinstance(signatures, dict):
        raise ValueError("Snapshot and signatures are required")
    ids = [proposal["survivorId"], *proposal["sourceIds"]]
    digests = {}
    for pid in ids:
        sig = signatures.get(pid)
        if _normal(sig) is None or sig.get("profileId") != proposal["profileId"] or \
                sig.get("semanticVersion") != proposal["semanticVersion"]:
            raise ValueError("Signature missing or incompatible: " + pid)
        digests[pid] = hashlib.sha256(_canon(sig).encode("utf-8")).hexdigest()
    covered = {(m["sourceId"], m["sourceObligation"]) for m in proposal["obligationMap"]}
    missing = [(pid, ref) for pid in proposal["sourceIds"]
               for ref in signatures[pid]["obligationRefs"] if (pid, ref) not in covered]
    survivor = signatures[proposal["survivorId"]]
    checks = {c.get("id") for c in survivor["expectedChecks"]}
    invalid = [dict(sourceId=m["sourceId"], reason="invalid obligation or survivor expectation")
               for m in proposal["obligationMap"]
               if m["sourceObligation"] not in signatures[m["sourceId"]]["obligationRefs"]
               or m["survivorExpectation"] not in checks]
    for pid in proposal['sourceIds']:
        source = signatures[pid]
        matched, _, _ = _signature_checks(survivor, source, _normal(survivor), _normal(source))
        matched_survivor = {pair[0] for pair in matched}
        invalid.extend(dict(sourceId=pid, reason='survivor expectation not equivalent to source')
                       for m in proposal['obligationMap'] if m['sourceId'] == pid
                       and m['survivorExpectation'] in checks and m['survivorExpectation'] not in matched_survivor)
    incompatible = [dict(sourceId=pid, reason="equivalence not established")
                    for pid in proposal["sourceIds"]
                    if classify(survivor, signatures[pid])["classification"] not in ("exact", "equivalence_candidate")]
    refutation_blockers = []
    for refutation in refutations:
        if not isinstance(refutation, dict) or refutation.get('sourceId') not in proposal['sourceIds']:
            raise ValueError('Invalid refutation source')
        pid = refutation['sourceId']
        current = (refutation.get('snapshotId') == snapshot_id and refutation.get('profileId') == proposal['profileId']
                   and refutation.get('signatureDigest') == digests[pid])
        # A supplied status is not an independent verification of a witness.
        # Preserve the evidence and require a new reviewed proposal to clear it.
        refutation_blockers.append(dict(sourceId=pid, reason='refutation requires independent resolution'
                                        if current else 'refutation basis is stale'))
    return dict(proposal, snapshotId=snapshot_id, inputDigests=digests,
                refutations=copy.deepcopy(list(refutations)),
                unresolved=[*proposal["unresolved"],
                            *[dict(sourceId=p, obligationRef=r, reason="unmapped obligation") for p, r in missing],
                            *invalid, *incompatible, *refutation_blockers])


def approve(proposal, catalog, approver, catalog_profile_id=None,
            catalog_semantic_version=None, *, current_snapshot_id=None, current_signatures=None):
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
    if not proposal.get("inputDigests") or not proposal.get("snapshotId"):
        raise ValueError("Merge must be bound to a snapshot and source signatures before approval")
    rebound = bind_merge(proposal, current_snapshot_id, current_signatures, proposal.get('refutations', ()))
    if current_snapshot_id != proposal["snapshotId"] or rebound["inputDigests"] != proposal["inputDigests"]:
        raise ValueError("Snapshot or input digest changed")
    if rebound["unresolved"]:
        raise ValueError("Obligation mapping changed")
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


# --- docs/82 v0.34 IP-independent oracle (docs/ip-independent-oracle-contract.md) ---
# Rules follow contract sec. 3-7. Where the contract leaves a rule TBD (initial RR
# priority, flag release cycle, waiter counting, VC arbitration) the result is
# "unknown". Every result carries goldApproval="unapproved", integration="not_integrated".
ORACLE_INPUT_FIELDS = ("fixtureId", "sourceDigest", "profileId", "initialState", "events",
                       "assumptions", "oracleVersion")
EVENT_FIELDS = ("domain", "edge", "phase", "inputs", "observedHandshake")
PHASES = ("pre", "sample", "post")
KNOWN_FIXTURES = ("sync_fifo", "async_fifo", "axi_write_arbiter", "l2_mshr", "noc")
SYNC_FIFO_PROFILE = "default"
SYNC_FIFO_DEPTH = 32


def _oracle_result(case_id, checkpoint, status, reason, expected=None, actual=None,
                   event_ref=None, env=False):
    return dict(caseId=case_id, checkpointId=checkpoint,
                requirementRefs=["ip-independent-oracle-contract#3"], expected=expected,
                actual=actual, status=status, reason=reason, eventRef=event_ref,
                environmentViolation=env)


def validate_oracle_input(oracle_input):
    """Return diagnostics; empty means structurally valid."""
    if not isinstance(oracle_input, dict):
        return ["OracleInput is not an object"]
    d = ["missing field: " + n for n in ORACLE_INPUT_FIELDS if n not in oracle_input]
    d += ["unexpected field: " + n for n in sorted(set(oracle_input) - set(ORACLE_INPUT_FIELDS))]
    if d:
        return d
    for n in ("fixtureId", "sourceDigest", "profileId", "oracleVersion"):
        if not (isinstance(oracle_input[n], str) and oracle_input[n]):
            d.append("invalid field: " + n)
    if not isinstance(oracle_input["events"], list):
        return d + ["invalid field: events"]
    for i, ev in enumerate(oracle_input["events"]):
        if not isinstance(ev, dict):
            d.append("event %d is not an object" % i)
            continue
        d += ["event %d missing field: %s" % (i, n) for n in EVENT_FIELDS if n not in ev]
        if "phase" in ev and ev["phase"] not in PHASES:
            d.append("event %d invalid phase" % i)
        for n in ("inputs", "observedHandshake"):
            if n in ev and not isinstance(ev[n], dict):
                d.append("event %d invalid field: %s" % (i, n))
    return d


def run_oracle(oracle_input, expected_version=None, expected_digest=None):
    """Compute expectations from the spec only, then compare with observations.

    Returns {status, results, diagnostics}. status is "pass" only if every
    checkpoint passed; a partial pass is never promoted. Environment
    violations are flagged on a separate axis from status.
    """
    diag = validate_oracle_input(oracle_input)
    if diag:
        return dict(status="unknown", results=[], diagnostics=diag, **GOLD_STATE)
    fixture = oracle_input["fixtureId"]
    if fixture not in KNOWN_FIXTURES:
        return dict(status="unknown", results=[], diagnostics=["unknown fixtureId: " + fixture], **GOLD_STATE)
    if expected_version is not None and oracle_input["oracleVersion"] != expected_version:
        return _finish(fixture, "version", "oracleVersion mismatch: %s != %s"
                       % (oracle_input["oracleVersion"], expected_version))
    if expected_digest is not None and oracle_input["sourceDigest"] != expected_digest:
        return _finish(fixture, "sourceDigest", "sourceDigest mismatch: %s != %s"
                       % (oracle_input["sourceDigest"], expected_digest))
    if fixture == "sync_fifo":
        out = _sync_fifo(oracle_input)
    else:
        out = _IP_RUNNERS[fixture](oracle_input)
    return dict(out, **GOLD_STATE)


GOLD_STATE = dict(goldApproval="unapproved", integration="not_integrated")


def _finish(fixture, checkpoint, reason, status="unknown"):
    r = _oracle_result(fixture, checkpoint, status, reason)
    return dict(status=status, results=[r], diagnostics=[reason], **GOLD_STATE)


def _overall(results):
    sts = {r["status"] for r in results}
    return "fail" if "fail" in sts else "unknown" if sts != {"pass"} else "pass"


def _sample_events(oracle_input):
    return [(i, ev) for i, ev in enumerate(oracle_input["events"]) if ev["phase"] == "sample"]


def _run_ip(fixture, oracle_input, init_ok, step):
    """Shared driver: `step(state, ev, ref, results)` returns False to stop the ledger."""
    if oracle_input["profileId"] != "default":
        return _finish(fixture, "profile", "only the default profile is defined; other configurations are TBD")
    if oracle_input["initialState"] != "reset":
        return _finish(fixture, "initialState", "only a reset initial state is supported; "
                       "local states are not asserted reachable")
    events = _sample_events(oracle_input)
    if not events:
        return _finish(fixture, "events", "no sample-phase events")
    state, results = init_ok(), []
    for i, ev in events:
        if not step(state, ev, "event:%d" % i, results):
            break
    return dict(status=_overall(results), results=results, diagnostics=[])


def _res(fixture, cp, ref, expected, obs, keys=None, env=False, reason=None):
    """Compare expected values against observed ones; missing observation is unknown."""
    keys = list(expected) if keys is None else keys
    actual = {k: obs[k] for k in keys if k in obs}
    missing = [k for k in keys if k not in obs]
    if missing:
        return _oracle_result(fixture, cp, "unknown", "not observed: " + ",".join(missing), expected, actual, ref)
    bad = [k for k in keys if obs[k] != expected[k]]
    if bad:
        return _oracle_result(fixture, cp, "fail", reason or "mismatch: " + ",".join(bad), expected, actual, ref)
    return _oracle_result(fixture, cp, "pass", "matched", expected, actual, ref)


def _unk(fixture, cp, ref, reason, env=False):
    return _oracle_result(fixture, cp, "unknown", reason, event_ref=ref, env=env)


def _bools(ev, names):
    vals = [ev["inputs"].get(n, False) for n in names]
    return vals if all(isinstance(v, bool) for v in vals) else None


# --- async FIFO (contract sec. 4) ---
ASYNC_DEPTH = 32


def _gray(b):
    return b ^ (b >> 1)


def _async_state():
    return dict(queue=[], wbin=None, wgray=0, rgray=0)


def _async_step(st, ev, ref, results):
    F = "async_fifo"
    inp, obs = ev["inputs"], ev["observedHandshake"]
    flags = _bools(ev, ("reset", "write", "read"))
    if flags is None:
        results.append(_unk(F, "inputs", ref, "non-boolean control input", True))
        return False
    rst, wr, rd = flags
    if rst:
        st.update(queue=[], wgray=0, rgray=0)
        results.append(_res(F, "reset", ref, dict(wptr_gray=0, rptr_gray=0), obs))
        return True
    if wr and ev["domain"] == "wclk":
        if "write_accepted" not in obs:
            results.append(_unk(F, "write", ref, "not observed: write_accepted"))
        elif obs["write_accepted"] and len(st["queue"]) >= ASYNC_DEPTH:
            results.append(_oracle_result(F, "write", "fail", "write accepted while ledger is full",
                                          dict(write_accepted=False), dict(write_accepted=True), ref))
        elif obs["write_accepted"]:
            if "wdata" not in inp:
                results.append(_unk(F, "write", ref, "accepted write has no wdata; ledger cannot continue", True))
                return False
            st["queue"].append(inp["wdata"])
            results.append(_oracle_result(F, "write", "pass", "accepted within ledger capacity", event_ref=ref))
        elif len(st["queue"]) < ASYNC_DEPTH:
            results.append(_unk(F, "write", ref, "deny while ledger has room: flag release cycle is TBD"))
        else:
            results.append(_oracle_result(F, "write", "pass", "denied while full", event_ref=ref))
    if rd and ev["domain"] == "rclk":
        if "read_accepted" not in obs:
            results.append(_unk(F, "read", ref, "not observed: read_accepted"))
        elif obs["read_accepted"] and not st["queue"]:
            results.append(_oracle_result(F, "read", "fail", "read accepted while ledger is empty",
                                          dict(read_accepted=False), dict(read_accepted=True), ref))
        elif obs["read_accepted"]:
            results.append(_res(F, "read", ref, dict(rd_data=st["queue"].pop(0)), obs))
        elif st["queue"]:
            results.append(_unk(F, "read", ref, "deny while ledger has data: flag release cycle is TBD"))
        else:
            results.append(_oracle_result(F, "read", "pass", "denied while empty", event_ref=ref))
    for side, binkey, graykey, accepted in (("w", "wptr_bin", "wptr_gray", "write_accepted"),
                                            ("r", "rptr_bin", "rptr_gray", "read_accepted")):
        if graykey not in obs:
            continue
        g = obs[graykey]
        prev = st[side + "gray"]
        updated = obs.get(accepted) is True and ev["domain"] == side + "clk"
        flips = bin(prev ^ g).count("1") if isinstance(g, int) and not isinstance(g, bool) else None
        if flips is None:
            results.append(_unk(F, graykey, ref, "non-integer gray pointer", True))
            return False
        if binkey in obs and g != _gray(obs[binkey]):
            results.append(_oracle_result(F, graykey, "fail", "gray != b XOR (b>>1)",
                                          dict(gray=_gray(obs[binkey])), dict(gray=g), ref))
        elif flips != (1 if updated else 0):
            results.append(_oracle_result(F, graykey, "fail", "gray pointer must change by exactly 1 bit per accepted "
                                          "update and not otherwise", dict(flips=1 if updated else 0),
                                          dict(flips=flips), ref))
        else:
            results.append(_oracle_result(F, graykey, "pass", "matched", event_ref=ref))
        st[side + "gray"] = g
    return True


def _async_fifo(oracle_input):
    return _run_ip("async_fifo", oracle_input, _async_state, _async_step)


# --- AXI write arbiter (contract sec. 5) ---
def _axi_state():
    return dict(owner=None, aw_done=False, w_beats=0, awlen=None, last_owner=None)


def _axi_step(st, ev, ref, results):
    F = "axi_write_arbiter"
    inp, obs = ev["inputs"], ev["observedHandshake"]
    kind = inp.get("kind")
    if kind == "aw":
        ini, ln = inp.get("initiator"), inp.get("len")
        if ini not in (0, 1) or not isinstance(ln, int) or isinstance(ln, bool) or ln < 0:
            results.append(_unk(F, "aw", ref, "invalid initiator/len", True))
            return False
        if st["owner"] is not None:
            results.append(_res(F, "aw", ref, dict(aw_accepted=False), obs,
                                reason="AW accepted while an outstanding transaction exists"))
            return True
        rival = inp.get("rival_requesting")
        if rival is True:
            if st["last_owner"] is None:
                results.append(_unk(F, "aw", ref, "initial RR priority is not specified"))
                return False
            if ini == st["last_owner"]:
                results.append(_res(F, "aw", ref, dict(aw_accepted=False), obs, reason="RR order violated"))
                return True
        results.append(_res(F, "aw", ref, dict(aw_accepted=True, owner=ini), obs))
        if obs.get("aw_accepted") is True:
            st.update(owner=ini, aw_done=False, w_beats=0, awlen=ln, last_owner=ini)
        return True
    if kind == "target_aw":
        if st["owner"] is None:
            results.append(_unk(F, "target_aw", ref, "target AW with no outstanding transaction", True))
            return False
        st["aw_done"] = True
        return True
    if kind == "w":
        ini, last = inp.get("initiator"), inp.get("last")
        if not isinstance(last, bool):
            results.append(_unk(F, "w", ref, "non-boolean last", True))
            return False
        ok = st["owner"] is not None and ini == st["owner"] and st["aw_done"]
        exp = dict(w_accepted=ok)
        if ok:
            should_last = st["w_beats"] == st["awlen"]
            if last != should_last:
                results.append(_unk(F, "wlast", ref, "WLAST inconsistent with AWLEN; recovery TBD", True))
                return False
        results.append(_res(F, "w", ref, exp, obs))
        if ok and obs.get("w_accepted") is True:
            st["w_beats"] += 1  # WLAST alone does not release the owner
        return True
    if kind == "b":
        ok = st["owner"] is not None and st["aw_done"] and st["w_beats"] == (st["awlen"] or 0) + 1
        if "bid" in inp and inp["bid"] != st["owner"]:
            results.append(_unk(F, "bid", ref, "BID does not match owner; recovery TBD", True))
            return False
        results.append(_res(F, "b", ref, dict(b_completed=ok), obs))
        if ok and obs.get("b_completed") is True:
            st.update(owner=None, aw_done=False, w_beats=0, awlen=None)
        return True
    results.append(_unk(F, "inputs", ref, "unknown event kind", True))
    return False


def _axi_write_arbiter(oracle_input):
    return _run_ip("axi_write_arbiter", oracle_input, _axi_state, _axi_step)


# --- L2 MSHR (contract sec. 6) ---
MSHR_ENTRIES = 4


def _mshr_state():
    return dict(lines={})  # line -> dict(state, waiters)


def _mshr_step(st, ev, ref, results):
    F = "l2_mshr"
    inp, obs = ev["inputs"], ev["observedHandshake"]
    kind, line = inp.get("kind"), inp.get("line")
    if not isinstance(line, int) or isinstance(line, bool):
        results.append(_unk(F, "inputs", ref, "invalid line", True))
        return False
    ent = st["lines"].get(line)
    if kind == "cmd":
        if ent is None:
            exp = "new" if len(st["lines"]) < MSHR_ENTRIES else "stall"
        elif ent["state"] == "RESPOND":
            exp = "stall"
        elif ent["waiters"] >= 3:
            exp = "stall"
        elif ent["waiters"] == 2:
            results.append(_unk(F, "cmd", ref, "waiter capacity 2: whether the allocating command counts is unspecified"))
            return False
        else:
            exp = "merge"
        results.append(_res(F, "cmd", ref, dict(outcome=exp), obs))
        if obs.get("outcome") == exp:
            if exp == "new":
                st["lines"][line] = dict(state="WAIT_REFILL", waiters=1)
            elif exp == "merge":
                ent["waiters"] += 1
        return True
    if kind == "refill":
        if ent is None or ent["state"] != "WAIT_REFILL":
            results.append(_unk(F, "refill", ref, "refill for unknown line", True))
            return False
        ent["state"] = "RESPOND"
        results.append(_oracle_result(F, "refill", "pass", "moved to RESPOND", event_ref=ref))
        return True
    if kind == "last_response":
        if ent is None or ent["state"] != "RESPOND":
            results.append(_unk(F, "response", ref, "response for line not in RESPOND", True))
            return False
        del st["lines"][line]
        results.append(_oracle_result(F, "response", "pass", "entry freed after the edge", event_ref=ref))
        return True
    results.append(_unk(F, "inputs", ref, "unknown event kind", True))
    return False


def _l2_mshr(oracle_input):
    return _run_ip("l2_mshr", oracle_input, _mshr_state, _mshr_step)


# --- NoC credit ledger (contract sec. 7) ---
NOC_CREDIT = 4


def _noc_state():
    return dict(credit=[NOC_CREDIT, NOC_CREDIT], owner=[None, None])


def _noc_step(st, ev, ref, results):
    F = "noc"
    inp, obs = ev["inputs"], ev["observedHandshake"]
    vc, src, ftype = inp.get("vc"), inp.get("src"), inp.get("flit")
    ret = inp.get("credit_return")
    pre = list(st["credit"])
    if ret is not None:
        if ret not in (0, 1) or pre[ret] + 1 > NOC_CREDIT:
            results.append(_unk(F, "credit_return", ref, "credit return overflows capacity; recovery TBD", True))
            return False
    if inp.get("send") is True:
        if vc not in (0, 1) or ftype not in ("head", "body", "tail", "single") or src not in (0, 1):
            results.append(_unk(F, "inputs", ref, "invalid vc/src/flit", True))
            return False
        owner = st["owner"][vc]
        if ftype in ("body", "tail") and owner != src:
            results.append(_unk(F, "owner", ref, "body/tail from a non-owner", True))
            return False
        if ftype in ("head", "single") and owner is not None:
            results.append(_unk(F, "owner", ref, "head while VC owned: arbitration not specified"))
            return False
        ok = pre[vc] > 0  # pre credit only; a same-edge return does not rescue
        results.append(_res(F, "send", ref, dict(accepted=ok), obs))
        if ok and obs.get("accepted") is True:
            st["credit"][vc] -= 1
            st["owner"][vc] = src if ftype == "head" else None if ftype in ("tail", "single") else owner
    if ret is not None:
        st["credit"][ret] += 1
    if "credit" in obs:
        results.append(_res(F, "credit", ref, dict(credit=list(st["credit"])), obs))
    return True


def _noc(oracle_input):
    return _run_ip("noc", oracle_input, _noc_state, _noc_step)


_IP_RUNNERS = dict(async_fifo=_async_fifo, axi_write_arbiter=_axi_write_arbiter, l2_mshr=_l2_mshr, noc=_noc)


# --- 33 scenario candidates: held as review candidates, never executed or approved here ---
EXPECTED_SCENARIO_COUNT = 33


def import_scenario_candidates(items):
    """Hold scenario candidates as not_run/unapproved; claims of approval are refused."""
    diag, out, seen = [], [], set()
    for i, it in enumerate(items if isinstance(items, list) else []):
        if not isinstance(it, dict) or not all(isinstance(it.get(k), str) and it[k] for k in ("id", "ip")):
            diag.append("candidate %d: missing id/ip" % i)
        elif it["ip"] not in KNOWN_FIXTURES:
            diag.append("candidate %s: unknown ip %s" % (it["id"], it["ip"]))
        elif it["id"] in seen:
            diag.append("candidate %s: duplicate id" % it["id"])
        elif it.get("goldApproval") not in (None, "unapproved"):
            diag.append("candidate %s: approval cannot be imported from data" % it["id"])
        else:
            seen.add(it["id"])
            out.append(dict(it, status="not_run", goldApproval="unapproved", kind="candidate"))
    if not isinstance(items, list):
        diag.append("items is not a list")
    if len(out) != EXPECTED_SCENARIO_COUNT:
        diag.append("imported %d of %d expected candidates" % (len(out), EXPECTED_SCENARIO_COUNT))
    return dict(candidates=out, diagnostics=diag, complete=not diag)


def _check(checkpoint, expected, obs, ref):
    actual = {k: obs[k] for k in expected if k in obs}
    missing = [k for k in expected if k not in obs]
    if missing:
        return _oracle_result("sync_fifo", checkpoint, "unknown", "not observed: " + ",".join(missing),
                              expected, actual, ref)
    bad = [k for k in expected if obs[k] != expected[k]]
    if bad:
        return _oracle_result("sync_fifo", checkpoint, "fail", "mismatch: " + ",".join(bad),
                              expected, actual, ref)
    return _oracle_result("sync_fifo", checkpoint, "pass", "matched", expected, actual, ref)


def _sync_fifo(oracle_input):
    def stop(checkpoint, reason):
        return dict(status="unknown", results=[_oracle_result("sync_fifo", checkpoint, "unknown", reason)],
                    diagnostics=[])

    if oracle_input["profileId"] != SYNC_FIFO_PROFILE:
        return stop("profile", "only the default 32x8 profile is defined; other configurations are TBD")
    init = oracle_input["initialState"]
    if init == "reset":
        queue = []
    elif isinstance(init, dict) and isinstance(init.get("queue"), list) and len(init["queue"]) <= SYNC_FIFO_DEPTH:
        queue = list(init["queue"])
    else:
        return stop("initialState", "initialState is neither 'reset' nor a legal queue")
    results = []
    for i, ev in enumerate(oracle_input["events"]):
        if ev["phase"] != "sample":
            continue
        ref = "event:%d" % i
        inp, obs = ev["inputs"], ev["observedHandshake"]
        flags = [inp.get(n, False) for n in ("reset", "write", "read")]
        if not all(isinstance(f, bool) for f in flags):
            results.append(_oracle_result("sync_fifo", "inputs", "unknown", "non-boolean control input",
                                          event_ref=ref, env=True))
            break
        rst, wr, rd = flags
        if rst:
            queue = []
            results.append(_check("reset", dict(rd_valid=0, rd_data=0, count=0), obs, ref))
            continue
        # both acceptances derive from the pre-edge queue length, independently
        wr_ok = wr and len(queue) < SYNC_FIFO_DEPTH
        rd_ok = rd and len(queue) > 0
        exp = dict(write_accepted=wr_ok, read_accepted=rd_ok)
        if rd_ok:
            exp["rd_data"] = queue[0]
        if wr_ok and "wdata" not in inp:
            results.append(_oracle_result("sync_fifo", "accept", "unknown",
                                          "accepted write has no wdata; ledger cannot continue",
                                          exp, event_ref=ref, env=True))
            break
        results.append(_check("accept", exp, obs, ref))
        # ledger follows the expectation, never the observed (possibly wrong) acceptance
        if rd_ok:
            queue.pop(0)
        if wr_ok:
            queue.append(inp["wdata"])
        if "count" in obs:
            results.append(_check("count", dict(count=len(queue)), obs, ref))
    if not results:
        return dict(status="unknown", results=[], diagnostics=["no sample-phase events"])
    sts = {r["status"] for r in results}
    overall = "fail" if "fail" in sts else "unknown" if sts != {"pass"} else "pass"
    return dict(status=overall, results=results, diagnostics=[])
