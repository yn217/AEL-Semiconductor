"""SEC-014 evidence projections from committed structured drafts, scoped to a plan shard."""
import json
import re
from pathlib import Path

import ai_task_planner as planner
import source_evidence_links as evidence
from source_evidence_store import EvidenceStore, preview_edit
from security_confidentiality import check_relative_path
import planner_workbench as workbench


def projection(root, snapshot, profile, shard, ledger):
    from origin_workbench import current_scope
    _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
    docs = {d['revisionId']: d for d in scope['documents']}
    name = '.sael/coverage/identity.sqlite3'
    path = check_relative_path(root, name)
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, name + suffix)
    identity = workbench.readonly(path)
    manifest, sections, sources = dict(documents={}), [], {}
    try:
        for oid, ref in shard['occurrenceRefs'].items():
            if ref.get('status') != 'available':
                continue
            revision, source_id = ref['version'], ref['documentId']
            doc = docs.get(revision)
            if not doc or doc['sourceId'] != source_id or not doc.get('sha256'):
                raise ValueError('source revision unavailable')
            row = identity.execute('SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?',
                                   (oid, ref['digest'])).fetchone()
            if not row or row[0] is None:
                raise ValueError('source content unavailable')
            text = row[0]
            d = manifest['documents'].setdefault(revision, dict(sourceId=source_id, digest=doc['sha256'],
                occurrences={}, occurrenceTexts={}, occurrenceDigests={}))
            if d['sourceId'] != source_id:
                raise ValueError('ambiguous document revision')
            d['occurrences'][oid] = ref.get('locator')
            d['occurrenceTexts'][oid] = text
            d['occurrenceDigests'][oid] = ref['digest']
            sources[oid] = (source_id, revision, doc['sha256'], ref['digest'], text)
            if text:
                # Sentence boundaries are candidates. Conditions and exceptions remain subject to review.
                boundaries = [0] + [m.end() for m in re.finditer(r'[。！？]|[.!?](?=\s+[A-Z])|\n+', text)]
                if boundaries[-1] != len(text):
                    boundaries.append(len(text))
                for start, end in zip(boundaries, boundaries[1:]):
                    if text[start:end].strip():
                        sections.append(dict(sectionId='SEC-' + planner.digest([revision, oid, start, end])[:24],
                            documentRevisionId=revision, occurrenceId=oid, start=start, end=end,
                            textView='OCCURRENCE', granularity='SENTENCE_CANDIDATE',
                            sourceLocator=ref.get('locator')))
    finally:
        identity.close()
    requirements, links = {}, []
    task_ids = sorted({t['taskId'] for t in shard['plan'].get('tasks', [])})
    def scoped_results():
        for start in range(0, len(task_ids), 500):
            part = task_ids[start:start + 500]
            marks = ','.join('?' for _ in part)
            yield from ledger.db.execute('SELECT task_id,key,payload FROM results WHERE task_id IN (' + marks +
                                         ') ORDER BY task_id,key', part)
    for row in scoped_results():
        payload = json.loads(row['payload'])
        record = payload.get('outputRecord')
        if not isinstance(record, dict):
            continue
        for draft in record.get('requirements', []):
            rid = 'DRAFT-' + planner.digest([row['task_id'], row['key'], draft['localDraftId']])[:24]
            origin = 'EXPLICIT' if draft['origin'] == 'EXPLICIT' else 'INFERRED'
            fields = {'/statement': dict(origin=origin)}
            for field in ('condition', 'effect', 'unformalized', 'timing', 'relatedObligations'):
                if field in draft:
                    fields['/' + field] = dict(origin=origin)
            requirements[rid] = dict(revision=1, fields=fields, statement=draft['statement'])
            for ev in draft['evidence']:
                oid = ev['occurrenceId']
                if oid not in sources:
                    continue
                sid, rev, digest, occurrence_digest, text = sources[oid]
                matches = evidence.find_occurrences(text, ev['quote'])
                start, end = matches[0] if len(matches) == 1 else (-1, -1)
                locator = dict(kind='TEXT_SPAN', textView='OCCURRENCE', offsetUnit='UNICODE_CODE_POINT',
                               start=start, end=end)
                lid = 'EVID-' + planner.digest([rid, oid, ev['quote'], locator])[:24]
                links.append(dict(linkId=lid, requirementDraftId=rid, requirementRevision=1,
                    fieldPath='/statement', sourceId=sid, documentRevisionId=rev, sourceDigest=digest,
                    occurrenceId=oid, occurrenceDigest=occurrence_digest, locator=locator, quote=ev['quote'],
                    role='PRIMARY', proposedBy='AI', semanticStatus='PENDING', reviewStatus='PENDING',
                    quoteCandidates=matches if len(matches) != 1 else []))
    unique = {l['linkId']: l for l in links}
    return manifest, requirements, sections, list(unique.values())


def evaluate(root, snapshot, profile, shard, ledger, review=None, actor=None, manual=None):
    manifest, reqs, sections, candidates = projection(root, snapshot, profile, shard, ledger)
    has_store = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='evidence_link'").fetchone()
    path = ledger.db.execute('PRAGMA database_list').fetchone()[2]
    store = EvidenceStore(path) if has_store else None
    try:
        version = store.version() if store else 0
        old = store.links_for_requirements(reqs) if store else []
    finally:
        if store:
            store.close()
    existing = {l['linkId']: l for l in old}
    # Retain human decisions only for the identical source and draft link.
    links = [dict(existing.get(l['linkId'], l)) for l in candidates]
    for l in old:
        if l.get('proposedBy') == 'HUMAN' and l['requirementDraftId'] in reqs:
            links.append(dict(l))
    if manual is not None:
        keys = {'requirementDraftId', 'fieldPath', 'documentRevisionId', 'occurrenceId', 'start', 'end', 'role'}
        if not isinstance(manual, dict) or set(manual) != keys or not actor or manual['role'] not in (*evidence.ROLES, evidence.CONTEXT):
            raise ValueError('invalid manual link')
        rid, field = manual['requirementDraftId'], manual['fieldPath']
        doc = manifest['documents'].get(manual['documentRevisionId'])
        oid, start, end = manual['occurrenceId'], manual['start'], manual['end']
        text = (doc or {}).get('occurrenceTexts', {}).get(oid)
        if rid not in reqs or field not in reqs[rid]['fields'] or text is None or type(start) is not int or \
                type(end) is not int or not 0 <= start < end <= len(text):
            raise ValueError('manual link source or field invalid')
        locator = dict(kind='TEXT_SPAN', textView='OCCURRENCE', offsetUnit='UNICODE_CODE_POINT', start=start, end=end)
        lid = 'EVID-' + planner.digest([rid, field, manual['documentRevisionId'], oid, locator, manual['role']])[:24]
        if not any(l['linkId'] == lid for l in links):
            links.append(dict(linkId=lid, requirementDraftId=rid, requirementRevision=1, fieldPath=field,
                sourceId=doc['sourceId'], documentRevisionId=manual['documentRevisionId'], sourceDigest=doc['digest'],
                occurrenceId=oid, occurrenceDigest=doc['occurrenceDigests'][oid], locator=locator,
                quote=text[start:end], role=manual['role'], proposedBy='HUMAN', proposedByActor=actor,
                semanticStatus='PENDING', reviewStatus='PENDING'))
    if review is not None:
        if not isinstance(review, dict) or set(review) != {'linkId', 'semanticStatus'} or review['semanticStatus'] not in (
                'SUPPORTED', 'PARTIALLY_SUPPORTED', 'CONTRADICTED', 'UNCERTAIN') or not actor:
            raise ValueError('invalid evidence review')
        link = next((l for l in links if l['linkId'] == review['linkId']), None)
        if not link:
            raise ValueError('evidence link unavailable')
        check = evidence.inspect_link(link, manifest, reqs)
        if check['locationStatus'] != 'VERIFIED' or check['quoteStatus'] != 'EXACT' or \
                'L4_QUOTE_AMBIGUOUS_OCCURRENCES' in check['diagnostics']:
            raise ValueError('verify source location and exact quote before review')
        link.update(semanticStatus=review['semanticStatus'], reviewStatus='APPROVED', approvedBy=actor)
    report = evidence.build_ledger(links, manifest, reqs, sections, denominator_provisional=True)
    diff = preview_edit(old, links)
    token = planner.digest([version, diff['digest'], manifest, reqs])
    source_index = []
    for sec in sections:
        doc = manifest['documents'][sec['documentRevisionId']]
        text = doc['occurrenceTexts'][sec['occurrenceId']][sec['start']:sec['end']]
        source_index.append(dict(sec, text=text[:1000], textTruncated=len(text) > 1000))
    return dict(version=version, links=links, ledger=report, previewDigest=token, diff=diff, sourceIndex=source_index,
                scopeLinkIds=[l['linkId'] for l in old])


def action(root, snapshot, profile, shard, ledger, operation, actor, reason, payload):
    review = payload.get('review') if isinstance(payload, dict) else None
    manual = payload.get('manual') if isinstance(payload, dict) else None
    if review is not None and not operation.startswith('evidence-review'):
        raise ValueError('review only allowed in review operation')
    if operation.startswith('evidence-review') and review is None:
        raise ValueError('review required')
    if manual is not None and not operation.startswith('evidence-link') or operation.startswith('evidence-link') and manual is None:
        raise ValueError('manual link required only for link operations')
    result = evaluate(root, snapshot, profile, shard, ledger, review, actor, manual)
    commit = operation in ('evidence-refresh', 'evidence-review', 'evidence-link')
    if commit:
        if not isinstance(payload, dict) or payload.get('previewDigest') != result['previewDigest']:
            raise ValueError('evidence preview changed')
        path = ledger.db.execute('PRAGMA database_list').fetchone()[2]
        store = EvidenceStore(path)
        try:
            store.commit(result['links'], result['ledger'], actor, reason, result['version'], result['diff']['digest'],
                         scope_link_ids=result['scopeLinkIds'])
        finally:
            store.close()
    return dict(version=result['version'] + int(commit), previewDigest=result['previewDigest'],
        diff=result['diff'], links=result['links'], fields=result['ledger']['fields'],
        sections=result['ledger']['sections'], metrics=result['ledger']['metrics'],
        sourceToRequirements=result['ledger']['sourceToRequirements'],
        requirementToSources=result['ledger']['requirementToSources'],
        sourceIndex=result['sourceIndex'],
        linkResults=result['ledger']['linkResults'], reviewObligations=result['ledger']['reviewObligations'])
