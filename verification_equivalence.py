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
def _canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def _normal(signature):
    # docs/82 7.1: order-dependent arrays are never sorted; only ids are dropped from checks.
    result = {}
    for key in _SIGNATURE_KEYS:
        value = signature.get(key)
        if key == 'expectedChecks' and isinstance(value, list):
            value = [_without_id(c) for c in value]
        result[key] = value
    return result


def _without_id(check):
    return {k: v for k, v in check.items() if k != 'id'}


def _same_elements(x, y):
    return (isinstance(x, list) and isinstance(y, list)
            and sorted(map(_canon, x)) == sorted(map(_canon, y)))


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


REVIEWABLE = ('exact', 'equivalence_candidate', 'left_included', 'right_included')


def build_hash_index(patterns):
    """Stage 1 index: signature_hash -> [pattern ids]. Patterns without a usable signature are skipped."""
    index = {}
    for p in patterns:
        if normalize_signature({k: v for k, v in p.items() if k in FIELDS})['status'] != 'ok':
            continue
        index.setdefault(signature_hash(p), []).append(p.get('id'))
    return index


def _points(signature, key):
    return {c.get(key) for c in signature.get('expectedChecks') or []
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
    index = build_hash_index(pool)
    target_ok = normalize_signature({k: v for k, v in target.items() if k in FIELDS})['status'] == 'ok'
    exact_ids = set(index.get(signature_hash(target), [])) if target_ok else set()
    candidates, excluded = [], []
    for other in pool:
        oid = other.get('id')
        if oid is not None and oid == target.get('id'):
            continue
        if oid in exact_ids:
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


# --- docs/82 v0.34 IP-independent oracle (docs/ip-independent-oracle-contract.md) ---
# Only the synchronous FIFO has numeric rules in the contract (sec. 3). Other IPs
# (async FIFO, AXI arbiter, L2 MSHR, NoC) are recognised but return "unknown":
# their event-level rules are TBD, so nothing is invented.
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


def run_oracle(oracle_input):
    """Compute expectations from the spec only, then compare with observations.

    Returns {status, results, diagnostics}. status is "pass" only if every
    checkpoint passed; a partial pass is never promoted. Environment
    violations are flagged on a separate axis from status.
    """
    diag = validate_oracle_input(oracle_input)
    if diag:
        return dict(status="unknown", results=[], diagnostics=diag)
    fixture = oracle_input["fixtureId"]
    if fixture not in KNOWN_FIXTURES:
        return dict(status="unknown", results=[], diagnostics=["unknown fixtureId: " + fixture])
    if fixture != "sync_fifo":
        r = _oracle_result(fixture, "all", "unknown", "event-level rules are TBD in the contract; not executed")
        return dict(status="unknown", results=[r], diagnostics=[])
    return _sync_fifo(oracle_input)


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
