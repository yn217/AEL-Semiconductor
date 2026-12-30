"""Deterministic implicit-specification Gap candidate classifier (EXT-105, docs/implicit-specification-gap-contract.md).

Pure and read-only. Output is a candidate only: nothing is approved, persisted,
or declared "undefined"; a person must confirm through the existing gap_review flow.
RTL, tests and AI guesses are not accepted as evidence (see EVIDENCE_ORIGINS).
"""
from hashlib import sha256
import json
from copy import deepcopy

EVIDENCE_ORIGINS = ("requirement", "table", "general_rule", "referenced_doc", "approved_design_contract")
CLASSES = ("defined_direct", "defined_derived", "conflict_candidate", "ambiguous",
           "missing_candidate", "incomplete_search")
PROBE_KEYS = ("targetKey", "scopeDigest", "caseRef", "observableRef", "phase", "viewpoint",
              "requiredSourceRefs", "assumptionRefs")
VIEWPOINTS = ("受付", "更新", "保持", "副作用", "優先", "reset/error", "資源同一性", "時間", "環境", "構成", "valid条件")
CANDIDATE_CLASSES = ("missing_candidate", "conflict_candidate", "ambiguous")


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _decided(value):
    return value is True or value is False


def _finite_constraint_compatibility(rules):
    """Return None for incomplete typed constraints, otherwise satisfiability."""
    if not any("allowedValues" in r or "valueType" in r for r in rules):
        return len({r["expected"] for r in rules}) <= 1
    types = {"bool": bool, "integer": int, "symbol": str}
    if any(not isinstance(r.get("valueType"), str) for r in rules):
        return None
    kinds = {r["valueType"] for r in rules}
    if len(kinds) != 1 or next(iter(kinds)) not in types:
        return None
    value_type = types[next(iter(kinds))]
    intersection = None
    for r in rules:
        values = r.get("allowedValues")
        if not isinstance(values, list) or not values or any(type(v) is not value_type for v in values):
            return None
        intersection = set(values) if intersection is None else intersection.intersection(values)
    return bool(intersection)


def expand_probes(target_key, scope_digest, cases, required_sources):
    """One GapProbe per (case, observable, viewpoint). cases: {caseRef: {"phase": str, "observables": [str]}}."""
    return [dict(targetKey=target_key, scopeDigest=scope_digest, caseRef=case_ref, observableRef=obs,
                 phase=spec["phase"], viewpoint=vp, requiredSourceRefs=list(required_sources), assumptionRefs=[])
            for case_ref, spec in sorted(cases.items())
            for obs in spec["observables"]
            for vp in VIEWPOINTS]


def classify(probe, rules, inspected_refs, searched_version):
    """Classify one GapProbe against approved rules. rules: dicts with id, observableRef, phase,
    origin, approved (True only when approved), kind ('direct'|'general'), applies (True|False|None),
    expected, sourceAnchorRef, optional interpretation. Returns a FindingCandidate dict."""
    if any(k not in probe for k in PROBE_KEYS):
        raise ValueError("Invalid GapProbe")
    if probe["viewpoint"] not in VIEWPOINTS:
        raise ValueError("Unknown viewpoint: " + str(probe["viewpoint"]))
    for rule in rules:
        if rule["origin"] not in EVIDENCE_ORIGINS:
            raise ValueError("Evidence origin not allowed: " + str(rule["origin"]))
    # A list of IDs alone does not establish that the source was searched.
    # Bind complete search records and their resolved anchors to this scope/version.
    manifest = inspected_refs if isinstance(inspected_refs, dict) else {}
    searched = {ref: entry for ref, entry in manifest.items() if isinstance(entry, dict)
                and entry.get('status') == 'complete' and entry.get('version') == searched_version
                and entry.get('scopeDigest') == probe['scopeDigest']
                and isinstance(entry.get('contentHash'), str) and len(entry['contentHash']) == 64
                and all(c in '0123456789abcdef' for c in entry['contentHash'])
                and isinstance(entry.get('anchorRefs'), (list, tuple))}
    missing = sorted(set(probe["requiredSourceRefs"]) - set(searched))
    scope_keys = ("targetKey", "scopeDigest", "caseRef", "viewpoint")
    nearby = [r for r in rules if (r.get("observableRef"), r.get("phase")) ==
              (probe["observableRef"], probe["phase"])]
    # An omitted scope is unknown, never a wildcard. A stale scope for the
    # same target also prevents a definitive missing/defined classification.
    uncertain_scope = [r.get('id', 'unknown') for r in nearby if
                       any(not r.get(k) for k in scope_keys) or
                       (r.get('targetKey') == probe['targetKey'] and r.get('caseRef') == probe['caseRef']
                        and r.get('viewpoint') == probe['viewpoint'] and r.get('scopeDigest') != probe['scopeDigest'])]
    same = [r for r in nearby if all(r.get(k) == probe[k] for k in scope_keys)]
    def grounded(r):
        return (isinstance(r.get("sourceAnchorRef"), str) and bool(r["sourceAnchorRef"])
                and isinstance(r.get("expected"), str) and bool(r["expected"])
                and isinstance(r.get('sourceRef'), str) and r['sourceRef'] in searched
                and r['sourceAnchorRef'] in searched[r['sourceRef']]['anchorRefs']
                and r['sourceRef'] in probe['requiredSourceRefs'])
    applicable = [r for r in same if r.get("approved") is True and r.get("applies") is True and grounded(r)]
    evidence_rules = list(applicable)
    grounded_conflict = len({r["expected"] for r in applicable}) > 1
    undecided = sorted(set(uncertain_scope + [r["id"] for r in same if r.get("approved") is not True or not _decided(r.get("applies"))
                 or (r.get("applies") is True and not grounded(r))]))
    expected = sorted({r["expected"] for r in applicable})
    by_interpretation = {}
    for r in applicable:
        if r.get("interpretation"):
            by_interpretation.setdefault(r["interpretation"], set()).add(r["expected"])
    by_id = {r['id']: r for r in applicable}
    edges = {}
    for r in applicable:
        proof = r.get('priorityEvidence')
        if (r.get('priority') is True and isinstance(proof, dict) and proof.get('approved') is True
                and proof.get('scopeDigest') == probe['scopeDigest']
                and proof.get('sourceRef') in searched and proof.get('sourceRef') in probe['requiredSourceRefs']
                and proof.get('sourceAnchorRef') in searched[proof['sourceRef']]['anchorRefs']
                and isinstance(proof.get('overrides'), list) and proof['overrides']
                and all(isinstance(x, str) and x in by_id and x != r['id'] for x in proof['overrides'])):
            edges[r['id']] = set(proof['overrides'])
    # Topological traversal avoids recursion and rejects cycles in the
    # entire priority graph before removing any rule.
    indegree = {node: 0 for node in by_id}
    for targets in edges.values():
        for target in targets:
            indegree[target] += 1
    ready = [node for node, degree in indegree.items() if not degree]
    visited = 0
    while ready:
        node = ready.pop()
        visited += 1
        for target in edges.get(node, ()):
            indegree[target] -= 1
            if not indegree[target]:
                ready.append(target)
    if edges and visited == len(by_id):
        defeated = set().union(*edges.values())
        applicable = [r for r in applicable if r['id'] not in defeated]
        expected = sorted({r['expected'] for r in applicable})
    compatible = _finite_constraint_compatibility(applicable)
    if missing or undecided or not probe["requiredSourceRefs"] or not searched_version or compatible is None:
        cls = "incomplete_search"
    elif not all(probe[k] for k in ("targetKey", "caseRef", "observableRef", "phase")):
        cls = "incomplete_search"
    elif not applicable:
        cls = "missing_candidate"
    elif len({frozenset(v) for v in by_interpretation.values()}) > 1:
        cls = "ambiguous"
    elif not compatible:
        cls = "conflict_candidate"
    else:
        cls = "defined_direct" if any(r["kind"] == "direct" for r in applicable) else "defined_derived"
    # Keep the readings separate from the flattened expectation list used by
    # older views. A reading can cite several anchors and carry assumptions.
    readings = {}
    if cls == "ambiguous":
        for r in applicable:
            label = r.get("interpretation")
            if not label:
                continue
            reading = readings.setdefault(label, dict(id=label, expected=r["expected"],
                sourceAnchorRefs=[], ruleRefs=[], assumptions=[], unresolvedRefs=[], sources=[]))
            if reading["expected"] != r["expected"]:
                # A label alone cannot establish a consistent interpretation.
                continue
            reading["sourceAnchorRefs"].append(r["sourceAnchorRef"])
            reading["ruleRefs"].append(r["id"])
            reading["sources"].append(dict(ruleRef=r["id"], anchorRef=r["sourceAnchorRef"],
                **{k: deepcopy(r[k]) for k in ("sourceText", "condition", "derivation") if k in r}))
            for field in ("assumptions", "unresolvedRefs"):
                reading[field].extend(deepcopy(r.get(field) or []))
            for field in ("condition", "derivation", "sourceText"):
                if field in r:
                    reading[field] = deepcopy(r[field])
    probe_ref = _digest({k: probe[k] for k in PROBE_KEYS})
    candidate_id = "GFC-" + _digest([probe_ref, searched_version, cls])[:20] if cls in CANDIDATE_CLASSES else None
    uncertain_ids = set(uncertain_scope)
    same_ids = {r.get("id", "unknown") for r in same}
    return dict(
        candidateId=candidate_id, probeRef=probe_ref, classification=cls,
        sourceAnchorRefs=sorted({r["sourceAnchorRef"] for r in evidence_rules}),
        ruleEvidence=[{k: deepcopy(r[k]) for k in
                       ("id", "sourceRef", "sourceAnchorRef", "origin", "approved", "applies",
                        "expected", "sourceText", "condition", "derivation") if k in r}
                      for r in same + [r for r in nearby if r.get("id", "unknown") in uncertain_ids
                                       and r.get("id", "unknown") not in same_ids]],
        missingUnits=missing, undecidedRules=undecided,
        alternativeInterpretations=expected if cls in ("conflict_candidate", "ambiguous") else [],
        derivation=[r["id"] for r in evidence_rules], scopeDigest=probe["scopeDigest"],
        priorityEvidence=[deepcopy(r['priorityEvidence']) for r in evidence_rules if r['id'] in edges],
        searchedVersion=searched_version, probe=deepcopy(probe),
        interpretationCandidates=list(readings.values()),
        review="candidate", humanConfirmed=False,
        note="Candidate only; absence of evidence is not a confirmed undefined specification.")


def register(probes, rules, inspected_refs, searched_version):
    """Findings for all probes; unjudged (incomplete_search) is counted apart from candidates."""
    findings = [classify(p, rules, inspected_refs, searched_version) for p in probes]
    counts = {c: 0 for c in CLASSES}
    for f in findings:
        counts[f["classification"]] += 1
    from sael.analysis.gap_questions_candidate import questions_from_findings
    return dict(findings=findings, counts=counts, total=len(findings),
                questions=questions_from_findings(findings),
                candidates=[f for f in findings if f["classification"] in CANDIDATE_CLASSES])


def _ratio(numerator, denominator):
    return None if not denominator else numerator / denominator


def evaluate_pairs(pairs):
    """pairs: (kind 'normal'|'mutant', finding). Detection, false-positive and unjudged rates are kept apart;
    a rate is None when its denominator is empty."""
    normal = [f for kind, f in pairs if kind == "normal"]
    mutant = [f for kind, f in pairs if kind == "mutant"]
    unjudged = [f for _, f in pairs if f["classification"] == "incomplete_search"]
    return dict(
        detectionRate=_ratio(sum(f["classification"] in CANDIDATE_CLASSES for f in mutant), len(mutant)),
        falsePositiveRate=_ratio(sum(f["classification"] in CANDIDATE_CLASSES for f in normal), len(normal)),
        unjudgedRate=_ratio(len(unjudged), len(pairs)),
        counts=dict(normal=len(normal), mutant=len(mutant), unjudged=len(unjudged)))
