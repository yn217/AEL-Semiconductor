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
from copy import deepcopy

NAMESPACES = ('common', 'project', 'ip')
LIFECYCLES = ('ACTIVE', 'DISABLED')
DISPOSITIONS = ('EXTRACTED', 'NO_REQUIREMENT', 'NOT_APPLICABLE', 'UNCERTAIN', 'CONFLICT')
REVIEW_STATES = ('PENDING', 'APPROVED', 'REJECTED')
KINDS = ('PARAGRAPH', 'TABLE_ROW', 'FIGURE', 'TIMING_DIAGRAM')

_COMMON = (
    ('正常動作', '通常入力、成立条件、出力、状態更新は何か',
     '通常時の入出力と状態更新を明示要求として拾う', 'Writeを受理した場合はWrite Pointerを更新する。'),
    ('異常動作', '不正入力、異常状態、検出と復旧は何か',
     '異常の検出条件と復旧動作の記述を漏れなく拾う', '不正なアドレスを検出した場合はエラーを通知する。'),
    ('禁止動作', '発生してはならない出力、更新、アクセスは何か',
     '明示された禁止事項を逆命題と区別して拾う', 'Reset中はWrite要求を受理しない。'),
    ('開始', '開始イベント、前提、開始時の状態は何か',
     '動作の開始契機と前提状態を拾う', 'startが1になった次のサイクルから転送を開始する。'),
    ('終了', '終了条件、完了通知、資源解放は何か',
     '動作の終了条件と完了通知を拾う', '全データ転送後にdoneを1にする。'),
    ('許可', '要求を受理する条件は何か',
     '要求の受理条件を拾う', 'FIFOはFullでない場合にWrite要求を受理する。'),
    ('抑止', '要求を拒否、保留、停止する条件は何か',
     '要求の拒否・保留・停止の条件を明示記述だけから拾う', 'Busy中は新しい要求を保留する。'),
    ('例外', '一般規則を上書きする条件と適用範囲は何か',
     '一般規則を上書きする例外とその範囲を拾う', 'ただしReset中はWrite要求を受理しない。'),
    ('状態定義', '状態、符号化、意味、初期状態は何か',
     '状態の名前、符号化、意味、初期状態を拾う', 'IDLEを2\'b00、RUNを2\'b01とする。'),
    ('状態遷移', '遷移元、条件、遷移先、付随動作は何か',
     '遷移元・条件・遷移先・付随動作を拾う', 'IDLEでstartを受けるとRUNへ遷移しカウンタをクリアする。'),
    ('状態保持', '更新しない条件と保持対象は何か',
     '値や状態を更新しない条件と保持対象を拾う', 'Write非受理時はWrite Pointerを保持する。'),
    ('到達不能', '禁止状態、到達不能条件、その根拠は何か',
     '禁止状態・到達不能条件とその根拠を拾う', '状態2\'b11には到達しない。'),
    ('レイテンシ', '起点、終点、最小最大サイクル、可変条件は何か',
     '起点・終点とサイクル数の記述を拾う', 'readの1サイクル後にdataが有効になる。'),
    ('順序', '前後関係、順序保証、順序変更の許容は何か',
     '前後関係と順序保証の記述を拾う', '先に受理したWriteのデータを先にReadする。'),
    ('タイムアウト', '計測開始、閾値、満了動作、解除条件は何か',
     '計測開始・閾値・満了動作を拾う', '応答が256サイクル来ない場合はタイムアウトエラーとする。'),
    ('同時動作', '同一サイクルのイベント組合せと結果は何か',
     '同一サイクルに起きる事象の組合せと結果を拾う', '同一サイクルのReadとWriteは両方受理する。'),
    ('優先順位', '競合時の勝者、敗者、次回動作は何か',
     '競合時の勝者・敗者・次回動作を拾う', 'ResetはWrite要求より優先する。'),
    ('排他', '同時成立禁止条件と排他範囲は何か',
     '同時に成立してはならない条件と範囲を拾う', 'fullとemptyは同時に1にならない。'),
    ('仲裁', '選択規則、公平性、飢餓防止、更新条件は何か',
     '選択規則・公平性・飢餓防止・更新条件を拾う', '要求元はラウンドロビンで選択する。'),
    ('ビット幅', '信号幅、符号、型、切捨て、拡張は何か',
     '信号幅・符号・型・切捨て・拡張の記述を拾う', 'dataは8ビット符号なしとする。'),
    ('最大最小', '値域、容量、上限下限、単位は何か',
     '値域・容量・上限下限・単位を拾う', 'FIFO深さは16エントリとする。'),
    ('境界', '0、1、最大、最大直前、折返し時の動作は何か',
     '0・1・最大・最大直前・折返しの動作を拾う', 'Pointerは最終アドレスの次に0へ折り返す。'),
    ('オーバーフロー', '桁あふれ、飽和、折返し、例外は何か',
     '桁あふれ時の扱い(飽和・折返し・例外)を拾う', 'カウンタは最大値で飽和する。'),
    ('Reset', 'Reset種別、極性、優先、対象、解除条件は何か',
     'Reset種別・極性・優先・対象・解除条件を拾う', 'Reset中はWrite要求を受理しない。'),
    ('初期値', '初期状態、未初期化値、初期化完了条件は何か',
     '初期状態と初期化完了条件を拾う', 'Reset解除後のWrite Pointerは0とする。'),
    ('復帰', 'Reset解除、異常解除、低電力復帰の動作は何か',
     'Reset解除・異常解除・低電力復帰時の動作を拾う', 'エラー解除後はIDLEから再開する。'),
    ('Handshake', '要求・応答・受理の成立条件と保持は何か',
     '要求・応答・受理の成立条件と保持を拾う', 'validとreadyが同時に1のとき転送が成立する。'),
    ('Backpressure', '停止伝播、保持、再開、バッファ条件は何か',
     '停止の伝播・保持・再開条件を拾う', 'readyが0の間はdataを保持する。'),
    ('エラー応答', 'エラー種別、応答、通知、状態更新は何か',
     'エラー種別・応答・通知・状態更新を拾う', '範囲外アクセスにはSLVERRを返す。'),
    ('Clock/CDC', 'クロック領域、同期、非同期関係、転送制約は何か',
     'クロック領域と領域間転送の制約を拾う', 'WriteポートはwclkでReadポートはrclkで動作する。'),
)
_RELATED_PAIRS = ((1, 2), (1, 3), (2, 29), (3, 7), (4, 5), (4, 25), (5, 26), (6, 7), (6, 8), (7, 8), (8, 17), (9, 10),
                  (9, 25), (10, 11), (10, 12), (12, 3), (13, 14), (13, 15), (14, 16), (15, 29), (16, 17), (16, 18),
                  (17, 18), (17, 19), (18, 19), (20, 21), (20, 23), (21, 22), (22, 23), (24, 25), (24, 26), (24, 17),
                  (25, 26), (27, 28), (27, 13), (28, 11), (30, 28), (30, 14))
_RELATED = {}
for _a, _b in _RELATED_PAIRS:
    _RELATED.setdefault('PER-%03d' % _a, set()).add('PER-%03d' % _b)
    _RELATED.setdefault('PER-%03d' % _b, set()).add('PER-%03d' % _a)
INITIAL_CHANGE_REASON = 'SEC-005 初期定義'
STATES = ('UNPROCESSED',) + DISPOSITIONS


def _perspective(number, name, question, purpose=None, positive=None):
    pid = 'PER-%03d' % number
    return dict(perspectiveId=pid, namespace='common', revision=1, name=name, question=question, purpose=purpose,
                requiredFields=['condition', 'behavior', 'sourceEvidence'], applicableKinds=list(KINDS),
                relatedPerspectives=sorted(_RELATED.get(pid, ())), dependsOn=[],
                positiveExamples=[positive] if positive else [], negativeExamples=['語がないだけで対象外にする'],
                changeReason=INITIAL_CHANGE_REASON, lifecycle='ACTIVE')


def common_library():
    perspectives = {}
    for number, (name, question, purpose, positive) in enumerate(_COMMON, 1):
        record = _perspective(number, name, question, purpose, positive)
        perspectives[record['perspectiveId']] = record
    return dict(perspectives=perspectives, history=[])


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _copy(library):
    return dict(perspectives={k: json.loads(json.dumps(v)) for k, v in library['perspectives'].items()},
                history=deepcopy(library['history']))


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
        if not _nonempty(p.get('purpose')) or not _nonempty(p.get('changeReason')):
            raise ValueError('Purpose and change reason are required: ' + pid)
        for field in ('positiveExamples', 'negativeExamples', 'requiredFields', 'applicableKinds'):
            values = p.get(field)
            if not isinstance(values, list) or not values or not all(_nonempty(v) for v in values):
                raise ValueError('%s must be a non-empty list of strings: %s' % (field, pid))
        if any(kind not in KINDS for kind in p['applicableKinds']):
            raise ValueError('Unknown applicable kind: ' + pid)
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


def perspective_contract(p):
    fields = ('perspectiveId', 'namespace', 'question', 'purpose', 'requiredFields',
              'applicableKinds', 'relatedPerspectives', 'dependsOn', 'positiveExamples', 'negativeExamples')
    return {k: p.get(k) for k in fields}


def contract_digest(library):
    """Detect conflicting definitions that claim the same published revision."""
    basis = [(perspective_contract(p), p['revision'], p['lifecycle'])
             for _, p in sorted(library['perspectives'].items())]
    return hashlib.sha256(json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def add_perspective(library, record, reason, source='human'):
    """New perspectives (including AI generated ones, which arrive as CANDIDATE input) never overwrite an id."""
    if source != 'human':
        raise ValueError('AI generated perspectives must be confirmed by a human before registration')
    out = _copy(library)
    pid = record.get('perspectiveId')
    if not _nonempty(pid) or pid in out['perspectives'] or not _nonempty(reason):
        raise ValueError('Perspective id already used or reason missing: %s' % pid)
    if record.get('namespace') not in ('project', 'ip') or record.get('revision', 1) != 1 \
            or record.get('lifecycle', 'ACTIVE') != 'ACTIVE':
        raise ValueError('New perspectives require a project or IP namespace and initial active revision')
    base = _perspective(0, record.get('name'), record.get('question'))
    base.update(record)
    base['changeReason'] = reason
    out['perspectives'][pid] = base
    out['history'].append(dict(perspectiveId=pid, change='ADDED', revision=out['perspectives'][pid]['revision'], reason=reason))
    validate_library(out)
    return out


def change_perspective(library, pid, reason, **changes):
    """A changed question raises the revision (old results become STALE); a rename keeps the revision. Both leave history."""
    editable = {'name', 'question', 'purpose', 'requiredFields', 'applicableKinds', 'relatedPerspectives',
                'dependsOn', 'positiveExamples', 'negativeExamples'}
    if pid not in library['perspectives'] or not _nonempty(reason) or not changes or set(changes) - editable:
        raise ValueError('Unknown perspective or missing reason: %s' % pid)
    out = _copy(library)
    p = out['perspectives'][pid]
    before = deepcopy(p)
    question_changed = 'question' in changes and changes['question'] != p['question']
    contract_changed = any(k != 'name' and p.get(k) != v for k, v in changes.items())
    p.update(changes)
    p['changeReason'] = reason
    if contract_changed:
        p['revision'] += 1
    out['history'].append(dict(perspectiveId=pid, change='QUESTION_CHANGED' if question_changed else
                               'CONTRACT_CHANGED' if contract_changed else 'UPDATED',
                               before=before, after=deepcopy(p), revision=p['revision'], reason=reason))
    validate_library(out)
    return out


def disable_perspective(library, pid, reason, scope, approvedBy, impactedObligations):
    if pid not in library['perspectives'] or not all(_nonempty(v) for v in (reason, scope, approvedBy)) \
            or type(impactedObligations) is not int or impactedObligations < 0:
        raise ValueError('Disabling needs reason, scope, approval and impacted obligation count: %s' % pid)
    out = _copy(library)
    out['perspectives'][pid]['lifecycle'] = 'DISABLED'
    out['perspectives'][pid]['changeReason'] = reason
    out['history'].append(dict(perspectiveId=pid, change='DISABLED', revision=out['perspectives'][pid]['revision'], reason=reason,
                               scope=scope, approvedBy=approvedBy, impactedObligations=impactedObligations))
    return out


def stale_results(results, library):
    """Results recorded against a revision other than the current one are STALE and must not count as complete."""
    current = library['perspectives']
    return [r for r in results if r.get('perspectiveId') not in current
            or current[r['perspectiveId']]['lifecycle'] != 'ACTIVE'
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
    if type(cursor) is not int or cursor < 0 or type(limit) is not int or limit < 1:
        raise ValueError('cursor must be non-negative and limit must be positive')
    # Read one extra key so an exactly full final page has no phantom cursor.
    from itertools import islice
    items = list(islice(iter_obligations(scope_id, occurrences, library, cursor), limit + 1))
    more = len(items) > limit
    if more:
        items.pop()
    return dict(items=items, nextCursor=cursor + len(items) if more else None)


def unprocessed_obligations(scope_id, occurrences, library, completed_keys):
    """Set difference expected - completed, computable without AI. Yields keys lazily."""
    done = set(completed_keys)
    for key in iter_obligations(scope_id, occurrences, library):
        if key not in done:
            yield key


# ---- results -------------------------------------------------------------------------------------------------

def _evidence_errors(result, source_text, source_image=None):
    errors = []
    for item in result.get('sourceEvidence') or []:
        if isinstance(item, dict) and 'imageHash' in item:
            locator = (source_image or {}).get('locator') or {}
            kind = locator.get('kind')
            located = ((kind == 'pdf' and isinstance(locator.get('page'), int) and bool(locator.get('bbox')))
                       or (kind == 'docx' and bool(locator.get('path')) and bool(locator.get('part')))
                       or (kind == 'markdown' and type(locator.get('startChar')) is int
                           and type(locator.get('endChar')) is int
                           and locator['endChar'] > locator['startChar']))
            if (not located or item.get('imageHash') != (source_image or {}).get('hash')
                    or item.get('locatorRef') != (source_image or {}).get('occurrenceId')
                    or item.get('locator') != locator):
                errors.append('image_evidence_mismatch')
        elif not isinstance(item, dict) or not _nonempty(item.get('quote')) or not _nonempty(item.get('locatorRef')):
            errors.append('evidence_incomplete')
        elif source_text is not None and item['quote'] not in source_text:
            errors.append('quote_not_in_source')
    return errors


def _result_errors(result, source_text, source_image=None):
    errors = []
    attempt = result.get('attempt', 1)
    if type(attempt) is not int or attempt < 1:
        errors.append('invalid_attempt')
    disposition = result.get('disposition')
    if disposition not in DISPOSITIONS:
        return errors + ['invalid_disposition']
    if result.get('processingState') != 'COMPLETE' or result.get('truncated') is True:
        errors.append('truncated_or_incomplete')
    if result.get('reviewState') not in REVIEW_STATES:
        errors.append('invalid_review_state')
    refs = result.get('requirementRefs', [])
    evidence = result.get('sourceEvidence', [])
    if not isinstance(refs, list) or not all(_nonempty(ref) for ref in refs) or len(set(refs)) != len(refs):
        errors.append('invalid_requirement_refs')
        refs = []
    if not isinstance(evidence, list):
        errors.append('invalid_source_evidence')
        evidence = []
    references = result.get('unresolvedReferences', [])
    if not isinstance(references, list) or not all(_nonempty(ref) for ref in references):
        errors.append('invalid_unresolved_references')
        references = []
    errors += _evidence_errors(dict(sourceEvidence=evidence), source_text, source_image)
    if disposition == 'EXTRACTED' and (not refs or not evidence):
        errors.append('extracted_needs_requirement_and_evidence')
    if disposition != 'EXTRACTED' and refs:
        errors.append('requirement_refs_on_non_extracted')   # explicit requirements and inference are not mixed
    if disposition in ('NO_REQUIREMENT', 'NOT_APPLICABLE') and not _nonempty(result.get('reason')):
        errors.append('reason_required')
    if disposition == 'NOT_APPLICABLE' and (not _nonempty(result.get('applicableScope'))
                                           or result.get('reasonKind') == 'KEYWORD_ABSENCE'):
        errors.append('not_applicable_scope_or_basis_invalid')
    if disposition == 'UNCERTAIN' and not (_nonempty(result.get('reason')) or references):
        errors.append('uncertain_needs_reason_or_references')
    if disposition == 'CONFLICT' and not evidence:
        errors.append('conflict_needs_evidence')
    return errors


def check_results(scope_id, occurrences, library, results, input_digests=None, source_texts=None, *,
                  source_images=None, include_missing=True):
    """Check each obligation result independently against the expected set.

    Returns accepted keys (valid, current revision/digest, latest attempt), and retry candidates:
    missing, duplicates (same attempt), unknown, stale, invalid. Nothing is copied from related perspectives.
    """
    verify_digests, verify_texts = input_digests is not None, source_texts is not None
    input_digests, source_texts = input_digests or {}, source_texts or {}
    occurrences = list(_primary(occurrences))
    primary_ids = {o['occurrenceId'] for o in occurrences}
    if len(primary_ids) != len(occurrences):
        raise ValueError('duplicate primary occurrenceId')
    current = library['perspectives']
    unknown, stale, invalid, by_key = [], [], [], {}
    for r in results or []:
        if not isinstance(r, dict):
            invalid.append(dict(result=r, errors=['invalid_result']))
            continue
        pid, occ = r.get('perspectiveId'), r.get('occurrenceId')
        if not _nonempty(pid) or not _nonempty(occ):
            invalid.append(dict(result=r, errors=['invalid_obligation_key']))
            continue
        if r.get('contextOnly') is True or r.get('scopeId', scope_id) != scope_id or occ not in primary_ids \
                or pid not in current:
            unknown.append(r)
            continue
        if type(r.get('perspectiveRevision')) is not int or r.get('perspectiveRevision') != current[pid]['revision'] \
                or current[pid]['lifecycle'] != 'ACTIVE' \
                or (verify_digests and (occ not in input_digests or r.get('inputDigest') != input_digests[occ])) \
                or (verify_texts and occ not in source_texts):
            stale.append(r)
            continue
        errors = _result_errors(r, source_texts.get(occ), (source_images or {}).get(occ))
        evidence = r.get('sourceEvidence')
        if verify_texts and source_texts.get(occ) is None and isinstance(evidence, list) and any(
                isinstance(e, dict) and 'quote' in e for e in evidence):
            errors.append('source_text_unavailable')
        if errors:
            invalid.append(dict(result=r, errors=errors))
        if 'invalid_attempt' in errors:
            continue
        by_key.setdefault((scope_id, occ, pid, r['perspectiveRevision']), []).append((r, errors))
    accepted, duplicates, superseded = {}, [], 0
    for key, group in by_key.items():
        top = max(g.get('attempt', 1) for g, _ in group)
        latest = [(g, errors) for g, errors in group if g.get('attempt', 1) == top]
        superseded += len(group) - len(latest)
        if len(latest) > 1:
            duplicates.append(key)
        elif not latest[0][1]:
            accepted[key] = latest[0][0]
    missing = [k for k in iter_obligations(scope_id, occurrences, library) if k not in accepted] if include_missing else []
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


# ---- filtered denominator ------------------------------------------------------------------------------------

def _filter_set(name, values, allowed=None):
    if values is None:
        return None
    if isinstance(values, str) or not all(isinstance(v, str) for v in values):
        raise ValueError('%s filter must be a list of strings' % name)
    values = set(values)
    if allowed is not None and not values <= set(allowed):
        raise ValueError('Unknown %s in filter: %s' % (name, sorted(values - set(allowed))))
    return values


def filtered_summary(scope_id, occurrences, library, checked, chapters=None, ips=None, perspective_ids=None, states=None,
                     provisional=False):
    """Whole denominator and filtered denominator side by side, plus per-perspective counts for the filtered scope.

    Chapter / IP / perspective filters define the filtered denominator (occurrence.chapter, occurrence.ip x perspectives).
    The state filter (UNPROCESSED or a disposition) only selects `matched` inside that denominator; it never shrinks it.
    An occurrence without chapter / ip never matches a chapter / ip filter. A zero denominator gives a null rate.
    """
    perspectives = active_perspectives(library)
    chapters, ips = _filter_set('chapter', chapters), _filter_set('ip', ips)
    wanted = _filter_set('perspective', perspective_ids, [p['perspectiveId'] for p in perspectives])
    states = _filter_set('state', states, STATES)
    if wanted is not None:
        perspectives = [p for p in perspectives if p['perspectiveId'] in wanted]
    primary = [o for o in _primary(occurrences)
               if (chapters is None or o.get('chapter') in chapters) and (ips is None or o.get('ip') in ips)]
    accepted = checked['accepted']
    rows = {p['perspectiveId']: dict(perspectiveId=p['perspectiveId'], name=p['name'], expected=len(primary), processed=0,
                                     unprocessed=len(primary), noRequirementUnapproved=0, conflict=0) for p in perspectives}
    by_state = {s: 0 for s in STATES}
    for o in primary:
        for p in perspectives:
            r = accepted.get((scope_id, o['occurrenceId'], p['perspectiveId'], p['revision']))
            row = rows[p['perspectiveId']]
            if r is None:
                by_state['UNPROCESSED'] += 1
                continue
            by_state[r['disposition']] += 1
            row['processed'] += 1
            row['unprocessed'] -= 1
            row['noRequirementUnapproved'] += r['disposition'] == 'NO_REQUIREMENT' and r['reviewState'] != 'APPROVED'
            row['conflict'] += r['disposition'] == 'CONFLICT'
    expected = len(primary) * len(perspectives)
    processed = expected - by_state['UNPROCESSED']
    whole = summarize(scope_id, occurrences, library, checked, provisional=provisional)
    matched = expected if states is None else sum(by_state[s] for s in states)
    ordered = sorted(rows.values(), key=lambda r: (-r['unprocessed'], -r['noRequirementUnapproved'], -r['conflict'],
                                                   r['perspectiveId']))
    return dict(
        overall=dict(expected=whole['expected'], processed=whole['processed'], unprocessed=whole['unprocessed'],
                     processingRate=whole['processingRate']),
        filter=dict(chapters=sorted(chapters) if chapters is not None else None, ips=sorted(ips) if ips is not None else None,
                    perspectiveIds=sorted(wanted) if wanted is not None else None,
                    states=sorted(states) if states is not None else None),
        filtered=dict(expected=expected, processed=processed, unprocessed=by_state['UNPROCESSED'], matched=matched,
                      processingRate=_rate(processed, expected), byState=by_state),
        denominatorProvisional=bool(provisional), perPerspective=ordered)


def render_denominator_panel(model):
    """Escaped HTML fragment: whole and filtered denominators in separate rows, then per-perspective counts."""
    from html import escape

    def cell(value):
        return '<td>%s</td>' % escape('-' if value is None else str(value))

    def rate(value):
        return '-' if value is None else '%s%%' % value
    out = ['<section class="denominator-panel">']
    if model['denominatorProvisional']:
        out.append('<p class="provisional">暫定分母</p>')
    out.append('<table class="denominators"><tr><th></th><th>期待義務</th><th>処理済</th><th>未処理</th><th>処理率</th><th>該当</th></tr>')
    o, f = model['overall'], model['filtered']
    out.append('<tr><th>全体分母</th>%s</tr>' % ''.join(cell(v) for v in (o['expected'], o['processed'], o['unprocessed'],
                                                                         rate(o['processingRate']), '')))
    out.append('<tr><th>絞り込み分母</th>%s</tr>' % ''.join(cell(v) for v in (f['expected'], f['processed'], f['unprocessed'],
                                                                             rate(f['processingRate']), f['matched'])))
    out.append('</table><table class="per-perspective"><tr><th>観点</th><th>未処理</th><th>要求なし未承認</th><th>矛盾</th></tr>')
    for r in model['perPerspective']:
        out.append('<tr><th>%s %s</th>%s</tr>' % (escape(r['perspectiveId']), escape(r['name']),
                                                   ''.join(cell(r[k]) for k in ('unprocessed', 'noRequirementUnapproved', 'conflict'))))
    out.append('</table></section>')
    return ''.join(out)
