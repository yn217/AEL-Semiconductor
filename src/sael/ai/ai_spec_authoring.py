"""AI spec authoring: input/output contract (docs/79 7.1), chapter template (79章 7.2), processing order and refutation rules (docs/79 7.3). Candidate types only; not canonical records (sidecar candidates only)."""
import hashlib
import json
import re

DECISION_STATUSES = ('open', 'proposed', 'decided', 'deferred')
ORIGINS = ('source_extraction', 'design_proposal')
REVIEW_STATES = ('draft', 'in_review', 'needs_changes', 'approved')
FIELD_STATES = ('stated', 'proposed', 'unknown')
CANDIDATE_FIELDS = ('statement', 'subject', 'condition', 'trigger', 'expectation', 'sideEffects',
                    'retention', 'exceptions', 'timing', 'acceptance')
PLAN_FIELDS = ('id', 'snapshotId', 'profileId', 'componentRef', 'sourceManifestRef',
               'chapterTemplateVersion', 'terminologyDigest')
_TRANSITIONS = {
    'open': {'proposed', 'deferred', 'decided'},
    'proposed': {'open', 'deferred', 'decided'},
    'deferred': {'open', 'proposed', 'decided'},
    'decided': set(),
}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _text_list(value):
    return isinstance(value, list) and all(_text(v) for v in value)


def _object(value, name, errors):
    if not isinstance(value, dict):
        errors.append(f'{name}: object required')
        return False
    return True


def validate_plan(plan):
    errors = []
    if not _object(plan, 'plan', errors):
        return errors
    for key in PLAN_FIELDS:
        if not _text(plan.get(key)):
            errors.append(f'plan.{key}: non-empty string required')
    rev = plan.get('revision')
    if isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
        errors.append('plan.revision: integer >= 1 required')
    if not _text_list(plan.get('taskRefs')):
        errors.append('plan.taskRefs: list of non-empty strings required')
    elif len(set(plan['taskRefs'])) != len(plan['taskRefs']):
        errors.append('plan.taskRefs: duplicate task references')
    return errors


def plan_mismatches(plan, *, snapshot_id, profile_id):
    errors = []
    if plan.get('snapshotId') != snapshot_id:
        errors.append('plan.snapshotId: differs from current snapshot')
    if plan.get('profileId') != profile_id:
        errors.append('plan.profileId: differs from current profile')
    return errors


def validate_requirement_candidate(candidate, name='candidate'):
    errors = []
    if not _object(candidate, name, errors):
        return errors
    if not _text(candidate.get('id')):
        errors.append(f'{name}.id: non-empty string required')
    origin = candidate.get('origin')
    if origin not in ORIGINS:
        errors.append(f'{name}.origin: one of {ORIGINS} required')
    refs = candidate.get('sourceRefs')
    if not _text_list(refs):
        errors.append(f'{name}.sourceRefs: list of non-empty strings required')
        refs = []
    if origin == 'source_extraction' and not refs:
        errors.append(f'{name}.sourceRefs: source_extraction requires source unit citations')
    for key in CANDIDATE_FIELDS:
        field = candidate.get(key)
        if not isinstance(field, dict):
            errors.append(f'{name}.{key}: {{state, value?}} required (use state=unknown if not determined)')
            continue
        state = field.get('state')
        if state not in FIELD_STATES:
            errors.append(f'{name}.{key}.state: one of {FIELD_STATES} required')
        elif state == 'unknown':
            if field.get('value') not in (None, ''):
                errors.append(f'{name}.{key}: unknown must not carry a value')
        elif not _text(field.get('value')):
            errors.append(f'{name}.{key}.value: required unless state=unknown')
        elif origin == 'design_proposal' and state == 'stated':
            errors.append(f'{name}.{key}: design_proposal must not confirm a value (state=stated)')
        elif origin == 'source_extraction' and state == 'proposed':
            errors.append(f'{name}.{key}: source_extraction must not carry proposed values')
        elif state == 'stated' and not refs:
            errors.append(f'{name}.{key}: stated value needs sourceRefs')
    return errors


def validate_decision(item, name='decision'):
    errors = []
    if not _object(item, name, errors):
        return errors
    for key in ('id', 'question'):
        if not _text(item.get(key)):
            errors.append(f'{name}.{key}: non-empty string required')
    for key in ('alternatives', 'affectedRequirementRefs', 'affectedCaseRefs'):
        if not _text_list(item.get(key)):
            errors.append(f'{name}.{key}: list of non-empty strings required')
    status = item.get('status')
    if status not in DECISION_STATUSES:
        errors.append(f'{name}.status: one of {DECISION_STATUSES} required')
    if status == 'decided':
        actor = item.get('decisionActor')
        if not (isinstance(actor, dict) and actor.get('kind') == 'designer' and _text(actor.get('id'))):
            errors.append(f'{name}.decisionActor: designer {{kind, id}} required when decided')
    elif item.get('decisionActor') is not None:
        errors.append(f'{name}.decisionActor: only allowed when decided')
    if 'rationale' in item and not _text(item['rationale']):
        errors.append(f'{name}.rationale: non-empty string when present')
    return errors


class DecisionActorError(PermissionError, ValueError):
    pass


def transition_decision(item, new_status, actor=None, *, rationale=None):
    """Return a new DecisionItem; decided only with a designer actor.

    Items carrying a status are fully validated (designer {kind, id} actor); bare items are transitioned leniently.
    """
    if new_status not in DECISION_STATUSES:
        raise ValueError(f'unknown status: {new_status}')
    if new_status == 'decided' and not actor:
        raise DecisionActorError('decided requires designer decision actor')
    if new_status != 'decided' and actor is not None:
        raise ValueError('decision actor is only allowed for a decided item')
    if 'status' not in item:
        if new_status == 'decided' and not (isinstance(actor, dict) and actor.get('kind') == 'designer' and _text(actor.get('id'))):
            raise DecisionActorError('decided requires a designer decision actor')
        result = dict(item, status=new_status)
        if actor:
            result['decisionActor'] = actor
        if rationale is not None:
            result['rationale'] = rationale
        return result
    errors = validate_decision(item)
    if errors:
        raise ValueError('; '.join(errors))
    old = item['status']
    if new_status not in _TRANSITIONS[old]:
        raise ValueError(f'transition {old} -> {new_status} not allowed')
    result = {k: v for k, v in item.items() if k != 'decisionActor'}
    result['status'] = new_status
    if rationale is not None:
        result['rationale'] = rationale
    if new_status == 'decided':
        result['decisionActor'] = actor
    errors = validate_decision(result)
    if errors:
        raise ValueError('; '.join(errors))
    return result


def decision_register(chapters):
    """Collect chapter decisions without treating a proposal or deferral as a decision."""
    entries, conflicts, diagnostics = {}, set(), []
    for chapter_key, chapter in chapters.items():
        if not isinstance(chapter, dict):
            continue
        decisions = chapter.get('decisions', [])
        if not isinstance(decisions, list):
            diagnostics.append(f'{chapter_key}: decisions must be a list')
            continue
        for item in decisions:
            errors = validate_decision(item)
            if errors:
                diagnostics.extend(f'{chapter_key}: {error}' for error in errors)
                continue
            ident = item['id']
            if ident in entries:
                if entries[ident]['decision'] != item:
                    conflicts.add(ident)
                entries[ident]['chapterRefs'].append(chapter_key)
            else:
                entries[ident] = dict(decision=item, chapterRefs=[chapter_key])
    diagnostics.extend(f'{ident}: conflicting decision records' for ident in sorted(conflicts))
    unresolved = [ident for ident, entry in entries.items()
                  if ident in conflicts or entry['decision']['status'] != 'decided']
    return dict(entries=entries, unresolved=unresolved, conflicts=sorted(conflicts), diagnostics=diagnostics,
                complete=not unresolved and not diagnostics)


def validate_chapter_draft(draft):
    errors = []
    if not _object(draft, 'draft', errors):
        return errors
    for key in ('id', 'chapterKey'):
        if not _text(draft.get(key)):
            errors.append(f'draft.{key}: non-empty string required')
    ref, digest = draft.get('baseArtifactRef'), draft.get('baseDigest')
    if (ref is None) != (digest is None):
        errors.append('draft.baseArtifactRef/baseDigest: both or neither')
    for key, value in (('baseArtifactRef', ref), ('baseDigest', digest)):
        if value is not None and not _text(value):
            errors.append(f'draft.{key}: non-empty string when present')
    for key in ('sections', 'requirementCandidates', 'decisions'):
        if not isinstance(draft.get(key), list):
            errors.append(f'draft.{key}: list required')
    for key in ('unresolvedRefs', 'sourceUnitRefs'):
        if not _text_list(draft.get(key)):
            errors.append(f'draft.{key}: list of non-empty strings required')
    if draft.get('reviewState') not in REVIEW_STATES:
        errors.append(f'draft.reviewState: one of {REVIEW_STATES} required')
    if draft.get('reviewState') == 'approved':
        actor = draft.get('reviewActor')
        if not isinstance(actor, dict) or actor.get('kind') != 'designer' or not _text(actor.get('id')):
            errors.append('draft.reviewActor: designer required for approval')
    for i, cand in enumerate(draft.get('requirementCandidates') if isinstance(draft.get('requirementCandidates'), list) else []):
        errors += validate_requirement_candidate(cand, f'requirementCandidates[{i}]')
    for i, dec in enumerate(draft.get('decisions') if isinstance(draft.get('decisions'), list) else []):
        errors += validate_decision(dec, f'decisions[{i}]')
    for key, items in (('requirementCandidates', draft.get('requirementCandidates')), ('decisions', draft.get('decisions'))):
        ids = [x.get('id') for x in items if isinstance(x, dict) and _text(x.get('id'))] if isinstance(items, list) else []
        if len(ids) != len(set(ids)):
            errors.append(f'draft.{key}: duplicate ids')
    return errors


# 79章 7.2 章テンプレート: 章ごとの必須確認項目の判定と章タスク/参照循環の処理。
TEMPLATE_VERSION = "79-7.2-v0.20"

CHAPTER_TEMPLATE = {
    "scope": ("機能範囲", "非対象", "前提", "依存IP"),
    "interface": ("信号", "幅", "方向", "domain", "protocol"),
    "configuration": ("parameter", "合法範囲", "構成差"),
    "normal": ("要求", "受付", "開始", "完了", "応答"),
    "state_resource": ("状態", "遷移", "資源割当/解放", "保持"),
    "interaction": ("同時", "順序", "重複", "優先", "同一/異資源"),
    "reset_error": ("初期化", "動作中介入", "回復", "禁止刺激"),
    "timing_performance": ("sample/post", "latency", "帯域", "測定条件"),
    "verification": ("受入条件", "観測", "検証義務", "未決"),
}

CONFIRMED, NOT_APPLICABLE, UNKNOWN, INVALID = "confirmed", "not_applicable", "unknown", "invalid"


def _stripped(value):
    return value.strip() if isinstance(value, str) else ""


def judge_item(entry, source_unit_ids=None):
    """項目1件の判定。根拠・理由が足りなければ確定扱いにしない。"""
    if not isinstance(entry, dict):
        return {"status": UNKNOWN, "diagnostics": ["no_judgement"]}
    status = entry.get("status")
    if status == NOT_APPLICABLE:
        if not _stripped(entry.get("reason")):
            return {"status": INVALID, "diagnostics": ["not_applicable_without_reason"]}
        return {"status": NOT_APPLICABLE, "reason": _stripped(entry["reason"]), "diagnostics": []}
    if status == CONFIRMED:
        refs = entry.get('sourceUnitRefs')
        if not _text_list(refs) or not refs:
            return {"status": INVALID, "diagnostics": ["confirmed_without_source_ref"]}
        if source_unit_ids is not None and any(ref not in source_unit_ids for ref in refs):
            return {"status": INVALID, "diagnostics": ["source_ref_not_in_inventory"]}
        if isinstance(source_unit_ids, dict) and any(
                isinstance(source_unit_ids[ref], dict) and source_unit_ids[ref].get("fetched") is not True
                for ref in refs):
            return {"status": UNKNOWN, "diagnostics": ["source_not_fetched"]}
        return {"status": CONFIRMED, "sourceUnitRefs": refs, "diagnostics": []}
    return {"status": UNKNOWN, "diagnostics": ["unresolved" if status in (None, "tbd", UNKNOWN) else "unsupported_status"]}


def judge_chapter(chapter_key, draft=None, source_unit_ids=None):
    """章の状態。章draftが存在するだけでは confirmed にしない。"""
    if chapter_key not in CHAPTER_TEMPLATE:
        raise ValueError(f"unknown chapter key: {chapter_key!r}")
    required = CHAPTER_TEMPLATE[chapter_key]
    items_in = draft.get("items") if isinstance(draft, dict) else None
    items_in = items_in if isinstance(items_in, dict) else {}
    items = {name: judge_item(items_in.get(name), source_unit_ids) for name in required}
    extra = sorted(set(items_in) - set(required))
    statuses = {i["status"] for i in items.values()}
    if draft is None:
        state = "unjudged"
    elif INVALID in statuses:
        state = "invalid"
    elif UNKNOWN in statuses:
        state = "unknown"
    else:
        state = "confirmed"
    return {"chapterKey": chapter_key, "state": state, "items": items,
            "draftExists": draft is not None, "unexpectedItems": extra}


def judge_all_chapters(drafts, source_unit_ids=None, applicability=None):
    """AUT-D01: 全9章の適用判断記録。draftのない章も unjudged として必ず載せる。"""
    drafts = drafts or {}
    unknown_keys = sorted(set(drafts) - set(CHAPTER_TEMPLATE))
    chapters = []
    for key in CHAPTER_TEMPLATE:
        decision = (applicability or {}).get(key)
        if isinstance(decision, dict) and decision.get("applicable") is False:
            reason = _stripped(decision.get("reason"))
            chapters.append(dict(chapterKey=key, state=NOT_APPLICABLE if reason else INVALID,
                                 reason=reason, items={}, draftExists=key in drafts, unexpectedItems=[]))
        else:
            chapters.append(judge_chapter(key, drafts.get(key), source_unit_ids))
    complete = all(c["state"] in (CONFIRMED, NOT_APPLICABLE) for c in chapters) and not unknown_keys
    return {"templateVersion": TEMPLATE_VERSION, "chapters": chapters,
            "unknownChapterKeys": unknown_keys, "complete": complete}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf8")).hexdigest()


def build_chapter_tasks(plan, shared_terminology, shared_interface, template_version=TEMPLATE_VERSION):
    """章ごとに独立タスクを作り、用語と共通I/Fの版(digest)を全タスクで同一に固定する。"""
    if template_version != TEMPLATE_VERSION:
        raise ValueError(f"unsupported chapter template version: {template_version!r}")
    applicability = chapter_applicability(plan) if isinstance(plan, dict) else None
    plan_id = plan["id"] if isinstance(plan, dict) else plan
    pinned = {"terminologyDigest": _digest(shared_terminology),
              "sharedInterfaceDigest": _digest(shared_interface),
              "chapterTemplateVersion": template_version}
    return [{"id": f"{plan_id}:{key}", "chapterKey": key, "requiredItems": list(items), **pinned,
             **({"applicability": applicability[key]} if applicability is not None else {})}
            for key, items in CHAPTER_TEMPLATE.items()]


def resolve_cross_references(references):
    """章間参照 {章: [参照先章...]}。循環があっても参照候補は捨てず、循環に関わる章を承認待ちにする。"""
    refs = {k: list(dict.fromkeys(v or [])) for k, v in (references or {}).items()}
    dangling = sorted({t for v in refs.values() for t in v if t not in CHAPTER_TEMPLATE} |
                      {k for k in refs if k not in CHAPTER_TEMPLATE})
    graph = {k: [t for t in v if t in CHAPTER_TEMPLATE] for k, v in refs.items() if k in CHAPTER_TEMPLATE}

    def reachable(start):
        seen, stack = set(), list(graph.get(start, []))
        while stack:
            n = stack.pop()
            if n not in seen:
                seen.add(n)
                stack.extend(graph.get(n, []))
        return seen

    cyclic = sorted(k for k in graph if k in reachable(k))
    def state(k):
        if k in cyclic:
            return "awaiting_approval"
        if any(t not in CHAPTER_TEMPLATE for t in refs[k]):
            return "unknown"
        return "resolved"
    return {"candidates": refs, "cyclicChapters": cyclic,
            "state": {k: state(k) for k in graph},
            "unknownReferences": dangling}


def pin_cross_references(resolution, drafts):
    """Pin each resolvable chapter reference to the digest of its target draft."""
    return {f"{src}->{dst}": {"source": src, "target": dst, "targetDigest": _digest(drafts[dst])}
            for src, targets in resolution["candidates"].items() for dst in targets if dst in drafts}


def stale_references(pins, drafts):
    """Pins whose target draft is missing or changed since pinning."""
    return sorted(key for key, pin in pins.items()
                  if pin["target"] not in drafts or _digest(drafts[pin["target"]]) != pin["targetDigest"])


STAGES = ("inventory", "chapter_assignment", "glossary", "requirement_extraction",
          "decision_tbd_split", "chapter_generation", "reference_type_check",
          "independent_review", "cross_chapter_check", "human_review")
DECISION_STATUS = DECISION_STATUSES
_UNDEFINED_VALUE = re.compile(r"(?<![A-Za-z0-9_])(?:\d*'[sS]?[bBhHdDoO])?[xXzZ?]+(?![A-Za-z0-9_])")


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def next_stage(completed):
    """Stages run strictly in order; returns next stage or None when finished."""
    completed = list(completed)
    if completed != list(STAGES[:len(completed)]):
        raise ValueError("stages must be completed in order without gaps")
    return STAGES[len(completed)] if len(completed) < len(STAGES) else None


def advance(completed, stage):
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage}")
    expected = next_stage(completed)
    if stage != expected:
        raise ValueError(f"stage {stage} requested but {expected} is next")
    return list(completed) + [stage]


def run_stages(handlers, completed=()):
    """Run remaining stages strictly in STAGES order; a failure stops the run and keeps the completed prefix."""
    done = list(completed)
    while (stage := next_stage(done)) is not None:
        handler = handlers.get(stage)
        if handler is None:
            return {"completed": done, "failedStage": stage, "error": "no handler registered"}
        try:
            handler()
        except Exception as exc:
            return {"completed": done, "failedStage": stage, "error": str(exc)}
        done = advance(done, stage)
    return {"completed": done, "failedStage": None, "error": None}


def _is_contract(record):
    return any(key in record for key in CANDIDATE_FIELDS)


def _content(record):
    if _is_contract(record):
        return {k: record[k] for k in ('origin', 'sourceRefs', *CANDIDATE_FIELDS) if k in record}
    return record["text"]


def _content_digest(record):
    return _digest(_content(record)) if _is_contract(record) else digest(_content(record))


def regenerate(approved, candidates):
    """Approved requirement IDs are never replaced; differing content becomes a baseDigest diff."""
    new, changes = [], []
    candidates = list(candidates)
    ids = [c.get('id') for c in candidates]
    if any(not _text(i) for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('candidate ids must be unique and non-empty')
    for cand in candidates:
        rid = cand["id"]
        if rid not in approved:
            new.append(cand)
        elif _is_contract(cand) != _is_contract(approved[rid]):
            raise ValueError(f"{rid}: candidate form differs from approved record")
        elif _content_digest(approved[rid]) != _content_digest(cand):
            change = {"requirementId": rid, "baseDigest": _content_digest(approved[rid]), "state": "proposed"}
            if _is_contract(cand):
                change["proposedFields"] = _content(cand)
            else:
                change["proposedText"] = cand["text"]
            changes.append(change)
    return {"approved": dict(approved), "newCandidates": new, "changeProposals": changes}


def apply_change(approved, change, approver=None):
    rid = change["requirementId"]
    if rid not in approved:
        raise ValueError("unknown requirement")
    if not isinstance(approver, dict) or approver.get('kind') != 'designer' or not _text(approver.get('id')):
        raise PermissionError("change requires human approval")
    if _content_digest(approved[rid]) != change.get("baseDigest"):
        raise ValueError("baseDigest mismatch: stale change")
    out = dict(approved)
    if "proposedFields" in change:
        merged = {**approved[rid], **change["proposedFields"]}
        errors = validate_requirement_candidate(merged, rid)
        if errors:
            raise ValueError("; ".join(errors))
        out[rid] = merged
        return out
    if not _text(change.get('proposedText')):
        raise ValueError('proposed text required')
    out[rid] = {**approved[rid], "text": change["proposedText"]}
    return out


def apply_source_edit(*_args, **_kwargs):
    raise PermissionError("source editing is out of MVP scope (67); sidecar candidates only")


def check_candidate(cand):
    """Return diagnostics; design proposals without source evidence are never confirmed."""
    diags = []
    if cand.get("origin") == "design_proposal":
        if cand.get("state") in ("confirmed", "approved") or cand.get("value_confirmed"):
            diags.append("design_proposal_auto_confirmed")
    elif not cand.get("sourceUnitRefs"):
        diags += ["missing_source_evidence", "unknown"]
    if _UNDEFINED_VALUE.search(cand.get("text", "")) and not cand.get("tbd"):
        diags.append("undefined_x_z_must_stay_tbd")
    return diags


def classify_x_z(text):
    return "TBD" if _UNDEFINED_VALUE.search(text) else "none"


def review_rule_change(existing_rule, alternative, existing_ref, *, decision_id, affected_case_refs):
    """An alternative overriding an existing rule becomes an open design decision."""
    if alternative == existing_rule:
        return {"kind": "none"}
    decision = {"id": decision_id, "question": f"Change existing rule {existing_ref}?",
                "alternatives": [existing_rule, alternative], "affectedRequirementRefs": [existing_ref],
                "affectedCaseRefs": list(affected_case_refs), "status": "open"}
    errors = validate_decision(decision)
    if errors:
        raise ValueError("; ".join(errors))
    return {"kind": "decision", "decision": decision}


def inventory_status(units, expected_ids=None):
    units = list(units)
    ids = [u.get('id') for u in units]
    if any(not _text(i) for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('SourceUnit ids must be present and unique')
    if expected_ids is not None and (not isinstance(expected_ids, (list, tuple, set))
            or any(not _text(i) for i in expected_ids)):
        raise ValueError('Expected SourceUnit IDs')
    pending = [u['id'] for u in units if u.get('fetched') is not True or u.get('diagnostics')
               or ('status' in u and (u['status'] not in ('extracted', 'info_only', 'out_of_scope')
                   or u['status'] == 'out_of_scope' and u.get('reviewed') is not True))]
    missing = sorted(set(expected_ids or ()) - set(ids))
    return {"complete": bool(units) and not pending and not missing, "pending": pending,
            "missingInventory": missing}


def plan_completion(plan, chapter_results, *, source_units=None):
    states = {k: (chapter_results or {}).get(k, {}).get("state") for k in CHAPTER_TEMPLATE}
    units = source_units if source_units is not None else plan.get('sourceUnits')
    inventory = (inventory_status(units, plan.get('sourceUnitRefs')) if isinstance(units, list)
                 else {"complete": False, "pending": [], "missingInventory": []})
    unit_ids = {u.get('id') for u in units} if isinstance(units, list) else set()
    def approved(key):
        result = (chapter_results or {}).get(key) or {}
        actor = result.get('reviewActor') or {}
        return (result.get('state') == 'approved' and isinstance(actor, dict) and actor.get('kind') == 'designer'
                and _text(actor.get('id')) and judge_chapter(key, result, unit_ids)['state'] == CONFIRMED)
    decisions = decision_register(chapter_results or {})
    complete = (not validate_plan(plan) and inventory['complete'] and decisions['complete']
                and all(approved(k) for k in CHAPTER_TEMPLATE))
    return {"complete": complete, "states": states, 'inventory': inventory, 'decisions': decisions}


def resume_run(state, interrupted_after, *, snapshot_id=None, profile_id=None):
    """Resume a partitioned run without silently adding, dropping or mixing targets."""
    if not isinstance(state, dict) or any(not _text_list(state.get(k)) for k in ("targets", "done", "pending")):
        raise ValueError("invalid resume target lists")
    targets, done, pending = (state[k] for k in ("targets", "done", "pending"))
    if any(len(values) != len(set(values)) for values in (targets, done, pending)):
        raise ValueError("duplicate resume target")
    if set(done) & set(pending) or set(done) | set(pending) != set(targets):
        raise ValueError("resume targets must be partitioned into done and pending")
    if snapshot_id is not None or profile_id is not None or "snapshotId" in state or "profileId" in state:
        if not (_text(snapshot_id) and _text(profile_id) and
                (state.get("snapshotId"), state.get("profileId")) == (snapshot_id, profile_id)):
            raise ValueError("resume snapshot/profile mismatch")
    completed = set(done)
    return dict(state, targets=list(targets), done=[t for t in targets if t in completed],
                pending=[t for t in targets if t not in completed], resumedAfter=interrupted_after)


def check_evidence(candidate, source_index, *, snapshot_id=None, profile_id=None):
    digests = candidate.get("sourceDigests") or {}
    errors = []
    for ref in candidate.get("sourceRefs") or []:
        if ref not in source_index:
            errors.append(f"sourceRefs: {ref} not in source index")
        elif not source_index[ref].get('digest') or digests.get(ref) != source_index[ref].get('digest'):
            errors.append(f"sourceDigests: {ref} missing or differs from source digest")
        elif source_index[ref].get('fetched') is False:
            errors.append(f'sourceRefs: {ref} is not fetched')
        elif snapshot_id is not None and source_index[ref].get('snapshotId') != snapshot_id:
            errors.append(f'sourceRefs: {ref} snapshot mismatch')
        elif profile_id is not None and source_index[ref].get('profileId') != profile_id:
            errors.append(f'sourceRefs: {ref} profile mismatch')
    return errors


def chapter_applicability(plan):
    judged = plan.get("chapterApplicability")
    if judged is None:
        judged = {}
    if not isinstance(judged, dict) or any(key not in CHAPTER_TEMPLATE for key in judged):
        raise ValueError("chapterApplicability: unknown chapter or invalid object")
    result = {}
    for key in CHAPTER_TEMPLATE:
        entry = judged.get(key)
        if entry is None:
            result[key] = {"applicable": True, "reason": ""}
            continue
        if not isinstance(entry, dict):
            raise ValueError(f"{key}: applicability object required")
        applicable, reason = entry.get("applicable"), _stripped(entry.get("reason"))
        if not isinstance(applicable, bool) or (not applicable and not reason):
            raise ValueError(f"{key}: applicable bool required; not applicable needs a reason")
        result[key] = {"applicable": applicable, "reason": reason}
    return result


def regenerate_ids(source_units, existing_candidates):
    source_units, existing_candidates = list(source_units), list(existing_candidates)
    if len({u['id'] for u in source_units}) != len(source_units):
        raise ValueError('duplicate source unit')
    if (len({c['sourceUnitId'] for c in existing_candidates}) != len(existing_candidates) or
            len({c['id'] for c in existing_candidates}) != len(existing_candidates)):
        raise ValueError('ambiguous existing candidate identity')
    kept = {c["sourceUnitId"]: c["id"] for c in existing_candidates}
    used = {c["id"] for c in existing_candidates}
    out = []
    for unit in source_units:
        uid = unit["id"]
        if uid not in kept:
            n = 1
            while f"CAND-{n:03d}" in used:
                n += 1
            kept[uid] = f"CAND-{n:03d}"
            used.add(kept[uid])
        out.append({"id": kept[uid], "sourceUnitId": uid, "text": unit["text"]})
    return out


def check_interface_widths(chapter_drafts):
    seen = {}
    for chapter in chapter_drafts:
        for sig in chapter.get("signals") or []:
            if not isinstance(sig, dict) or not _text(sig.get('name')) or sig.get('width') is None:
                continue
            width = sig['width']
            if not isinstance(width, (str, int)) or isinstance(width, bool):
                continue
            seen.setdefault(sig['name'], {}).setdefault(width, set()).add(chapter["chapterKey"])
    return [{"signal": name, "widths": {w: sorted(ch) for w, ch in by_width.items()}}
            for name, by_width in sorted(seen.items()) if len(by_width) > 1]


def diff_digest(diff):
    return _digest(diff)


def apply_source_diff(diff, approvals):
    approved = any(ap.get("diffId") == diff["id"]
                   and _text(diff.get('baseDigest')) and ap.get('baseDigest') == diff['baseDigest']
                   and ap.get('diffDigest') == diff_digest(diff)
                   and (ap.get("actor") or {}).get("kind") == "designer"
                   and _text((ap.get("actor") or {}).get("id"))
                   for ap in approvals)
    return {"applied": approved, "diffId": diff["id"], "scope": "sidecar"}


PENDING_STAGES = ('independent_review', 'human_review')


def evaluate_harness(plan, source_units, drafts, *, snapshot_id, profile_id, reviews=None, references=None,
                     chapter_checks=None, applicability=None, source_manifest=None):
    """Evaluate a pinned candidate package without publishing or approving it.

    reviews: {chapterKey: integrate_reviews result}; missing or partial reviews leave the run pending.
    references: {chapterKey: [target chapterKey, ...]} for the cross-chapter check.
    chapter_checks and applicability are optional sidecar records for the template assessment.
    """
    units, drafts = list(source_units), list(drafts)
    inventory = inventory_status(units, plan.get('sourceUnitRefs'))
    if source_manifest is not None:
        from .authoring_inventory import check_inventory
        check_inventory(source_manifest)
        if (source_manifest['snapshotId'], source_manifest['profileId']) != (snapshot_id, profile_id):
            raise ValueError('source manifest snapshot/profile mismatch')
        manifest_units = {u['id']: u for u in source_manifest['units']}
        inventory = inventory_status(units, list(manifest_units))
        mismatched = [u['id'] for u in units if u['id'] not in manifest_units or
                      u.get('digest') != manifest_units[u['id']].get('digest') or
                      manifest_units[u['id']].get('fetched') is not True]
        inventory.update(mismatched=mismatched, unavailableArtifacts=source_manifest['unavailableArtifacts'])
        inventory['complete'] = inventory['complete'] and not mismatched and source_manifest['complete']
    source_index = {u['id']: u for u in units}
    errors, chapters = [], {}
    try:
        applicability = chapter_applicability(dict(plan, chapterApplicability=applicability)
                                               if applicability is not None else plan)
    except ValueError as exc:
        errors.append(str(exc))
        applicability = {}

    def candidates_of(draft):
        return [c for c in (draft.get('requirementCandidates') or []) if isinstance(c, dict)]

    def inventory_stage():
        for unit in units:
            if unit.get('snapshotId') != snapshot_id or unit.get('profileId') != profile_id:
                errors.append(f"source unit {unit['id']}: snapshot/profile mismatch")
            if unit.get('fetched') is True and not _text(unit.get('digest')):
                errors.append(f"source unit {unit['id']}: digest missing")

    def chapter_assignment_stage():
        errors.extend(plan_mismatches(plan, snapshot_id=snapshot_id, profile_id=profile_id))
        if plan.get('chapterTemplateVersion') != TEMPLATE_VERSION:
            errors.append(f"plan.chapterTemplateVersion: {plan.get('chapterTemplateVersion')!r} differs from {TEMPLATE_VERSION}")
        for draft in drafts:
            key = draft.get('chapterKey')
            if key not in CHAPTER_TEMPLATE or key in chapters:
                errors.append(f'unknown or duplicate chapter: {key}')
                continue
            chapters[key] = draft

    def glossary_stage():
        errors.extend(validate_plan(plan))

    def requirement_extraction_stage():
        for draft in chapters.values():
            for candidate in candidates_of(draft):
                errors.extend(check_evidence(candidate, source_index, snapshot_id=snapshot_id, profile_id=profile_id))

    def decision_tbd_split_stage():
        for draft in chapters.values():
            for candidate in candidates_of(draft):
                for key in CANDIDATE_FIELDS:
                    field = candidate.get(key)
                    if isinstance(field, dict) and field.get('state') in ('stated', 'proposed') \
                            and classify_x_z(str(field.get('value') or '')) == 'TBD':
                        errors.append(f"{candidate.get('id')}.{key}: undefined X/Z must stay unknown (TBD)")

    def chapter_generation_stage():
        for key in CHAPTER_TEMPLATE:
            if key not in chapters and applicability.get(key, {}).get('applicable') is not False:
                errors.append(f'missing chapter draft: {key}')

    def reference_type_check_stage():
        for draft in chapters.values():
            errors.extend(validate_chapter_draft(draft))
            for ref in draft.get("sourceUnitRefs") or []:
                unit = source_index.get(ref)
                if unit is None:
                    errors.append(f"{draft.get('chapterKey')}: source unit {ref} not in inventory")
                elif (unit.get("fetched") is not True or not _text(unit.get("digest")) or
                      (unit.get("snapshotId"), unit.get("profileId")) != (snapshot_id, profile_id)):
                    errors.append(f"{draft.get('chapterKey')}: source unit {ref} is unavailable or stale")

    def independent_review_stage():
        for key in chapters:
            record = (reviews or {}).get(key)
            if record is None or record.get('missingReviewers'):
                raise RuntimeError(f'{key}: awaiting independent review')
            if record.get('state') != 'awaiting_human_review' or record.get('autoApproved') is not False:
                errors.append(f"{key}: independent review state {record.get('state')!r} is not accepted")

    def cross_chapter_check_stage():
        return None

    def human_review_stage():
        raise RuntimeError('awaiting human review')

    pipeline = run_stages({
        'inventory': inventory_stage,
        'chapter_assignment': chapter_assignment_stage,
        'glossary': glossary_stage,
        'requirement_extraction': requirement_extraction_stage,
        'decision_tbd_split': decision_tbd_split_stage,
        'chapter_generation': chapter_generation_stage,
        'reference_type_check': reference_type_check_stage,
        'independent_review': independent_review_stage,
        'cross_chapter_check': cross_chapter_check_stage,
        'human_review': human_review_stage,
    })
    if pipeline['error'] not in (None, 'no handler registered') and pipeline['failedStage'] not in PENDING_STAGES:
        errors.append(f"{pipeline['failedStage']}: {pipeline['error']}")
    # Structural reference problems remain visible while independent review is pending.
    resolution = resolve_cross_references(references or {})
    errors.extend(f'{key}: cyclic chapter reference awaits approval' for key in resolution['cyclicChapters'])
    errors.extend(f'unknown chapter reference: {ref}' for ref in resolution['unknownReferences'])
    checks = {} if chapter_checks is None else chapter_checks
    if not isinstance(checks, dict) or any(k not in CHAPTER_TEMPLATE for k in checks):
        errors.append('chapterChecks: unknown chapter or invalid object')
        checks = {}
    assessment_drafts = {key: dict(draft, items=checks.get(key, draft.get('items')))
                         for key, draft in chapters.items()}
    judgements = judge_all_chapters(assessment_drafts, source_index, applicability)
    decisions = decision_register(chapters)
    errors.extend(decisions['diagnostics'])
    for chapter in judgements['chapters']:
        if chapter['state'] == INVALID:
            errors.append(f"{chapter['chapterKey']}: invalid item judgement")
    unjudged = [c['chapterKey'] for c in judgements['chapters'] if c['state'] in (UNKNOWN, 'unjudged')]
    missing = [key for key in CHAPTER_TEMPLATE if key not in chapters
               and applicability.get(key, {}).get('applicable') is not False]
    widths = check_interface_widths(chapters.values())
    return dict(state='blocked' if errors or not inventory['complete'] or missing or widths else 'awaiting_review',
                inventory=inventory, missingChapters=missing, diagnostics=errors, interfaceConflicts=widths,
                chapterApplicability=applicability, templateAssessment=judgements, decisionRegister=decisions,
                unjudgedChapters=unjudged, published=False,
                pipeline=dict(completed=pipeline['completed'], pendingStage=next_stage(pipeline['completed'])))


if __name__ == '__main__':
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description='Validate a pinned specification authoring candidate package')
    parser.add_argument('package', type=Path)
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--profile', required=True)
    args = parser.parse_args()
    package = json.loads(args.package.read_text(encoding='utf-8'))
    result = evaluate_harness(package['plan'], package['sourceUnits'], package['drafts'],
                              snapshot_id=args.snapshot, profile_id=args.profile,
                              reviews=package.get('reviews'),
                              references=package.get('references'),
                              chapter_checks=package.get('chapterChecks'),
                              applicability=package.get('chapterApplicability'),
                              source_manifest=package.get('sourceManifest'))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1 if result['state'] == 'blocked' else 0)
