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
    if 'status' not in item:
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
    for i, cand in enumerate(draft.get('requirementCandidates') or []):
        errors += validate_requirement_candidate(cand, f'requirementCandidates[{i}]')
    for i, dec in enumerate(draft.get('decisions') or []):
        errors += validate_decision(dec, f'decisions[{i}]')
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


def judge_item(entry):
    """項目1件の判定。根拠・理由が足りなければ確定扱いにしない。"""
    if not isinstance(entry, dict):
        return {"status": UNKNOWN, "diagnostics": ["no_judgement"]}
    status = entry.get("status")
    if status == NOT_APPLICABLE:
        if not _stripped(entry.get("reason")):
            return {"status": INVALID, "diagnostics": ["not_applicable_without_reason"]}
        return {"status": NOT_APPLICABLE, "reason": _stripped(entry["reason"]), "diagnostics": []}
    if status == CONFIRMED:
        refs = [r for r in (entry.get("sourceUnitRefs") or []) if _stripped(r)]
        if not refs:
            return {"status": INVALID, "diagnostics": ["confirmed_without_source_ref"]}
        return {"status": CONFIRMED, "sourceUnitRefs": refs, "diagnostics": []}
    return {"status": UNKNOWN, "diagnostics": ["unresolved" if status in (None, "tbd", UNKNOWN) else "unsupported_status"]}


def judge_chapter(chapter_key, draft=None):
    """章の状態。章draftが存在するだけでは confirmed にしない。"""
    if chapter_key not in CHAPTER_TEMPLATE:
        raise ValueError(f"unknown chapter key: {chapter_key!r}")
    required = CHAPTER_TEMPLATE[chapter_key]
    items_in = draft.get("items") if isinstance(draft, dict) else None
    items_in = items_in if isinstance(items_in, dict) else {}
    items = {name: judge_item(items_in.get(name)) for name in required}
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


def judge_all_chapters(drafts):
    """AUT-D01: 全9章の適用判断記録。draftのない章も unjudged として必ず載せる。"""
    drafts = drafts or {}
    unknown_keys = sorted(set(drafts) - set(CHAPTER_TEMPLATE))
    chapters = [judge_chapter(k, drafts.get(k)) for k in CHAPTER_TEMPLATE]
    complete = all(c["state"] == "confirmed" for c in chapters) and not unknown_keys
    return {"templateVersion": TEMPLATE_VERSION, "chapters": chapters,
            "unknownChapterKeys": unknown_keys, "complete": complete}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf8")).hexdigest()


def build_chapter_tasks(plan, shared_terminology, shared_interface, template_version=TEMPLATE_VERSION):
    """章ごとに独立タスクを作り、用語と共通I/Fの版(digest)を全タスクで同一に固定する。"""
    if template_version != TEMPLATE_VERSION:
        raise ValueError(f"unsupported chapter template version: {template_version!r}")
    pinned = {"terminologyDigest": _digest(shared_terminology),
              "sharedInterfaceDigest": _digest(shared_interface),
              "chapterTemplateVersion": template_version}
    return [{"id": f"{plan}:{key}", "chapterKey": key, "requiredItems": list(items), **pinned}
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
    return {"candidates": refs, "cyclicChapters": cyclic,
            "state": {k: ("awaiting_approval" if k in cyclic else "resolved") for k in graph},
            "unknownReferences": dangling}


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


def regenerate(approved, candidates):
    """Approved requirement IDs are never replaced; differing text becomes a baseDigest diff."""
    new, changes = [], []
    for cand in candidates:
        rid, text = cand["id"], cand["text"]
        if rid not in approved:
            new.append(cand)
        elif digest(approved[rid]["text"]) != digest(text):
            changes.append({"requirementId": rid, "baseDigest": digest(approved[rid]["text"]),
                            "proposedText": text, "state": "proposed"})
    return {"approved": dict(approved), "newCandidates": new, "changeProposals": changes}


def apply_change(approved, change, approver=None):
    rid = change["requirementId"]
    if rid not in approved:
        raise ValueError("unknown requirement")
    if not approver:
        raise PermissionError("change requires human approval")
    if digest(approved[rid]["text"]) != change.get("baseDigest"):
        raise ValueError("baseDigest mismatch: stale change")
    out = dict(approved)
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


def review_rule_change(existing_rule, alternative, existing_ref):
    """An alternative overriding an existing rule becomes an open design decision."""
    if alternative == existing_rule:
        return {"kind": "none"}
    return {"kind": "decision", "decision": {
        "question": f"Change existing rule {existing_ref}?", "alternatives": [existing_rule, alternative],
        "affectedRequirementRefs": [existing_ref], "status": "open"}}


def inventory_status(units):
    pending = [u["id"] for u in units if not u.get("fetched")]
    return {"complete": not pending, "pending": pending}


def plan_completion(plan, chapter_results):
    states = {k: (chapter_results or {}).get(k, {}).get("state") for k in CHAPTER_TEMPLATE}
    complete = not validate_plan(plan) and all(s == "approved" for s in states.values())
    return {"complete": complete, "states": states}


def resume_run(state, interrupted_after):
    targets, done = state["targets"], set(state["done"])
    lost = [t for t in targets if t not in done and t not in state["pending"]]
    if lost:
        raise ValueError(f"targets lost on resume: {lost}")
    return {"targets": targets, "done": [t for t in targets if t in done],
            "pending": [t for t in targets if t not in done], "resumedAfter": interrupted_after}


def check_evidence(candidate, source_index):
    digests = candidate.get("sourceDigests") or {}
    errors = []
    for ref in candidate.get("sourceRefs") or []:
        if ref not in source_index:
            errors.append(f"sourceRefs: {ref} not in source index")
        elif digests.get(ref) != source_index[ref]["digest"]:
            errors.append(f"sourceDigests: {ref} missing or differs from source digest")
    return errors


def chapter_applicability(plan):
    judged = plan.get("chapterApplicability") or {}
    result = {}
    for key in CHAPTER_TEMPLATE:
        entry = judged.get(key)
        if entry is None:
            result[key] = {"applicable": True, "reason": ""}
            continue
        applicable, reason = entry.get("applicable"), _stripped(entry.get("reason"))
        if not isinstance(applicable, bool) or (not applicable and not reason):
            raise ValueError(f"{key}: applicable bool required; not applicable needs a reason")
        result[key] = {"applicable": applicable, "reason": reason}
    return result


def regenerate_ids(source_units, existing_candidates):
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
            seen.setdefault(sig["name"], {}).setdefault(sig["width"], set()).add(chapter["chapterKey"])
    return [{"signal": name, "widths": {w: sorted(ch) for w, ch in by_width.items()}}
            for name, by_width in sorted(seen.items()) if len(by_width) > 1]


def apply_source_diff(diff, approvals):
    approved = any(ap.get("diffId") == diff["id"]
                   and (ap.get("actor") or {}).get("kind") == "designer"
                   and _text((ap.get("actor") or {}).get("id"))
                   for ap in approvals)
    return {"applied": approved, "diffId": diff["id"], "scope": "sidecar"}
