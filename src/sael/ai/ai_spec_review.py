"""ReviewPlan, ReviewTargetKey and the review rule library (docs/80 7.1).

Core issues every target key; a model never enumerates targets. Facts docs/80
and docs/26 do not state (applicability, materials, method, completion for the
auxiliary rules) are recorded as "unknown", never guessed.
"""

from sael.project.resources import RESOURCE_ROOT
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = RESOURCE_ROOT / "contracts/schemas/ai-spec-review-candidate.schema.json"
UNKNOWN = "unknown"
_SPEC = "仕様原文"


def _sr(n, title, methods):
    return {"id": "SR-%02d" % n, "origin": "doc26", "title": title, "applicability": UNKNOWN,
            "requiredMaterials": [_SPEC], "methods": methods,
            "completion": "docs/26 SR-%02d の確認結果を保存" % n}


def _aux(code, title, materials, methods, completion):
    return {"id": "AUX-" + code, "origin": "doc80-auxiliary", "title": title,
            "applicability": UNKNOWN, "requiredMaterials": [_SPEC, *materials],
            "methods": methods, "completion": completion}


# Methods follow the docs/26 SR table (人=human, AI=model, 型/参照/形式/時点=deterministic).
RULES = [
    _sr(1, "規範要求と説明の区別", ["human"]),
    _sr(2, "独立判定可能な要求粒度", ["human", "model"]),
    _sr(3, "曖昧な「適切」「速い」「必要時」等", ["model"]),
    _sr(4, "条件・例外・同時イベント・優先順位", ["human", "model"]),
    _sr(5, "信号名、方向、幅、単位、domain", ["deterministic", "human"]),
    _sr(6, "reset/初期状態/解除直後", ["deterministic", "human"]),
    _sr(7, "正常/異常/未定義/対象外", ["human"]),
    _sr(8, "サイクル、sample/post-update、latency", ["deterministic", "human"]),
    _sr(9, "構成、合法parameter、依存IP", ["deterministic"]),
    _sr(10, "他要求との矛盾、抜け漏れ候補", ["human", "model"]),
    _sr(11, "受入条件と観測点の記述", ["deterministic", "human"]),
    _sr(12, "設計判断の代替案/理由", ["human"]),
    _aux("TOTALITY", "条件の全域/排他", ["条件表"], ["model", "human"], "条件の対象範囲と重複・未定義領域を記録"),
    _aux("PRECEDENCE", "明示優先", ["同時条件"], ["model", "human"], "同時成立時の優先根拠または未決を記録"),
    _aux("RETENTION", "保持", ["状態・保持規則"], ["model", "human"], "更新しない条件と保持対象の根拠を記録"),
    _aux("SIDEEFFECT", "副作用", ["更新対象"], ["model", "human"], "副作用の対象と根拠または未決を記録"),
    _aux("MULTIUPDATE", "複数更新", ["更新対象"], ["model", "human"], "同時更新の対象と競合判断を記録"),
    _aux("ORDER", "順序/overlap", ["順序規則"], ["model", "human"], "順序と重複の適用条件を記録"),
    _aux("RESOURCE", "資源同一性", ["資源定義"], ["model", "human"], "同一・異なる資源の区別と根拠を記録"),
    _aux("INTERVENTION", "reset/error介入", ["reset・error規則"], ["model", "human"], "介入時点と回復規則の根拠を記録"),
    _aux("CONFIG", "構成端点", ["構成定義"], ["deterministic", "human"], "合法構成の端点と未確認範囲を記録"),
    _aux("TIMING", "時間/観測", ["時点・観測定義"], ["deterministic", "human"], "時点・観測条件と根拠を記録"),
]

# The specification names the auxiliary viewpoints but does not prescribe their
# procedures. Keep proposed procedures separate until a reviewer adopts them.
AUXILIARY_PROPOSALS = {
    r["id"]: {k: r[k] for k in ("requiredMaterials", "methods", "completion")}
    for r in RULES if r["origin"] == "doc80-auxiliary" and r["completion"] != UNKNOWN
}
RULES = [dict(r, requiredMaterials=[UNKNOWN], methods=[UNKNOWN], completion=UNKNOWN)
         if r["origin"] == "doc80-auxiliary" else r for r in RULES]


def propose_auxiliary_rule_set():
    """Return a candidate library for review. Adopting it changes the rule-set digest."""
    return [dict(r, **{k: list(v) if isinstance(v, list) else v
                       for k, v in AUXILIARY_PROPOSALS.get(r["id"], {}).items()})
            for r in RULES
            if r["origin"] != "doc80-auxiliary" or r["id"] in AUXILIARY_PROPOSALS]


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


@lru_cache(maxsize=1)
def _defs():
    return json.loads(SCHEMA.read_text("utf8"))["$defs"]


def _errors(name, value):
    validator = Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": _defs()})
    return [e.message for e in validator.iter_errors(value)]


def validate_library(rules=RULES):
    errors = []
    seen = set()
    for rule in rules:
        errors += ["%s: %s" % (rule.get("id"), m) for m in _errors("reviewRule", rule)]
        if rule.get("id") in seen:
            errors.append("duplicate rule " + str(rule.get("id")))
        seen.add(rule.get("id"))
    missing = {"SR-%02d" % n for n in range(1, 13)} - seen
    missing |= {"AUX-" + code for code in ("TOTALITY", "PRECEDENCE", "RETENTION", "SIDEEFFECT", "MULTIUPDATE",
                                          "ORDER", "RESOURCE", "INTERVENTION", "CONFIG", "TIMING")} - seen
    if missing:
        errors.append("missing " + ",".join(sorted(missing)))
    return errors


def rule_set_version(rules=RULES):
    errors = validate_library(rules)
    if errors:
        raise ValueError("; ".join(errors))
    return digest(sorted(rules, key=lambda r: r["id"]))


def scope_digest(snapshot_id, profile_id, source_unit_refs, requirement_refs, case_refs, version):
    return digest({"snapshotId": snapshot_id, "profileId": profile_id,
                   "sourceUnitRefs": sorted(source_unit_refs),
                   "requirementRefs": sorted(requirement_refs),
                   "caseRefs": sorted(case_refs), "ruleSetVersion": version})


def build_plan(snapshot_id, profile_id, source_unit_refs, requirement_refs, case_refs=(), rules=RULES):
    version = rule_set_version(rules)
    parts = [sorted(set(source_unit_refs)), sorted(set(requirement_refs)), sorted(set(case_refs))]
    scope = scope_digest(snapshot_id, profile_id, *parts, version)
    plan = {"id": "RP-" + scope[:16], "snapshotId": snapshot_id, "profileId": profile_id,
            "sourceUnitRefs": parts[0], "requirementRefs": parts[1], "caseRefs": parts[2],
            "ruleSetVersion": version, "scopeDigest": scope}
    errors = validate_plan(plan, rules)
    if errors:
        raise ValueError("; ".join(errors))
    return plan


def validate_plan(plan, rules=RULES):
    errors = _errors("reviewPlan", plan)
    if errors:
        return errors
    if plan["ruleSetVersion"] != rule_set_version(rules):
        errors.append("ruleSetVersion does not match the rule library")
    expected = scope_digest(plan["snapshotId"], plan["profileId"], plan["sourceUnitRefs"],
                            plan["requirementRefs"], plan["caseRefs"], plan["ruleSetVersion"])
    if plan["scopeDigest"] != expected:
        errors.append("scopeDigest does not match plan scope")
    if plan["id"] != "RP-" + expected[:16]:
        errors.append("id does not match plan scope")
    if set(plan["sourceUnitRefs"]) & set(plan["requirementRefs"]):
        errors.append("source unit and requirement IDs must be distinct")
    return errors


def issue_target_keys(plan, rules=RULES, applicability=None, case_scoped_rules=(),
                      expectation_scoped_rules=(), expectations=None):
    """Core-issued keys: target x rule x profile (x case, or x case x expectation).

    applicability maps (targetId, ruleId) to applicable/not_applicable; anything
    absent is "unknown" and still gets a key so nothing is silently dropped.
    Which rules are case/expectation scoped is the caller's decision (docs do not
    state it). expectations maps caseRef to its expectation refs and is required
    for every case when expectation_scoped_rules is given.
    """
    errors = validate_plan(plan, rules)
    if errors:
        raise ValueError("; ".join(errors))
    applicability = applicability or {}
    scoped = set(case_scoped_rules)
    exp_scoped = set(expectation_scoped_rules)
    known = {r["id"] for r in rules}
    unknown_rules = (scoped | exp_scoped) - known
    if unknown_rules:
        raise ValueError("unknown scoped rules: " + ",".join(sorted(unknown_rules)))
    if scoped & exp_scoped:
        raise ValueError("a rule cannot be both case-scoped and expectation-scoped")
    targets = set(plan["sourceUnitRefs"] + plan["requirementRefs"])
    for pair, value in applicability.items():
        if (not isinstance(pair, tuple) or len(pair) != 2 or pair[0] not in targets or pair[1] not in known
                or value not in ("applicable", "not_applicable", UNKNOWN)):
            raise ValueError("applicability refers to an invalid target or rule")
    if (scoped or exp_scoped) and not plan["caseRefs"]:
        raise ValueError("case-scoped rules require caseRefs")
    pairs = []
    if exp_scoped:
        expectations = expectations or {}
        extra = set(expectations) - set(plan["caseRefs"])
        if extra:
            raise ValueError("expectations for cases outside the plan: " + ",".join(sorted(extra)))
        for case in plan["caseRefs"]:
            refs = expectations.get(case)
            if (not isinstance(refs, (list, tuple)) or not refs or len(set(refs)) != len(refs)
                    or any(not isinstance(x, str) or not x for x in refs)):
                raise ValueError("expectation-scoped rules need unique expectation refs for case " + case)
            pairs += [(case, x) for x in sorted(refs)]
    keys = []
    for target in plan["sourceUnitRefs"] + plan["requirementRefs"]:
        for rule in sorted(rules, key=lambda r: r["id"]):
            state = applicability.get((target, rule["id"]), UNKNOWN)
            if state not in ("applicable", "not_applicable", UNKNOWN):
                raise ValueError("invalid applicability " + repr(state))
            if rule["id"] in exp_scoped:
                scopes = pairs
            elif rule["id"] in scoped:
                scopes = [(c, None) for c in plan["caseRefs"]]
            else:
                scopes = [(None, None)]
            for case, expectation in scopes:
                key = {"planId": plan["id"], "targetId": target, "ruleId": rule["id"],
                       "profileId": plan["profileId"], "applicability": state}
                if case is not None:
                    key["caseRef"] = case
                if expectation is not None:
                    key["expectationRef"] = expectation
                key["keyId"] = digest({k: v for k, v in key.items() if k != "applicability"})
                keys.append(key)
    return keys


def accept_model_key(key, issued):
    """A key proposed by a model is accepted only if Core issued it."""
    return (not _errors("reviewTargetKey", key)
            and any(key == issued_key for issued_key in issued))


def reusable(prior, plan):
    """A prior judgement is reused only under the identical rule set and scope."""
    return (isinstance(prior, dict) and isinstance(plan, dict)
            and all(isinstance(plan.get(k), str) and bool(plan[k]) and prior.get(k) == plan[k]
                    for k in ("snapshotId", "profileId", "ruleSetVersion", "scopeDigest")))


# 80章 7.2: FindingCandidate の正規化。判定は候補であり、欠落の確定ではない。
CLASSIFICATIONS = ('missing_candidate', 'conflict_candidate', 'ambiguous',
                   'incomplete_search', 'no_finding_candidate', 'not_applicable_candidate')
_TEXT = ('targetKey', 'ruleId', 'rationale', 'proposedDisposition')
_LISTS = ('affectedRefs', 'sourceAnchorRefs', 'missingUnits', 'alternativeInterpretations')
_COUNTEREXAMPLE = ('precondition', 'action', 'timing', 'expectedDifference', 'basis')
_DEFINITIVE = ('missing_candidate', 'conflict_candidate', 'no_finding_candidate',
               'not_applicable_candidate')


def _blank(value):
    return not isinstance(value, str) or not value.strip()


def _lacks_completion(rule_id, rules):
    rule = next((x for x in rules if x['id'] == rule_id), None)
    return rule is None or rule['completion'] == UNKNOWN


def normalize_finding(raw, *, known_anchors=None, issued_keys=None, plan=None, rules=RULES, fetched_units=None):
    """Return {'ok', 'finding', 'errors'}. 不正入力は拒否し、根拠不足は弱い分類へ下げる。

    issued_keys/plan を渡すと Core 発行キー・版・profile を検証する。
    """
    errors = []
    if not isinstance(raw, dict):
        return {'ok': False, 'finding': None, 'errors': ['finding must be an object']}
    for key in _TEXT:
        if _blank(raw.get(key)):
            errors.append(key + ' is required')
    for key in _LISTS:
        if not isinstance(raw.get(key), list):
            errors.append(key + ' must be a list')
        elif any(_blank(value) for value in raw[key]):
            errors.append(key + ' must contain nonempty strings')
        elif len(set(raw[key])) != len(raw[key]):
            errors.append(key + ' must not contain duplicate references')
    classification = raw.get('classification')
    if classification not in CLASSIFICATIONS:
        errors.append('unknown classification: ' + repr(classification))
    scope = raw.get('searchScope')
    if scope is not None and not isinstance(scope, dict):
        errors.append('searchScope must be an object')
    scope_units = None
    if isinstance(scope, dict):
        scope_units = scope.get('units', scope.get('sourceUnitRefs'))
        if scope_units is not None and (not isinstance(scope_units, list)
                or any(_blank(u) for u in scope_units)):
            errors.append('searchScope units must be a list of nonempty references')
        elif scope_units is not None and len(set(scope_units)) != len(scope_units):
            errors.append('searchScope units must be unique')
    example = raw.get('counterexample')
    if example is not None:
        if not isinstance(example, dict):
            errors.append('counterexample must be an object')
        else:
            errors.extend('counterexample.' + key + ' is required'
                          for key in _COUNTEREXAMPLE if _blank(example.get(key)))
    anchors = raw.get('sourceAnchorRefs')
    if known_anchors is not None and isinstance(anchors, list):
        errors.extend('sourceAnchorRef not found: ' + str(ref)
                      for ref in anchors if not any(ref == known for known in known_anchors))
    if errors:
        return {'ok': False, 'finding': None, 'errors': errors}

    issued = None
    if issued_keys is not None:
        issued = next((k for k in issued_keys if k.get('keyId') == raw['targetKey']), None)
        if issued is None:
            errors.append('targetKey not issued by Core')
        elif issued['ruleId'] != raw['ruleId']:
            errors.append('ruleId does not match the issued target key')
    if plan is not None:
        errors.extend(validate_plan(plan, rules))
        if issued is not None and (issued['planId'] != plan['id']
                                   or issued['profileId'] != plan['profileId']):
            errors.append('target key belongs to another plan or profile')
        if not errors and scope_units is not None:
            errors.extend('searchScope unit outside plan: ' + u for u in scope_units
                          if u not in plan['sourceUnitRefs'])
    if errors:
        return {'ok': False, 'finding': None, 'errors': errors}

    effective, reasons = classification, []
    missing = list(raw['missingUnits'])
    if fetched_units is not None and scope_units is not None:
        fetched = set(fetched_units)
        missing = list(dict.fromkeys(missing + [u for u in scope_units if u not in fetched]))
    state = issued['applicability'] if issued else None
    rule = next((x for x in rules if x['id'] == raw['ruleId']), None)
    if missing:
        effective = 'incomplete_search'
        reasons.append('missingUnits not retrieved; finding is not asserted')
    elif rule is not None and rule['completion'] == UNKNOWN and classification in _DEFINITIVE:
        effective = 'incomplete_search'
        reasons.append('rule has no completion criteria in docs/80; finding is not asserted')
    elif state == UNKNOWN and classification in _DEFINITIVE:
        effective = 'incomplete_search'
        reasons.append('applicability unknown; finding is not asserted')
    elif state == 'not_applicable' and classification in ('missing_candidate', 'conflict_candidate'):
        effective = 'ambiguous'
        reasons.append('rule is not applicable to the target; finding is unconfirmed')
    elif state == 'applicable' and classification == 'not_applicable_candidate':
        effective = 'ambiguous'
        reasons.append('rule is applicable to the target; not_applicable is unconfirmed')
    elif (not scope or scope_units == [] or (fetched_units is not None and scope_units is None)) and classification in _DEFINITIVE:
        effective = 'incomplete_search'
        reasons.append('searchScope unknown; finding is not asserted')
    elif classification == 'conflict_candidate' and example is None:
        effective = 'ambiguous'
        reasons.append('conflict without counterexample is unconfirmed')
    elif classification == 'missing_candidate' and not raw['sourceAnchorRefs']:
        effective = 'incomplete_search'
        reasons.append('no source anchor for missing_candidate')
    finding = {key: raw[key] for key in _TEXT + _LISTS}
    finding.update(classification=effective, searchScope=scope or None, missingUnits=missing, confirmed=False)
    if example is not None:
        finding['counterexample'] = dict(example)
    if effective != classification:
        finding['requestedClassification'] = classification
        finding['downgradeReasons'] = reasons
        finding['requestedDisposition'] = raw['proposedDisposition']
        finding['proposedDisposition'] = UNKNOWN
    finding['determination'] = UNKNOWN if effective in ('incomplete_search', 'ambiguous') else 'candidate'
    return {'ok': True, 'finding': finding, 'errors': []}


# 80章 7.3: 二段レビュー(独立A/B、和集合統合)。
CLASSES = CLASSIFICATIONS
FINDING_KEYS = ('targetKey', 'ruleId', 'classification', 'affectedRefs', 'sourceAnchorRefs',
                'searchScope', 'missingUnits', 'rationale')
PEER_KEYS = frozenset({'peerResult', 'peerFindings', 'peerConclusion', 'selfAssessment',
                       'aResult', 'aFindings', 'aConclusion', 'confidence'})


class ReviewError(ValueError):
    pass


def reviewer_input(role, target_key, rule_id, source_units, allowed_materials, *, extra=None):
    """Same input for A and B; peer conclusions are refused and recorded in the manifest."""
    extra = dict(extra or {})
    leaked = sorted(k for k in extra if _peer_key(k))
    if leaked:
        raise ReviewError('peer conclusion must not reach reviewer: ' + ','.join(leaked))
    if extra:
        raise ReviewError('unknown reviewer input: ' + ','.join(sorted(extra)))
    if role not in ('A', 'B'):
        raise ReviewError('unknown role')
    units = list(source_units)
    materials = sorted(allowed_materials)
    payload = {'targetKey': target_key, 'ruleId': rule_id, 'sourceUnits': units,
               'allowedMaterials': materials}
    manifest = {'role': role, 'inputKeys': sorted(payload), 'peerConclusionIncluded': False,
                'sourceUnits': list(units), 'allowedMaterials': list(materials), 'inputDigest': digest(payload)}
    return payload, manifest


def _peer_key(key):
    normalize = lambda s: s.replace('_', '').replace('-', '').lower()
    return normalize(key) in {normalize(k) for k in PEER_KEYS}


def reviewer_manifest(role, target_key=None, rule_id=None, source_units=(), allowed_materials=(),
                      **peer):
    """Input manifest for a reviewer; any peer conclusion passed in is dropped and only its key name recorded."""
    if role not in ('A', 'B'):
        raise ReviewError('unknown role')
    dropped = sorted(k for k in peer if _peer_key(k))
    if len(dropped) != len(peer):
        raise ReviewError('unknown reviewer input: ' + ','.join(sorted(set(peer) - set(dropped))))
    return {'role': role, 'targetKey': target_key, 'ruleId': rule_id,
            'sourceUnits': list(source_units), 'allowedMaterials': sorted(allowed_materials),
            'peerConclusionIncluded': False, 'droppedPeerInputs': dropped}


def classify_search_result(missing_units=()):
    """Unretrieved units mean the search is incomplete; only a full search may say no_finding_candidate."""
    return {'classification': 'incomplete_search' if missing_units else 'no_finding_candidate',
            'missingUnits': list(missing_units)}


def review_spec_text(text, *, complete=True, rules=RULES):
    """Review supplied FIFO specification text for explicit boundary rules."""
    from ai_spec_review_text import review_fifo_text
    out = []
    for f in review_fifo_text(text, complete=complete):
        if f['classification'] in _DEFINITIVE and _lacks_completion(f['ruleId'], rules):
            f = dict(f, classification='incomplete_search', requestedClassification=f['classification'],
                     determination=UNKNOWN)
        out.append(dict(f, confirmed=False, determination=f.get('determination',
                        UNKNOWN if f['classification'] in ('incomplete_search', 'ambiguous') else 'candidate')))
    return out


def merge_reviewer_findings(a_findings, b_findings):
    """Union of A and B keyed by (targetKey, ruleId, affectedRefs); one-sided findings are kept."""
    merged = {}
    for side, findings in (('A', a_findings), ('B', b_findings)):
        for f in findings:
            key = (f['targetKey'], f.get('ruleId'), tuple(sorted(f.get('affectedRefs', ()))))
            entry = merged.setdefault(key, {'targetKey': f['targetKey'], 'ruleId': f.get('ruleId'),
                                            'reportedBy': [], 'findings': []})
            if side not in entry['reportedBy']:
                entry['reportedBy'].append(side)
            entry['findings'].append(dict(f, side=side))
    return list(merged.values())


def normalize_reviewer_finding(finding, rules=RULES):
    if not isinstance(finding, dict):
        raise ReviewError('finding must be an object')
    missing = [k for k in FINDING_KEYS if k not in finding]
    if missing:
        raise ReviewError('finding lacks ' + ','.join(missing))
    cls = finding['classification']
    if cls not in CLASSES:
        raise ReviewError('unknown classification: %s' % (cls,))
    for field in ('targetKey', 'ruleId', 'rationale'):
        if _blank(finding[field]):
            raise ReviewError(field + ' must be a nonempty string')
    for field in ('affectedRefs', 'missingUnits'):
        if not isinstance(finding[field], list) or any(_blank(v) for v in finding[field]):
            raise ReviewError(field + ' must be a list of nonempty references')
    anchors = finding['sourceAnchorRefs']
    if not isinstance(anchors, list) or any(
            _blank(a) and not (isinstance(a, dict) and isinstance(a.get('line'), int)
                               and not isinstance(a.get('line'), bool) and a['line'] > 0)
            for a in anchors):
        raise ReviewError('sourceAnchorRefs must contain reference strings or line anchors')
    scope = finding['searchScope']
    if not isinstance(scope, (dict, list)) and scope is not None:
        raise ReviewError('searchScope must be an object, list, or null')
    alternatives = finding.get('alternativeInterpretations', [])
    if not isinstance(alternatives, list) or any(_blank(v) for v in alternatives):
        raise ReviewError('alternativeInterpretations must contain nonempty strings')
    counterexample = finding.get('counterexample')
    if counterexample is not None and (not isinstance(counterexample, dict) or any(
            _blank(counterexample.get(k)) for k in _COUNTEREXAMPLE)):
        raise ReviewError('counterexample must carry ' + ','.join(_COUNTEREXAMPLE))
    requested = cls
    scope_units = scope.get('units', scope.get('sourceUnitRefs')) if isinstance(scope, dict) else scope
    if finding['missingUnits'] or not scope or scope_units == []:
        cls = 'incomplete_search'
    if cls in ('missing_candidate', 'conflict_candidate') and not finding['sourceAnchorRefs']:
        cls = 'incomplete_search'
    if cls == 'conflict_candidate' and counterexample is None:
        cls = 'ambiguous'
    if cls in _DEFINITIVE and _lacks_completion(finding['ruleId'], rules):
        cls = 'incomplete_search'
    allowed = set(FINDING_KEYS) | {'counterexample', 'alternativeInterpretations', 'proposedDisposition'}
    out = {k: v for k, v in finding.items() if k in allowed}
    out.update(classification=cls, affectedRefs=sorted(set(finding['affectedRefs'])), confirmed=False)
    if cls != requested:
        out['requestedClassification'] = requested
    return out


def integrate(a_findings, b_findings, mechanical=(), issued_keys=None, rules=RULES):
    """Union of A and B; same diagnosis is bundled, one-sided findings are kept.

    With issued_keys, a finding whose targetKey Core did not issue (e.g. another plan or profile) is refused.
    """
    issued = {k['keyId']: k for k in issued_keys} if issued_keys is not None else None
    bundles = {}
    for side, findings in (('A', a_findings), ('B', b_findings)):
        for raw in findings:
            f = normalize_reviewer_finding(raw, rules)
            applicability = None
            if issued is not None:
                key = issued.get(f['targetKey'])
                if key is None or key['ruleId'] != f['ruleId']:
                    raise ReviewError('targetKey or ruleId not issued by Core: ' + f['targetKey'])
                applicability = key['applicability']
                if applicability == UNKNOWN and f['classification'] in _DEFINITIVE:
                    f = dict(f, classification='incomplete_search',
                             requestedClassification=f.get('requestedClassification', f['classification']))
            key = (f['targetKey'], f['ruleId'], tuple(f['affectedRefs']))
            b = bundles.setdefault(key, {'targetKey': f['targetKey'], 'ruleId': f['ruleId'],
                                         'affectedRefs': f['affectedRefs'], 'findings': {},
                                         'applicability': applicability})
            side_findings = b['findings'].setdefault(side, [])
            if f not in side_findings:
                side_findings.append(f)
    out = []
    for b in bundles.values():
        sides = sorted(b['findings'])
        classes = sorted({f['classification'] for fs in b['findings'].values() for f in fs})
        anchor_map = {canonical(r): r for fs in b['findings'].values()
                      for f in fs for r in f['sourceAnchorRefs']}
        anchors = [anchor_map[k] for k in sorted(anchor_map)]
        out.append({'targetKey': b['targetKey'], 'ruleId': b['ruleId'], 'affectedRefs': b['affectedRefs'],
                    'reportedBy': sides, 'agreement': 'both' if len(sides) == 2 else 'one_sided',
                    'classifications': classes, 'classificationDisagreement': len(classes) > 1,
                    'sourceAnchorRefs': anchors, 'findings': b['findings'],
                    'proposedDisposition': UNKNOWN if b['applicability'] == UNKNOWN else 'human_review',
                    'autoApproved': False})
    machine = [{'kind': m['kind'], 'evidence': m, 'independentEvidence': True} for m in mechanical]
    return {'bundles': out, 'mechanicalEvidence': machine}


def integrate_independent_reviews(plan, issued_key, source_units, allowed_materials, runs, *, mechanical=(), rules=RULES):
    """Integrate one Core target using independently recorded A/B input manifests.

    A missing reviewer leaves the target pending. An empty findings list is a
    completed response only when its input manifest matches the authorized input.
    """
    errors = validate_plan(plan, rules)
    if errors:
        raise ReviewError('; '.join(errors))
    if _errors('reviewTargetKey', issued_key):
        raise ReviewError('invalid target key')
    key_parts = {k: v for k, v in issued_key.items() if k not in ('keyId', 'applicability')}
    if (issued_key['keyId'] != digest(key_parts) or issued_key['planId'] != plan['id']
            or issued_key['profileId'] != plan['profileId']
            or issued_key['targetId'] not in plan['sourceUnitRefs'] + plan['requirementRefs']
            or issued_key.get('caseRef') is not None and issued_key['caseRef'] not in plan['caseRefs']
            or issued_key['ruleId'] not in {r['id'] for r in rules}
            or issued_key.get('expectationRef') is not None and issued_key.get('caseRef') is None):
        raise ReviewError('target key does not belong to this plan')
    units, materials = list(source_units), list(allowed_materials)
    if (not units or not materials or any(_blank(u) or u not in plan['sourceUnitRefs'] for u in units)
            or len(set(units)) != len(units) or any(_blank(m) for m in materials)
            or len(set(materials)) != len(materials)
            or issued_key['targetId'] in plan['sourceUnitRefs'] and issued_key['targetId'] not in units):
        raise ReviewError('invalid authorized review inputs')
    if not isinstance(runs, dict) or set(runs) - {'A', 'B'}:
        raise ReviewError('review runs must be keyed by A or B')
    findings, manifests, pending = {}, {}, []
    for role in ('A', 'B'):
        run = runs.get(role)
        if run is None:
            pending.append(role)
            findings[role] = []
            continue
        if not isinstance(run, dict) or not isinstance(run.get('findings'), list):
            raise ReviewError(role + ': review findings list required')
        _, expected = reviewer_input(role, issued_key['keyId'], issued_key['ruleId'], units, materials)
        if run.get('manifest') != expected:
            raise ReviewError(role + ': input manifest differs from authorized independent input')
        checked_findings = []
        for f in run['findings']:
            if (not isinstance(f, dict) or f.get('targetKey') != issued_key['keyId']
                    or f.get('ruleId') != issued_key['ruleId']):
                raise ReviewError(role + ': finding belongs to another target')
            f = dict(f)
            scope = f.get('searchScope')
            scope_units = scope.get('units', scope.get('sourceUnitRefs')) if isinstance(scope, dict) else scope
            if scope_units is None and f.get('classification') in _DEFINITIVE:
                # A claim of "all" does not establish which units were searched.
                f['searchScope'] = None
            if isinstance(scope_units, list):
                if any(_blank(u) or u not in plan['sourceUnitRefs'] for u in scope_units):
                    raise ReviewError(role + ': search scope outside plan')
                if isinstance(f.get('missingUnits'), list) and all(not _blank(u) for u in f['missingUnits']):
                    f['missingUnits'] = list(dict.fromkeys(f['missingUnits']
                        + [u for u in plan['sourceUnitRefs'] if u not in units]
                        + [u for u in scope_units if u not in units]))
            checked_findings.append(f)
        manifests[role] = expected
        findings[role] = checked_findings
    result = integrate(findings['A'], findings['B'], mechanical, issued_keys=[issued_key], rules=rules)
    unretrieved = [u for u in plan['sourceUnitRefs'] if u not in units]
    return dict(result, manifests=manifests, pendingReviewers=pending, unretrievedUnits=unretrieved,
                state='partial' if pending or unretrieved else 'awaiting_human_review', autoApproved=False)


RUN_KEYS = ('inputDigest', 'modelVersion', 'promptVersion', 'attempt', 'outputRef', 'diagnostics')


def run_two_stage(plan, keys, reviewer_a, reviewer_b, target_key, rule_id, source_units,
                  allowed_materials, rules=RULES):
    """Run A and B on the same input. Each reviewer is a callable that receives only the payload."""
    if validate_plan(plan, rules):
        raise ReviewError('plan does not match the rule library')
    keys = list(keys)
    key = next((k for k in keys if k['keyId'] == target_key and k['ruleId'] == rule_id
                and k['planId'] == plan['id']), None)
    if key is None:
        raise ReviewError('target key not issued for this plan: ' + str(target_key))
    # Materialize iterators once and validate the scope before either reviewer runs.
    source_units, allowed_materials = list(source_units), list(allowed_materials)
    integrate_independent_reviews(plan, key, source_units, allowed_materials, {}, rules=rules)
    payload_a, manifest_a = reviewer_input('A', target_key, rule_id, source_units, allowed_materials)
    payload_b, manifest_b = reviewer_input('B', target_key, rule_id, source_units, allowed_materials)
    if manifest_a['inputDigest'] != manifest_b['inputDigest']:
        raise ReviewError('A and B inputs differ')
    a_findings = list(reviewer_a(payload_a))
    b_findings = list(reviewer_b(payload_b))
    integration = integrate_independent_reviews(plan, key, source_units, allowed_materials, {
        'A': {'manifest': manifest_a, 'findings': list(a_findings)},
        'B': {'manifest': manifest_b, 'findings': list(b_findings)},
    }, rules=rules)
    return {'inputDigest': manifest_a['inputDigest'], 'manifests': [manifest_a, manifest_b],
            'integration': integration}


def save_review_queue(path, plan, keys, done=(), findings=(), run=None):
    """Persist the review queue (target key x status), findings and run metadata under the plan identity."""
    done = set(done)
    if run is not None and set(run) != set(RUN_KEYS):
        raise ReviewError('run metadata must carry ' + ','.join(RUN_KEYS))
    queue = {k: plan[k] for k in ('id', 'snapshotId', 'profileId', 'ruleSetVersion', 'scopeDigest')}
    queue['items'] = [{'keyId': k['keyId'], 'status': 'done' if k['keyId'] in done else 'pending'}
                      for k in keys]
    queue['findings'] = list(findings)
    queue['run'] = run
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(queue, ensure_ascii=False, sort_keys=True), 'utf8')
    tmp.replace(path)


def resume_review_queue(path, plan, keys):
    """Reload an interrupted queue. Refused if the plan/rule set changed; issued keys missing from the file are re-queued as pending."""
    queue = json.loads(Path(path).read_text('utf8'))
    if not reusable(queue, plan):
        raise ReviewError('saved queue was made under another snapshot/profile/rule set/scope')
    status = {i['keyId']: i['status'] for i in queue['items']}
    items = [{'keyId': k['keyId'], 'status': status.get(k['keyId'], 'pending')} for k in keys]
    return {'items': items, 'pending': [i['keyId'] for i in items if i['status'] != 'done'],
            'findings': queue.get('findings', []), 'run': queue.get('run')}


def budget_slice(keys, done, budget):
    """Take at most budget pending keys in issued order; leftovers keep the run partial."""
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 0:
        raise ReviewError('budget must be a non-negative integer')
    done = set(done)
    pending = [k['keyId'] for k in keys if k['keyId'] not in done]
    remaining = pending[budget:]
    return {'status': 'partial' if remaining else 'complete',
            'batch': pending[:budget], 'remaining': remaining}


def validate_finding_evidence(finding, spec):
    """Errors for a finding whose evidence is absent from the spec or whose version differs. [] means usable."""
    if not isinstance(finding, dict) or not isinstance(spec, dict):
        return ['finding and specification must be objects']
    errors = []
    if not spec.get('snapshotId') or finding.get('snapshotId') != spec.get('snapshotId'):
        errors.append('snapshot version mismatch')
    if spec.get('profileId') is not None and finding.get('profileId') != spec.get('profileId'):
        errors.append('profile version mismatch')
    if not isinstance(spec.get('text'), str):
        return errors + ['specification text unavailable']
    lines = spec['text'].splitlines()
    refs = finding.get('sourceAnchorRefs')
    if not isinstance(refs, list) or not refs:
        return errors + ['source anchors unavailable']
    for ref in refs:
        line = ref.get('line') if isinstance(ref, dict) else None
        if isinstance(line, bool) or not isinstance(line, int) or not 1 <= line <= len(lines):
            errors.append('source anchor not found: ' + repr(ref))
        elif 'text' in ref and (not isinstance(ref['text'], str)
                                or ref['text'].strip() != lines[line - 1].strip()):
            errors.append('source anchor text mismatch: ' + repr(ref))
    return errors


def register_candidate(finding):
    """Register an AI finding as a candidate only; approval fields are never taken from the input."""
    c = {k: v for k, v in finding.items() if k not in (
        'status', 'approvedBy', 'approvedAt', 'approved', 'confirmed', 'reviewState', 'reviewActor', 'autoApproved')}
    c.update(status='candidate', approvedBy=None, approvedAt=None, autoApproved=False, confirmed=False)
    if c.get('proposedDisposition') in ('approved', 'passed', 'accepted'):
        c['proposedDisposition'] = 'human_review'
    return c


def falsification_outcome(bundle, falsification_succeeded, record=None):
    """Failed falsification never rejects the candidate; it goes to human review."""
    if not isinstance(falsification_succeeded, bool):
        raise ReviewError('falsification outcome must be a boolean')
    if record is not None and (not isinstance(record, dict) or not record
                               or any(_blank(v) for v in record.values())):
        raise ReviewError('falsification record must have nonblank fields')
    bundle = dict(bundle)
    bundle['falsification'] = 'succeeded' if falsification_succeeded else 'failed'
    bundle['falsificationRecord'] = None if record is None else dict(record)
    bundle['proposedDisposition'] = 'human_review'
    bundle['autoRejected'] = False
    return bundle


def review_verdict(reviewed_digest, current_digest, *, human_approved=False, revised_by_ai=False):
    """Pass requires human approval on the unchanged input; AI edits cannot create a pass."""
    if _blank(reviewed_digest) or _blank(current_digest):
        return 'unknown'
    if revised_by_ai or current_digest != reviewed_digest:
        return 'stale' if human_approved else 'unknown'
    return 'passed' if human_approved is True else 'unknown'
