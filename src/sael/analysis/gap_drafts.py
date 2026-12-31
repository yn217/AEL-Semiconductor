"""Local, append-only specification draft workspace. Never edits source files.

Drafts are working notes, with no approval or publication authority.
"""
from datetime import datetime, timezone
from contextlib import closing
from hashlib import sha256
import difflib
import json
import re
import sqlite3
from model_loader import safe_path
from interaction_preview import interaction_observation, gap_candidates, load_gap_interaction as load_interaction


class DraftConflict(ValueError):
    pass


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _path(root):
    for name in ('review.sqlite', 'review.sqlite-journal', 'review.sqlite-wal', 'review.sqlite-shm'):
        safe_path(root, '.sael-workbench/' + name)
    return safe_path(root, '.sael-workbench/review.sqlite')


def context(model, case_id, expectation_id):
    try:
        observation, preview_digest = interaction_observation(model, case_id, expectation_id)
    except KeyError as exc:
        raise DraftConflict('Draft target no longer exists or is ambiguous') from exc
    anchors = {}
    for key in observation['sourceAnchorRefs']:
        record = model.records.get(key)
        if not record or record['kind'] != 'Anchor' or key not in model.resolved:
            continue
        artifact = model.records.get(record.get('artifact'), {})
        if (artifact.get('kind') != 'Artifact' or artifact.get('artifactKind') != 'spec'
                or model.profile not in artifact.get('profiles', ())):
            continue  # Implementation evidence cannot be edited as a specification draft.
        span = model.anchor_spans[key]
        source = model.sources[record['artifact']]
        text = source.range_text(span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 16384)
        anchors[key] = dict(artifact=record['artifact'], span=span, text=text,
                            textDigest=sha256(text.encode()).hexdigest(), artifactHash=source.hash)
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, previewDigest=preview_digest,
                caseId=case_id, expectationId=expectation_id, observation=observation, anchors=anchors)


def _connect_read(path):
    return sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)


def list_drafts(model, case_id, expectation_id, offset=0):
    if type(offset) is not int or not 0 <= offset <= 1000000:
        raise ValueError('Invalid draft page')
    path = _path(model.root)
    if not path.exists():
        return [], 0
    with closing(_connect_read(path)) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 0:   # a first save that failed mid-write rolled back to an empty workspace
            return [], 0
        if version != 1:
            raise DraftConflict('Unsupported draft workspace version')
        rows = db.execute('''SELECT d.payload FROM draft_revision d
            WHERE d.case_id=? AND d.expectation_id=? AND d.revision=(
              SELECT MAX(x.revision) FROM draft_revision x WHERE x.draft_id=d.draft_id)
            ORDER BY d.draft_id LIMIT 20 OFFSET ?''', (case_id, expectation_id, offset)).fetchall()
        count = db.execute('SELECT COUNT(DISTINCT draft_id) FROM draft_revision WHERE case_id=? AND expectation_id=?',
                           (case_id, expectation_id)).fetchone()[0]
    return [json.loads(row[0]) for row in rows], count


def draft_history(model, case_id, expectation_id, draft_id, before=None):
    """Read immutable revisions for one context, newest first."""
    if not isinstance(draft_id, str) or not re.fullmatch(r'GDR-[A-F0-9]{32}', draft_id):
        raise ValueError('Invalid draft ID')
    if before is not None and (type(before) is not int or not 1 <= before < 9007199254740991):
        raise ValueError('Invalid revision cursor')
    path = _path(model.root)
    if not path.exists():
        return [], None
    with closing(_connect_read(path)) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 0:
            return [], None
        if version != 1:
            raise DraftConflict('Unsupported draft workspace version')
        rows = db.execute('''SELECT revision,payload FROM draft_revision
            WHERE case_id=? AND expectation_id=? AND draft_id=? AND (? IS NULL OR revision < ?)
            ORDER BY revision DESC LIMIT 21''',
            (case_id, expectation_id, draft_id, before, before)).fetchall()
    return [json.loads(row[1]) for row in rows[:20]], rows[19][0] if len(rows) > 20 else None


def current_draft(model, case_id, expectation_id, draft_id, revision, review_cache=None):
    if type(revision) is not int or not 1 <= revision < 9007199254740991:
        raise ValueError('Invalid revision')
    history, _ = draft_history(model, case_id, expectation_id, draft_id)
    if not history or history[0]['revision'] != revision:
        raise DraftConflict('Draft revision changed')
    draft = history[0]
    context_key = ('context', case_id, expectation_id)
    if review_cache is not None and context_key in review_cache:
        ctx = review_cache[context_key]
    else:
        ctx = context(model, case_id, expectation_id)
        if review_cache is not None:
            review_cache[context_key] = ctx
    if (draft['snapshotId'], draft['profileId'], draft['previewDigest']) != (
            ctx['snapshotId'], ctx['profileId'], ctx['previewDigest']):
        raise DraftConflict('Draft basis changed')
    anchor = ctx['anchors'].get(draft['anchorId'])
    if not anchor or anchor != draft['anchor']:
        raise DraftConflict('Source anchor changed')
    return draft, anchor


def overlapping_drafts(model, draft):
    """Find current local drafts touching the same source range, without applying them."""
    anchor = draft['anchor']
    span = anchor.get('span')
    if not span or not anchor.get('artifact'):
        return dict(status='unknown', total=None, items=[])
    path = _path(model.root)
    if not path.exists():
        return dict(status='unknown', total=None, items=[])
    # Compare half-open source ranges. Older revisions and other snapshots
    # cannot participate in a current-source conflict.
    query = """FROM draft_revision d WHERE d.draft_id != ?
      AND d.revision=(SELECT MAX(x.revision) FROM draft_revision x WHERE x.draft_id=d.draft_id)
      AND json_extract(d.payload,'$.snapshotId')=?
      AND json_extract(d.payload,'$.profileId')=?
      AND json_extract(d.payload,'$.anchor.artifact')=?
      AND (json_extract(d.payload,'$.anchor.span.startLine'),json_extract(d.payload,'$.anchor.span.startColumn')) < (?,?)
      AND (json_extract(d.payload,'$.anchor.span.endLine'),json_extract(d.payload,'$.anchor.span.endColumn')) > (?,?)"""
    args = (draft['draftId'], model.snapshot_id, model.profile, anchor['artifact'],
            span['endLine'], span['endColumn'], span['startLine'], span['startColumn'])
    with closing(_connect_read(path)) as db:
        total = db.execute('SELECT COUNT(*) ' + query, args).fetchone()[0]
        rows = db.execute("SELECT d.draft_id,d.revision,d.case_id,d.expectation_id " + query +
                          " ORDER BY d.draft_id LIMIT 50", args).fetchall()
    return dict(status='overlap' if total else 'clear', total=total,
                items=[dict(draftId=d, revision=r, caseId=c, expectationId=e) for d, r, c, e in rows],
                truncated=total > len(rows))


def export_review(model, case_id, expectation_id, draft_id, revision, *, impact_index=None, review_cache=None, work_offset=0):
    """Export a current draft as review material. Never publish or edit source."""
    draft, anchor = current_draft(model, case_id, expectation_id, draft_id, revision, review_cache)
    # A snippet diff is review evidence, not a patch applicable to the whole file.
    lines = difflib.unified_diff(anchor['text'].splitlines(keepends=True),
        draft['replacement'].splitlines(keepends=True), fromfile='original anchor', tofile='proposed anchor')
    diff = ''.join(line if line.endswith('\n') else line + '\n\\ No newline at end of anchor\n' for line in lines)
    impact = draft_impact(model, case_id, expectation_id, draft['anchorId'], impact_index=impact_index,
                          review_cache=review_cache, work_offset=work_offset)
    return dict(format='sael-gap-review-v1', status='draft', diffScope='anchor-snippet',
                draft=draft, unifiedDiff=diff, impact=impact, conflicts=overlapping_drafts(model, draft))


def case_operations(model, case_id):
    _, cases, _, _ = load_interaction(model)
    case = cases.get(case_id)
    return sorted({o['operationId'] for o in case['occurrences']}) if case else []


def draft_impact(model, case_id, expectation_id, anchor_id, *, impact_index=None, review_cache=None, work_offset=0):
    if type(work_offset) is not int or work_offset < 0:
        raise ValueError('Invalid work offset')
    from gap_workbench import downstream
    gap_key = ('gaps', case_id)
    if review_cache is not None and gap_key in review_cache:
        candidates = review_cache[gap_key]
    else:
        candidates = gap_candidates(model, case_id=case_id)
        if review_cache is not None:
            review_cache[gap_key] = candidates
    gaps = [g['id'] for g in candidates
            if expectation_id in g['expectationRefs'] and anchor_id in g['sourceAnchorRefs']]
    standing = downstream(model, dict(sourceAnchorRefs=[anchor_id]), index=impact_index)
    operations = case_operations(model, case_id)
    impact = dict(basis='shared-source-anchor', impactType='candidate', snapshotId=model.snapshot_id,
                  profileId=model.profile, dependencyScope='direct_anchor_and_owned_records',
                  unassessedDependencies=['indirect_trace', 'external_dependencies'],
                  gapRefs=sorted(gaps)[:50], gapCount=len(gaps),
                  executed='not_assessed', unassessed=['diagram', 'timing'],
                  operations=dict(ids=operations[:50], total=len(operations), basis='direct_case'))
    for name in ('requirements', 'obligations', 'patterns'):
        impact[name] = dict(ids=standing[name][:50], total=len(standing[name]),
                            nextOffset=50 if len(standing[name]) > 50 else None)
    for name in ('rtl', 'verification'):
        links = standing[name]
        by_requirement = links['byRequirement']
        impact[name] = dict(status=links['status'], targets=links['targets'], targetCount=links['targetCount'],
                            byRequirement={rid: by_requirement[rid] for rid in standing['requirements'][:50]},
                            unapprovedRequirementCount=sum(1 for state in by_requirement.values() if state != 'approved'))
    from sael.analysis.gap_impact import obligation_work
    obligation_states = obligation_work(model, standing)
    # A draft does not change the specification or discharge any downstream work.
    # Keep existing approved links visible as evidence to recheck, not as proof
    # that the proposed replacement has been implemented or verified.
    remaining = []
    records = getattr(model, 'records', {}) or {}
    work_requirements = standing['requirements'][work_offset:work_offset + 50]
    selected = set(work_requirements)
    obligations, patterns = {}, {}
    for key in standing['obligations']:
        rid = records.get(key, {}).get('requirementId')
        if rid in selected:
            obligations.setdefault(rid, []).append(key)
    for key in standing['patterns']:
        for rid in selected.intersection(records.get(key, {}).get('requirements') or ()):
            patterns.setdefault(rid, []).append(key)
    for state in obligation_states.values():
        rid = state['requirementId']
        if rid in selected:
            patterns.setdefault(rid, []).extend(state['patternIds'])
    all_patterns = sorted(set(standing['patterns']) | {
        pid for state in obligation_states.values() for pid in state['patternIds']})
    impact['patterns'] = dict(ids=all_patterns[:50], total=len(all_patterns),
                              nextOffset=50 if len(all_patterns) > 50 else None)
    for rid in work_requirements:
        rtl = standing['rtl']['byRequirement'][rid]
        verification = standing['verification']['byRequirement'][rid]
        remaining.append(dict(requirementId=rid,
            specification='draft_review_required',
            rtl='review_existing_link' if rtl == 'approved' else 'resolve_link',
            verification='review_existing_link' if verification == 'approved' else 'resolve_link',
            obligations=obligations.get(rid, [])[:50], patterns=sorted(set(patterns.get(rid, [])))[:50],
            obligationWork={oid: obligation_states[oid] for oid in obligations.get(rid, [])[:50]
                            if oid in obligation_states},
            obligationCount=len(obligations.get(rid, [])), patternCount=len(set(patterns.get(rid, []))),
            obligationNextOffset=50 if len(obligations.get(rid, [])) > 50 else None,
            patternNextOffset=50 if len(set(patterns.get(rid, []))) > 50 else None, execution='not_assessed'))
    impact['linkBasis'] = dict(gaps='direct_anchor', requirements='direct_anchor', operations='direct_case',
                               obligations='via_requirement', patterns='via_requirement', rtl='via_requirement',
                               verification='via_requirement')
    impact['remainingWork'] = dict(total=len(standing['requirements']), items=remaining,
                                   truncated=len(standing['requirements']) > work_offset + len(remaining), status='candidate')
    return impact


def draft_work_page(model, case_id, expectation_id, draft_id, revision, offset=0):
    """Read candidate work for this exact current draft and anchor, without publishing."""
    draft, _ = current_draft(model, case_id, expectation_id, draft_id, revision)
    work = draft_impact(model, case_id, expectation_id, draft['anchorId'], work_offset=offset)['remainingWork']
    if offset > work['total']:
        raise ValueError('Work offset exceeds total')
    end = offset + len(work['items'])
    return dict(draftId=draft_id, revision=revision, anchorId=draft['anchorId'],
                snapshotId=model.snapshot_id, profileId=model.profile,
                previewDigest=draft['previewDigest'], impactType='candidate',
                offset=offset, total=work['total'], items=work['items'],
                nextOffset=end if end < work['total'] else None, execution='not_assessed')


def draft_nested_work_page(model, case_id, expectation_id, draft_id, revision, requirement, collection, offset=0):
    """Page obligations or patterns belonging to a requirement in this draft's anchor scope."""
    if collection not in ('obligations', 'patterns') or type(offset) is not int or offset < 0:
        raise ValueError('Invalid work collection or offset')
    draft, _ = current_draft(model, case_id, expectation_id, draft_id, revision)
    from gap_workbench import downstream
    from sael.analysis.gap_impact import obligation_work
    standing = downstream(model, dict(sourceAnchorRefs=[draft['anchorId']]))
    if requirement not in standing['requirements']:
        raise ValueError('Requirement outside draft scope')
    states = obligation_work(model, standing)
    records = getattr(model, 'records', {}) or {}
    obligations = sorted(oid for oid in standing['obligations']
                         if records.get(oid, {}).get('requirementId') == requirement)
    if collection == 'obligations':
        items = [dict(id=oid, work=states.get(oid)) for oid in obligations]
    else:
        patterns = {pid for pid in standing['patterns'] if requirement in (records.get(pid, {}).get('requirements') or ())}
        patterns.update(pid for oid in obligations for pid in states.get(oid, {}).get('patternIds', ()))
        items = [dict(id=pid) for pid in sorted(patterns)]
    if offset > len(items):
        raise ValueError('Work offset exceeds total')
    end = min(offset + 50, len(items))
    return dict(draftId=draft_id, revision=revision, anchorId=draft['anchorId'], snapshotId=model.snapshot_id,
                profileId=model.profile, previewDigest=draft['previewDigest'], impactType='candidate',
                offset=offset, total=len(items), items=items[offset:end], nextOffset=end if end < len(items) else None,
                execution='not_assessed', requirementId=requirement, collection=collection)


def export_bundle(model, entries):
    """Validate a bounded review group against one snapshot without publishing it."""
    fields = {'caseId', 'expectationId', 'draftId', 'revision'}
    if not isinstance(entries, list) or not 1 <= len(entries) <= 20:
        raise ValueError('Expected 1–20 drafts')
    from gap_workbench import DownstreamIndex
    impact_index = DownstreamIndex(model) if len(entries) > 1 else None
    review_cache = {}
    seen, packets, spans = set(), [], {}
    for entry in entries:
        if (not isinstance(entry, dict) or set(entry) != fields or
                any(not isinstance(entry[k], str) or not re.fullmatch(r'[A-Z][A-Z0-9_-]{0,127}', entry[k])
                    for k in ('caseId', 'expectationId', 'draftId')) or entry['draftId'] in seen):
            raise ValueError('Invalid or duplicate draft')
        seen.add(entry['draftId'])
        packet = export_review(model, entry['caseId'], entry['expectationId'], entry['draftId'], entry['revision'],
                               impact_index=impact_index, review_cache=review_cache)
        anchor = packet['draft']['anchor']
        span = anchor['span']
        start = (span['startLine'], span['startColumn'])
        end = (span['endLine'], span['endColumn'])
        ranges = spans.setdefault(anchor['artifact'], [])
        if any(start < b and a < end for a, b in ranges):
            raise DraftConflict('Draft source ranges overlap')
        ranges.append((start, end))
        packets.append(packet)
    return dict(format='sael-gap-review-bundle-v1', status='draft', snapshotId=model.snapshot_id,
                profileId=model.profile, packets=packets)


def review_reference(model, gap, reference):
    """Resolve an immutable local draft revision for a gap action."""
    match = re.fullmatch(r'(GDR-[A-F0-9]{32}):([1-9][0-9]{0,14})', reference)
    if not match:
        raise ValueError('Invalid draft reference')
    path = _path(model.root)
    if not path.exists():
        raise ValueError('Draft workspace unavailable')
    with closing(_connect_read(path)) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 0:
            raise ValueError('Draft unavailable')
        if version != 1:
            raise DraftConflict('Unsupported draft workspace version')
        row = db.execute('SELECT payload FROM draft_revision WHERE draft_id=? ORDER BY revision DESC LIMIT 1',
                         (match[1],)).fetchone()
    if not row:
        raise ValueError('Draft unavailable')
    draft = json.loads(row[0])
    _validate_review_draft(model, gap, draft, int(match[2]))
    _validate_current_anchor(draft, context(model, draft['caseId'], draft['expectationId']))
    return draft


def _validate_current_anchor(draft, ctx):
    if (draft['snapshotId'], draft['profileId'], draft['previewDigest']) != (
            ctx['snapshotId'], ctx['profileId'], ctx['previewDigest']):
        raise DraftConflict('Draft basis changed')
    if ctx['anchors'].get(draft['anchorId']) != draft['anchor']:
        raise DraftConflict('Source anchor changed')


def _validate_review_draft(model, gap, draft, revision):
    if (draft['revision'] != revision or draft['snapshotId'] != model.snapshot_id
            or draft['profileId'] != model.profile or draft['previewDigest'] != gap['interactionDigest']
            or draft['caseId'] not in gap['caseRefs'] or draft['expectationId'] not in gap['expectationRefs']
            or draft['anchorId'] not in gap['sourceAnchorRefs'] or draft['anchorId'] not in model.resolved):
        raise DraftConflict('Draft revision or gap basis changed')


def review_choices(model, gap):
    """Return a bounded set of current draft references for the review form."""
    path = _path(model.root)
    if not path.exists():
        return []
    choices, contexts = [], {}
    with closing(_connect_read(path)) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 0:
            return []
        if version != 1:
            raise DraftConflict('Unsupported draft workspace version')
        if not gap['expectationRefs'] or not gap['sourceAnchorRefs']:
            return []
        expectations = ','.join('?' for _ in gap['expectationRefs'])
        anchors = ','.join('?' for _ in gap['sourceAnchorRefs'])
        for case_id in gap['caseRefs']:
            rows = db.execute(f'''SELECT d.payload FROM draft_revision d WHERE d.case_id=?
                AND d.expectation_id IN ({expectations})
                AND json_extract(d.payload, '$.snapshotId')=?
                AND json_extract(d.payload, '$.profileId')=?
                AND json_extract(d.payload, '$.previewDigest')=?
                AND json_extract(d.payload, '$.anchorId') IN ({anchors})
                AND NOT EXISTS (SELECT 1 FROM draft_revision x
                    WHERE x.draft_id=d.draft_id AND x.revision>d.revision)
                ORDER BY d.draft_id''',
                (case_id, *gap['expectationRefs'], model.snapshot_id, model.profile,
                 gap['interactionDigest'], *gap['sourceAnchorRefs']))
            for row in rows:
                draft = json.loads(row[0])
                try:
                    _validate_review_draft(model, gap, draft, draft['revision'])
                    key = (draft['caseId'], draft['expectationId'])
                    if key not in contexts:
                        contexts[key] = context(model, *key)
                    _validate_current_anchor(draft, contexts[key])
                except (ValueError, DraftConflict):
                    continue
                choices.append(draft['draftId'] + ':' + str(draft['revision']))
                if len(choices) == 40:
                    return choices
    return choices


def recheck(model, case_id, expectation_id, draft_id, revision, request_id, reason, *, verify_current=None):
    """Re-evaluate a draft's impact against the current model and append the outcome.

    The record is evidence only: it never resolves a gap or touches source files.
    """
    if not isinstance(request_id, str) or not re.fullmatch('[a-f0-9]{32}', request_id):
        raise ValueError('Invalid request ID')
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 2000:
        raise ValueError('Invalid reason')
    key = _json(dict(c=case_id, e=expectation_id, d=draft_id, r=revision, reason=reason.strip(),
                     snapshot=model.snapshot_id, profile=model.profile))
    request_digest = sha256(key.encode()).hexdigest()
    path = _path(model.root)
    history, _ = draft_history(model, case_id, expectation_id, draft_id)
    head_revision = history[0]['revision'] if history else None
    try:
        packet = export_review(model, case_id, expectation_id, draft_id, revision)
        result = dict(outcome='current', conflict=None, impact=packet['impact'], currentImpact=None)
    except DraftConflict as exc:
        history, _ = draft_history(model, case_id, expectation_id, draft_id)
        draft = next((h for h in history if h['revision'] == revision), None)
        if draft is None:
            raise ValueError('Draft revision unavailable')
        # The old basis is not current, but the same anchor may still resolve on this snapshot.
        # Its impact is evaluated fresh and kept apart from the stale record's own impact.
        try:
            ctx = context(model, case_id, expectation_id)
        except DraftConflict:
            ctx = None  # The target itself was removed; preserve the old draft and conflict.
        current = (draft_impact(model, case_id, expectation_id, draft['anchorId'])
                   if ctx and draft['anchorId'] in ctx['anchors'] else None)
        result = dict(outcome='stale', conflict=str(exc), impact=None, currentImpact=current)
    record = dict(recheckId='GRC-' + request_id.upper(), draftId=draft_id, revision=revision, caseId=case_id,
                  expectationId=expectation_id, snapshotId=model.snapshot_id, profileId=model.profile,
                  reason=reason.strip(), gapResolved=False, createdAt=datetime.now(timezone.utc).isoformat(), **result)
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS draft_recheck (
            request_id TEXT PRIMARY KEY, request_digest TEXT NOT NULL, draft_id TEXT NOT NULL,
            revision INTEGER NOT NULL, payload TEXT NOT NULL)''')
        previous = db.execute('SELECT request_digest,payload FROM draft_recheck WHERE request_id=?',
                              (request_id,)).fetchone()
        if previous:
            saved = json.loads(previous[1])
            legacy_key = _json(dict(c=case_id, e=expectation_id, d=draft_id, r=revision, reason=reason.strip()))
            legacy_digest = sha256(legacy_key.encode()).hexdigest()
            if (previous[0] != request_digest and not (
                    previous[0] == legacy_digest and saved['snapshotId'] == model.snapshot_id
                    and saved['profileId'] == model.profile)):
                raise DraftConflict('Request ID reused with different content')
            return saved
        head = db.execute('SELECT MAX(revision) FROM draft_revision WHERE draft_id=?', (draft_id,)).fetchone()[0]
        if head != head_revision:
            raise DraftConflict('Draft revision changed during recheck')
        db.execute('INSERT INTO draft_recheck VALUES (?,?,?,?,?)',
                   (request_id, request_digest, draft_id, revision, _json(record)))
        if verify_current:
            verify_current()
    return record


def list_rechecks(model, draft_id):
    if not isinstance(draft_id, str) or not re.fullmatch(r'GDR-[A-F0-9]{32}', draft_id):
        raise ValueError('Invalid draft ID')
    path = _path(model.root)
    if not path.exists():
        return []
    with closing(_connect_read(path)) as db:
        try:
            rows = db.execute('SELECT payload FROM draft_recheck WHERE draft_id=? ORDER BY rowid DESC LIMIT 50',
                              (draft_id,)).fetchall()
        except sqlite3.OperationalError:
            return []
    return [json.loads(r[0]) for r in rows]


PROPOSAL_TEXT = ('condition', 'expectation', 'timing', 'exception')


def _proposal(value):
    """Undecided values stay explicit as TBD instead of being inferred from the specification."""
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValueError('Invalid draft proposal')
    cases = value.get('affectedCases', [])
    if (not set(value) <= set(PROPOSAL_TEXT) | {'affectedCases'}
            or any(not isinstance(value.get(k, ''), str) or len(value.get(k, '').encode()) > 2000
                   for k in PROPOSAL_TEXT)
            or not isinstance(cases, list) or len(cases) > 20
            or any(not isinstance(c, str) or not re.fullmatch(r'[A-Z][A-Z0-9_-]{0,127}', c) for c in cases)):
        raise ValueError('Invalid draft proposal')
    result = {k: value.get(k, '').strip() or 'TBD' for k in PROPOSAL_TEXT}
    result['affectedCases'] = sorted(set(cases)) or ['TBD']
    return result


def save(model, body, *, verify_current=None):
    required ={'expectedSnapshotId', 'profileId', 'previewDigest', 'caseId', 'expectationId',
                'anchorId', 'draftId', 'expectedRevision', 'requestId', 'replacement', 'reason'}
    if (not required <= set(body) <= required | {'rebase', 'proposal'}
            or 'rebase' in body and type(body['rebase']) is not bool
            or not all(isinstance(body[k], str) for k in required - {'draftId', 'expectedRevision'})):
        raise ValueError('Invalid draft request')
    if (not re.fullmatch('[a-f0-9]{32}', body['requestId']) or type(body['expectedRevision']) is not int
            or not 0 <= body['expectedRevision'] < 9007199254740991 or not 1 <= len(body['reason'].strip()) <= 2000
            or len(body['replacement'].encode()) > 16384
            or body['draftId'] is not None and not re.fullmatch(r'GDR-[A-F0-9]{32}', str(body['draftId']))):
        raise ValueError('Invalid draft fields')
    proposal = _proposal(body.get('proposal'))
    request_digest = sha256(_json(body).encode()).hexdigest()
    path = _path(model.root)
    # A replay must also use the current basis. Returning an old successful
    # response here would bypass the snapshot and source checks after a change.
    if (body['expectedSnapshotId'], body['profileId']) != (model.snapshot_id, model.profile):
        raise DraftConflict('Snapshot or preview changed')
    ctx = context(model, body['caseId'], body['expectationId'])
    if (body['expectedSnapshotId'], body['profileId'], body['previewDigest']) != (
            ctx['snapshotId'], ctx['profileId'], ctx['previewDigest']):
        raise DraftConflict('Snapshot or preview changed')
    anchor = ctx['anchors'].get(body['anchorId'])
    if not anchor or body['replacement'] == anchor['text']:
        raise ValueError('Resolved anchor and changed text required')
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0, 1):
            raise DraftConflict('Unsupported draft workspace version')
        db.execute('''CREATE TABLE IF NOT EXISTS draft_revision (
            draft_id TEXT NOT NULL, revision INTEGER NOT NULL, request_id TEXT NOT NULL UNIQUE,
            request_digest TEXT NOT NULL, case_id TEXT NOT NULL, expectation_id TEXT NOT NULL,
            payload TEXT NOT NULL, PRIMARY KEY(draft_id, revision))''')
        db.execute('CREATE INDEX IF NOT EXISTS draft_context ON draft_revision(case_id, expectation_id, draft_id, revision)')
        # Metadata is indexed independently of the potentially large replacement text.
        # Existing workspaces acquire the index on their next write.
        db.execute("""CREATE INDEX IF NOT EXISTS draft_review_context ON draft_revision(
            case_id, expectation_id, json_extract(payload, '$.snapshotId'),
            json_extract(payload, '$.profileId'), json_extract(payload, '$.previewDigest'),
            json_extract(payload, '$.anchorId'), draft_id, revision)""")
        db.execute("""CREATE INDEX IF NOT EXISTS draft_source_ranges ON draft_revision(
            json_extract(payload, '$.snapshotId'), json_extract(payload, '$.profileId'),
            json_extract(payload, '$.anchor.artifact'), draft_id, revision)""")
        db.execute('PRAGMA user_version=1')
        previous = db.execute('SELECT request_digest,payload FROM draft_revision WHERE request_id=?',
                              (body['requestId'],)).fetchone()
        if previous:
            if previous[0] != request_digest:
                raise DraftConflict('Request ID reused with different content')
            if verify_current:
                verify_current()
            return json.loads(previous[1])
        draft_id = body['draftId'] or 'GDR-' + body['requestId'].upper()
        head = db.execute('SELECT revision,payload FROM draft_revision WHERE draft_id=? ORDER BY revision DESC LIMIT 1',
                          (draft_id,)).fetchone()
        if (head[0] if head else 0) != body['expectedRevision'] or (body['draftId'] is None) != (head is None):
            raise DraftConflict('Draft revision changed')
        if head:
            old = json.loads(head[1])
            if (old['caseId'], old['expectationId'], old['anchorId'], old['profileId']) != (
                    body['caseId'], body['expectationId'], body['anchorId'], ctx['profileId']):
                raise DraftConflict('Draft target changed')
            changed_base = (old['snapshotId'], old['previewDigest']) != (ctx['snapshotId'], ctx['previewDigest'])
            if changed_base != (body.get('rebase') is True):
                raise DraftConflict('Explicit rebase required for changed base')
        elif body.get('rebase'):
            raise ValueError('Cannot rebase a new draft')
        result = dict(draftId=draft_id, revision=body['expectedRevision']+1, status='draft',
                      snapshotId=ctx['snapshotId'], profileId=ctx['profileId'], previewDigest=ctx['previewDigest'],
                      caseId=body['caseId'], expectationId=body['expectationId'], anchorId=body['anchorId'],
                      rebasedFromRevision=body['expectedRevision'] if body.get('rebase') else None,
                      anchor=anchor, replacement=body['replacement'], reason=body['reason'].strip(),
                      proposal=proposal, createdAt=datetime.now(timezone.utc).isoformat())
        db.execute('INSERT INTO draft_revision VALUES (?,?,?,?,?,?,?)', (draft_id, result['revision'],
            body['requestId'], request_digest, body['caseId'], body['expectationId'], _json(result)))
        # External editors do not participate in the publication lock. Check
        # again inside the transaction so a changed basis rolls back the insert.
        if verify_current:
            verify_current()
    return result
