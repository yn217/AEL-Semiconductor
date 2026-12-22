"""SEC-005 extraction perspective library and source-element x perspective processing obligations.

 - Library: 30 common perspectives (PER-001..030) with immutable ids, revisions, history and a set digest.
 - Obligations: expected set S x P is derived lazily (count / page / unprocessed difference) without AI and without
   materialising all keys. Approved exemptions are tallied separately and never shrink the denominator.
 - Results: each obligation result is checked on its own (key, revision, input digest, evidence, mandatory reasons).
   Self-declared completion is never trusted; missing / duplicate / unknown / truncated / stale results become retry candidates.
 - Summary: processing rate = valid completed obligations / expected obligations. It is not extraction recall.
Pure functions; nothing is read from RTL and no state is changed.
"""
import hashlib
import json

NAMESPACES = ('common', 'project', 'ip')
LIFECYCLES = ('ACTIVE', 'DISABLED')
DISPOSITIONS = ('EXTRACTED', 'NO_REQUIREMENT', 'NOT_APPLICABLE', 'UNCERTAIN', 'CONFLICT')
REVIEW_STATES = ('PENDING', 'APPROVED', 'REJECTED')
KINDS = ('PARAGRAPH', 'TABLE_ROW', 'FIGURE', 'TIMING_DIAGRAM')

_COMMON = (
    ('正常動作', '通常入力、成立条件、出力、状態更新は何か'),
    ('異常動作', '不正入力、異常状態、検出と復旧は何か'),
    ('禁止動作', '発生してはならない出力、更新、アクセスは何か'),
    ('開始', '開始イベント、前提、開始時の状態は何か'),
    ('終了', '終了条件、完了通知、資源解放は何か'),
    ('許可', '要求を受理する条件は何か'),
    ('抑止', '要求を拒否、保留、停止する条件は何か'),
    ('例外', '一般規則を上書きする条件と適用範囲は何か'),
    ('状態定義', '状態、符号化、意味、初期状態は何か'),
    ('状態遷移', '遷移元、条件、遷移先、付随動作は何か'),
    ('状態保持', '更新しない条件と保持対象は何か'),
    ('到達不能', '禁止状態、到達不能条件、その根拠は何か'),
    ('レイテンシ', '起点、終点、最小最大サイクル、可変条件は何か'),
    ('順序', '前後関係、順序保証、順序変更の許容は何か'),
    ('タイムアウト', '計測開始、閾値、満了動作、解除条件は何か'),
    ('同時動作', '同一サイクルのイベント組合せと結果は何か'),
    ('優先順位', '競合時の勝者、敗者、次回動作は何か'),
    ('排他', '同時成立禁止条件と排他範囲は何か'),
    ('仲裁', '選択規則、公平性、飢餓防止、更新条件は何か'),
    ('ビット幅', '信号幅、符号、型、切捨て、拡張は何か'),
    ('最大最小', '値域、容量、上限下限、単位は何か'),
    ('境界', '0、1、最大、最大直前、折返し時の動作は何か'),
    ('オーバーフロー', '桁あふれ、飽和、折返し、例外は何か'),
    ('Reset', 'Reset種別、極性、優先、対象、解除条件は何か'),
    ('初期値', '初期状態、未初期化値、初期化完了条件は何か'),
    ('復帰', 'Reset解除、異常解除、低電力復帰の動作は何か'),
    ('Handshake', '要求・応答・受理の成立条件と保持は何か'),
    ('Backpressure', '停止伝播、保持、再開、バッファ条件は何か'),
    ('エラー応答', 'エラー種別、応答、通知、状態更新は何か'),
    ('Clock/CDC', 'クロック領域、同期、非同期関係、転送制約は何か'),
)
_RELATED = {'PER-024': ['PER-017', 'PER-025', 'PER-026'], 'PER-016': ['PER-017', 'PER-018'],
            'PER-006': ['PER-007', 'PER-008'], 'PER-007': ['PER-006'], 'PER-011': ['PER-010']}


def _perspective(number, name, question):
    return dict(perspectiveId='PER-%03d' % number, namespace='common', revision=1, name=name, question=question,
                requiredFields=['condition', 'behavior', 'sourceEvidence'], applicableKinds=list(KINDS),
                relatedPerspectives=list(_RELATED.get('PER-%03d' % number, [])), dependsOn=[],
                positiveExamples=[], negativeExamples=['語がないだけで対象外にする'], lifecycle='ACTIVE')


def common_library():
    perspectives = {}
    for number, (name, question) in enumerate(_COMMON, 1):
        record = _perspective(number, name, question)
        perspectives[record['perspectiveId']] = record
    return dict(perspectives=perspectives, history=[])


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _copy(library):
    return dict(perspectives={k: json.loads(json.dumps(v)) for k, v in library['perspectives'].items()},
                history=list(library['history']))


def _cycle(perspectives):
    state = {}

    def visit(pid):
        if state.get(pid) == 1:
            return pid
        if state.get(pid) == 2:
            return None
        state[pid] = 1
        for dep in perspectives[pid].get('dependsOn', []):
            if dep in perspectives and visit(dep):
                return pid
        state[pid] = 2
        return None
    return next((pid for pid in sorted(perspectives) if visit(pid)), None)


def validate_library(library):
    """Raise ValueError for ids/questions that are not unique, unknown references, bad revisions or dependency cycles."""
    perspectives = library.get('perspectives') if isinstance(library, dict) else None
    if not isinstance(perspectives, dict) or not perspectives:
        raise ValueError('Library needs perspectives')
    questions = {}
    for pid, p in perspectives.items():
        if not isinstance(p, dict) or p.get('perspectiveId') != pid or p.get('namespace') not in NAMESPACES:
            raise ValueError('Invalid perspective: %s' % pid)
        if type(p.get('revision')) is not int or p['revision'] < 1 or p.get('lifecycle') not in LIFECYCLES:
            raise ValueError('Invalid revision or lifecycle: ' + pid)
        if not _nonempty(p.get('name')) or not _nonempty(p.get('question')):
            raise ValueError('Name and question are required: ' + pid)
        if p['question'] in questions:
            raise ValueError('Duplicate question: %s, %s' % (questions[p['question']], pid))
        questions[p['question']] = pid
        for ref in list(p.get('relatedPerspectives', [])) + list(p.get('dependsOn', [])):
            if ref not in perspectives:
                raise ValueError('Unknown perspective reference %s in %s' % (ref, pid))
    if len({p['name'] for p in perspectives.values()}) != len(perspectives):
        raise ValueError('Duplicate perspective name')
    cyclic = _cycle(perspectives)
    if cyclic:
        raise ValueError('Dependency cycle at ' + cyclic)
    return True


def active_perspectives(library):
    return [p for _, p in sorted(library['perspectives'].items()) if p['lifecycle'] == 'ACTIVE']


def library_digest(library):
    """Digest of the active (id, revision, question) set; stored with tasks and evidence."""
    basis = [[p['perspectiveId'], p['revision'], p['question']] for p in active_perspectives(library)]
    return hashlib.sha256(json.dumps(basis, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()


def add_perspective(library, record, reason, source='human'):
    """New perspectives (including AI generated ones, which arrive as CANDIDATE input) never overwrite an id."""
    if source != 'human':
        raise ValueError('AI generated perspectives must be confirmed by a human before registration')
    out = _copy(library)
    pid = record.get('perspectiveId')
    if pid in out['perspectives'] or not _nonempty(reason):
        raise ValueError('Perspective id already used or reason missing: %s' % pid)
    out['perspectives'][pid] = dict(_perspective(0, record.get('name'), record.get('question')), **record)
    out['history'].append(dict(perspectiveId=pid, change='ADDED', revision=out['perspectives'][pid]['revision'], reason=reason))
    validate_library(out)
    return out


def change_perspective(library, pid, reason, **changes):
    """A changed question raises the revision (old results become STALE); a rename keeps the revision. Both leave history."""
    if pid not in library['perspectives'] or not _nonempty(reason) or 'perspectiveId' in changes:
        raise ValueError('Unknown perspective or missing reason: %s' % pid)
    out = _copy(library)
    p = out['perspectives'][pid]
    before = dict(name=p['name'], question=p['question'], revision=p['revision'])
    question_changed = 'question' in changes and changes['question'] != p['question']
    p.update(changes)
    if question_changed:
        p['revision'] += 1
    out['history'].append(dict(perspectiveId=pid, change='QUESTION_CHANGED' if question_changed else 'UPDATED',
                               before=before, revision=p['revision'], reason=reason))
    validate_library(out)
    return out


def disable_perspective(library, pid, reason, scope, approvedBy, impactedObligations):
    if pid not in library['perspectives'] or not all(_nonempty(v) for v in (reason, scope, approvedBy)) \
            or type(impactedObligations) is not int or impactedObligations < 0:
        raise ValueError('Disabling needs reason, scope, approval and impacted obligation count: %s' % pid)
    out = _copy(library)
    out['perspectives'][pid]['lifecycle'] = 'DISABLED'
    out['history'].append(dict(perspectiveId=pid, change='DISABLED', revision=out['perspectives'][pid]['revision'], reason=reason,
                               scope=scope, approvedBy=approvedBy, impactedObligations=impactedObligations))
    return out


def stale_results(results, library):
    """Results recorded against a revision other than the current one are STALE and must not count as complete."""
    current = library['perspectives']
    return [r for r in results if r.get('perspectiveId') not in current
            or r.get('perspectiveRevision') != current[r['perspectiveId']]['revision']]


# ---- obligations ---------------------------------------------------------------------------------------------

def _primary(occurrences):
    return (o for o in occurrences if o.get('role', 'PRIMARY') == 'PRIMARY')


def expected_count(occurrence_count, library):
    if type(occurrence_count) is not int or occurrence_count < 0:
        raise ValueError('occurrence_count must be a non-negative int')
    return occurrence_count * len(active_perspectives(library))


def obligation_key(scope_id, occurrence_id, perspective):
    return (scope_id, occurrence_id, perspective['perspectiveId'], perspective['revision'])


def iter_obligations(scope_id, occurrences, library, cursor=0, limit=None):
    """Lazily yield obligation keys in (occurrence, perspective) order starting at an integer cursor."""
    perspectives = active_perspectives(library)
    width = len(perspectives)
    if width == 0 or type(cursor) is not int or cursor < 0:
        return
    emitted = 0
    index = 0
    for occurrence in _primary(occurrences):
        if index + width <= cursor:
            index += width
            continue
        for p in perspectives:
            if index >= cursor:
                if limit is not None and emitted >= limit:
                    return
                yield obligation_key(scope_id, occurrence['occurrenceId'], p)
                emitted += 1
            index += 1


def page_obligations(scope_id, occurrences, library, cursor=0, limit=100):
    items = list(iter_obligations(scope_id, occurrences, library, cursor, limit))
    return dict(items=items, nextCursor=cursor + len(items) if len(items) == limit else None)


def unprocessed_obligations(scope_id, occurrences, library, completed_keys):
    """Set difference expected - completed, computable without AI. Yields keys lazily."""
    done = set(completed_keys)
    for key in iter_obligations(scope_id, occurrences, library):
        if key not in done:
            yield key


# ---- results -------------------------------------------------------------------------------------------------

def _evidence_errors(result, source_text):
    errors = []
    for item in result.get('sourceEvidence') or []:
        if not isinstance(item, dict) or not _nonempty(item.get('quote')) or not _nonempty(item.get('locatorRef')):
            errors.append('evidence_incomplete')
        elif source_text is not None and item['quote'] not in source_text:
            errors.append('quote_not_in_source')
    return errors


def _result_errors(result, source_text):
    errors = []
    disposition = result.get('disposition')
    if disposition not in DISPOSITIONS:
        return ['invalid_disposition']
    if result.get('processingState') != 'COMPLETE' or result.get('truncated') is True:
        errors.append('truncated_or_incomplete')
    if result.get('reviewState') not in REVIEW_STATES:
        errors.append('invalid_review_state')
    refs = result.get('requirementRefs') or []
    evidence = result.get('sourceEvidence') or []
    errors += _evidence_errors(result, source_text)
    if disposition == 'EXTRACTED' and (not refs or not evidence):
        errors.append('extracted_needs_requirement_and_evidence')
    if disposition != 'EXTRACTED' and refs:
        errors.append('requirement_refs_on_non_extracted')   # explicit requirements and inference are not mixed
    if disposition in ('NO_REQUIREMENT', 'NOT_APPLICABLE') and not _nonempty(result.get('reason')):
        errors.append('reason_required')
    if disposition == 'NOT_APPLICABLE' and (not _nonempty(result.get('applicableScope'))
                                           or result.get('reasonKind') == 'KEYWORD_ABSENCE'):
        errors.append('not_applicable_scope_or_basis_invalid')
    if disposition == 'UNCERTAIN' and not (_nonempty(result.get('reason')) or result.get('unresolvedReferences')):
        errors.append('uncertain_needs_reason_or_references')
    if disposition == 'CONFLICT' and not evidence:
        errors.append('conflict_needs_evidence')
    return errors


def check_results(scope_id, occurrences, library, results, input_digests=None, source_texts=None):
    """Check each obligation result independently against the expected set.

    Returns accepted keys (valid, current revision/digest, latest attempt), and retry candidates:
    missing, duplicates (same attempt), unknown, stale, invalid. Nothing is copied from related perspectives.
    """
    input_digests, source_texts = input_digests or {}, source_texts or {}
    expected = {obligation_key(scope_id, o['occurrenceId'], p): None
                for o in _primary(occurrences) for p in active_perspectives(library)}
    primary_ids = {o['occurrenceId'] for o in _primary(occurrences)}
    current = library['perspectives']
    unknown, stale, invalid, by_key = [], [], [], {}
    for r in results or []:
        pid, occ = r.get('perspectiveId'), r.get('occurrenceId')
        if r.get('contextOnly') is True or r.get('scopeId', scope_id) != scope_id or occ not in primary_ids \
                or pid not in current:
            unknown.append(r)
            continue
        if r.get('perspectiveRevision') != current[pid]['revision'] or current[pid]['lifecycle'] != 'ACTIVE' \
                or (occ in input_digests and r.get('inputDigest') != input_digests[occ]):
            stale.append(r)
            continue
        errors = _result_errors(r, source_texts.get(occ))
        if errors:
            invalid.append(dict(result=r, errors=errors))
            continue
        by_key.setdefault((scope_id, occ, pid, r['perspectiveRevision']), []).append(r)
    accepted, duplicates, superseded = {}, [], 0
    for key, group in by_key.items():
        top = max(g.get('attempt', 1) for g in group)
        latest = [g for g in group if g.get('attempt', 1) == top]
        superseded += len(group) - len(latest)
        if len(latest) > 1:
            duplicates.append(key)
        else:
            accepted[key] = latest[0]
    missing = [k for k in expected if k not in accepted]
    retry = sorted(set(missing) | set(duplicates))
    return dict(accepted=accepted, missing=missing, duplicates=duplicates, unknown=unknown, stale=stale, invalid=invalid,
                superseded=superseded, emptyOutput=not results, retryCandidates=retry)


# ---- summary -------------------------------------------------------------------------------------------------

def _rate(numerator, denominator):
    """Truncated (never rounded up) to 0.1%; denominator 0 is null."""
    return None if denominator == 0 else int(numerator * 1000 // denominator) / 10


def summarize(scope_id, occurrences, library, checked, exemptions=(), provisional=False):
    """Processing/review aggregates. Exemptions, no-requirement, uncertain and conflict are separate counts."""
    perspectives = active_perspectives(library)
    primary = [o['occurrenceId'] for o in _primary(occurrences)]
    expected = len(primary) * len(perspectives)
    accepted = checked['accepted']
    by_disposition = {d: 0 for d in DISPOSITIONS}
    approved = 0
    per_perspective = {p['perspectiveId']: dict(expected=len(primary), processed=0, unprocessed=len(primary), noRequirementUnapproved=0,
                                                conflict=0) for p in perspectives}
    requirements = {}
    for key, r in accepted.items():
        by_disposition[r['disposition']] += 1
        approved += r['reviewState'] == 'APPROVED'
        row = per_perspective[key[2]]
        row['processed'] += 1
        row['unprocessed'] -= 1
        row['noRequirementUnapproved'] += r['disposition'] == 'NO_REQUIREMENT' and r['reviewState'] != 'APPROVED'
        row['conflict'] += r['disposition'] == 'CONFLICT'
        for ref in r.get('requirementRefs') or []:
            requirements.setdefault(ref, set()).add(key[2])
    exempt = {(e['occurrenceId'], e['perspectiveId']) for e in exemptions
              if _nonempty(e.get('reason')) and _nonempty(e.get('approvedBy')) and e.get('occurrenceId') in set(primary)}
    processed = len(accepted)
    return dict(expected=expected, processed=processed, unprocessed=expected - processed, byDisposition=by_disposition,
                approved=approved, exempted=len(exempt), denominatorProvisional=bool(provisional),
                processingRate=_rate(processed, expected), approvalRate=_rate(approved, expected),
                complete=expected > 0 and processed == expected and not provisional,
                perPerspective=per_perspective, requirementCount=len(requirements),
                requirementPerspectives={k: sorted(v) for k, v in sorted(requirements.items())},
                libraryDigest=library_digest(library),
                note='processing rate is not extraction recall')
