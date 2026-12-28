"""Read-only SEC-006 IP scope and obligation pages for the Workbench."""
import json
from pathlib import Path
import sqlite3

import extraction_perspectives as common
import ip_perspective_packs as packs_model
from source_coverage_ledger import _digest


def binding(scope, manifest, packs):
    return (scope['coverageScopeId'], scope['generation'], _digest(manifest), _digest(packs))


def build_page(scope, manifest, packs, *, ip_scope=None, pack_id=None, offset=0, limit=50,
               db=None, common_db=None, unassigned_offset=0):
    if (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100
            or type(unassigned_offset) is not int or unassigned_offset < 0):
        raise ValueError('invalid page')
    if (manifest.get('coverageScopeId') != scope['coverageScopeId'] or
            manifest.get('snapshotId') != scope['snapshotId'] or
            manifest.get('profileId') != scope['profileId'] or
            manifest.get('decompositionDigest') != scope['decompositionDigest']):
        raise ValueError('IP manifest belongs to a different source scope')
    errors = packs_model.validate_manifest(manifest, packs) + packs_model.validate_packs(packs)
    if errors:
        raise ValueError('; '.join(errors))
    source = {e['occurrenceId']: e for e in scope['entries']
              if e['processingRole'] == 'PRIMARY' and e.get('occurrenceId')}
    scopes = manifest['scopes']
    assigned, issues = set(), packs_model.scope_issues(scopes, packs)
    for item in scopes:
        occurrences = item.get('occurrences')
        if not isinstance(occurrences, list) or len(set(occurrences)) != len(occurrences):
            raise ValueError('invalid occurrence list: ' + item['scopeId'])
        if any(o not in source for o in occurrences):
            raise ValueError('unknown occurrence in ' + item['scopeId'])
        if item['status'] == 'confirmed':
            assigned.update(occurrences)
    unassigned = sorted(set(source) - assigned)
    library = common.common_library()
    if common_db is not None:
        selected_library = common_db.execute('SELECT body FROM selections JOIN libraries USING(scope,generation,digest) '
            'WHERE scope=? AND generation=?', (scope['coverageScopeId'], scope['generation'])).fetchone()
        if selected_library:
            library = json.loads(selected_library[0])
    common_perspectives = common.active_perspectives(library)
    common_ids = [p['perspectiveId'] for p in common_perspectives]
    common_revisions = {p['perspectiveId']: p['revision'] for p in common_perspectives}
    questions = {('COMMON', p['perspectiveId']): p['question']
                 for p in common_perspectives}
    for pack in packs.values():
        questions.update({(pack['packId'], p['id']): p['question'] for p in pack['perspectives']})
    plans = []
    for item in scopes:
        rows, exclusions = packs_model.scope_plan(item, packs, common_ids)
        for row in rows:
            if row['packId'] == 'COMMON':
                row['revision'] = common_revisions[row['perspectiveId']]
        plans.append((item, rows, exclusions))
    selected = [p for p in plans if not ip_scope or p[0]['scopeId'] == ip_scope]
    if ip_scope and not selected:
        raise KeyError('unknown IP scope')
    available_packs = sorted({r['packId'] for _, rows, _ in plans for r in rows})
    if pack_id:
        if pack_id not in available_packs:
            raise ValueError('unknown pack')
        selected = [(s, [r for r in rows if r['packId'] == pack_id], ex) for s, rows, ex in selected]
    common_digest = common.library_digest(library)
    total = sum(len(item['occurrences']) * len(rows) for item, rows, _ in selected)
    key = binding(scope, manifest, packs) if db is not None else None
    items, position = [], 0
    for item, rows, _ in selected:
        width = len(rows)
        count = len(item['occurrences']) * width
        start, stop = max(0, offset - position), min(count, offset + limit - position)
        for index in range(start, max(start, stop)):
            occurrence = item['occurrences'][index // width]
            row = rows[index % width]
            items.append(dict(scopeId=item['scopeId'], occurrenceId=occurrence,
                              locator=source[occurrence].get('locator'),
                              question=questions[(row['packId'], row['perspectiveId'])],
                              result=None, **row))
        position += count
    # Batch page lookups. The primary keys bind results to this exact scope and revision.
    common_keys = [(r['occurrenceId'], r['perspectiveId'], r['revision'])
                   for r in items if r['packId'] == 'COMMON']
    ip_keys = [(r['scopeId'], r['occurrenceId'], r['packId'], r['revision'], r['perspectiveId'])
               for r in items if r['packId'] != 'COMMON']
    latest = {}
    if common_db is not None and common_keys:
        values = ','.join('(?,?,?)' for _ in common_keys)
        records = common_db.execute('WITH wanted(occurrence,perspective,revision) AS (VALUES '
            + values + ') SELECT r.occurrence,r.perspective,r.revision,r.body FROM wanted w JOIN results r '
            'ON r.occurrence=w.occurrence AND r.perspective=w.perspective AND r.revision=w.revision '
            'WHERE r.scope=? AND r.generation=? AND r.library=? ORDER BY r.attempt DESC',
            (*(v for k in common_keys for v in k), scope['coverageScopeId'], scope['generation'], common_digest))
        for occurrence, perspective, revision, body in records:
            latest.setdefault(('COMMON', occurrence, perspective, revision), body)
    if db is not None and ip_keys:
        values = ','.join('(?,?,?,?,?)' for _ in ip_keys)
        records = db.execute('WITH wanted(ip_scope,occurrence,pack,revision,perspective) AS (VALUES '
            + values + ') SELECT r.ip_scope,r.occurrence,r.pack,r.revision,r.perspective,r.body '
            'FROM wanted w JOIN results r ON r.ip_scope=w.ip_scope AND r.occurrence=w.occurrence '
            'AND r.pack=w.pack AND r.revision=w.revision AND r.perspective=w.perspective '
            'WHERE r.coverage=? AND r.generation=? AND r.manifest=? AND r.packs=? ORDER BY r.attempt DESC',
            (*(v for k in ip_keys for v in k), *key))
        for sid, occurrence, pack, revision, perspective, body in records:
            latest.setdefault((sid, occurrence, pack, revision, perspective), body)
    for row in items:
        k = (('COMMON', row['occurrenceId'], row['perspectiveId'], row['revision'])
             if row['packId'] == 'COMMON' else
             (row['scopeId'], row['occurrenceId'], row['packId'], row['revision'], row['perspectiveId']))
        if k in latest:
            row['result'] = json.loads(latest[k])
    summary = None
    if db is not None:
        stored = db.execute('SELECT body FROM summaries WHERE coverage=? AND generation=? AND manifest=? AND packs=?', key).fetchone()
        summary = json.loads(stored[0]) if stored else None
    return dict(items=items, total=total, summary=summary, packs=available_packs,
                nextOffset=offset + limit if offset + limit < total else None,
                scopes=[dict(id=s['scopeId'], parent=s.get('parent'), status=s['status'],
                             ipKinds=s.get('ipKinds', []), packs=sorted({r['packId'] for r in rows}))
                        for s, rows, _ in plans],
                expected=packs_model.obligation_count(scopes, packs, common_ids),
                issues=issues, unassignedCount=len(unassigned), unassigned=unassigned[unassigned_offset:unassigned_offset+limit],
                unassignedOffset=unassigned_offset,
                nextUnassignedOffset=unassigned_offset+limit if unassigned_offset+limit < len(unassigned) else None,
                exclusions=[e for _, _, excluded in plans for e in excluded])


def workbench_page(root, snapshot, profile, coverage_scope=None, ip_scope=None, offset=0, limit=50,
                   pack_id=None, unassigned_offset=0):
    import security_confidentiality
    path = security_confidentiality.check_relative_path(root, '.sael/coverage/source.sqlite3')
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, '.sael/coverage/source.sqlite3' + suffix)
    manifest_path = security_confidentiality.check_relative_path(root, '.sael/coverage/ip-scopes.json')
    result_path = security_confidentiality.check_relative_path(root, '.sael/coverage/ip-perspectives.sqlite3')
    common_path = security_confidentiality.check_relative_path(root, '.sael/coverage/perspectives.sqlite3')
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, '.sael/coverage/ip-perspectives.sqlite3' + suffix)
        security_confidentiality.check_relative_path(root, '.sael/coverage/perspectives.sqlite3' + suffix)
    if not path.exists() or not manifest_path.exists():
        return dict(available=False, scopes=[])
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf8'))
    import readonly_scope_cache
    db = common_db = None
    try:
        scopes, scope = readonly_scope_cache.current_scope(root, snapshot, profile, coverage_scope)
        if not coverage_scope:
            return dict(available=True, scopes=scopes)
        packs = packs_model.load_packs()
        if result_path.exists():
            db = sqlite3.connect(result_path.resolve().as_uri() + '?mode=ro', uri=True)
        if common_path.exists():
            common_db = sqlite3.connect(common_path.resolve().as_uri() + '?mode=ro', uri=True)
        return dict(available=True, coverageScopes=scopes,
                    **build_page(scope, manifest, packs, ip_scope=ip_scope, pack_id=pack_id,
                                 offset=offset, limit=limit, db=db, common_db=common_db,
                                 unassigned_offset=unassigned_offset))
    finally:
        if db:
            db.close()
        if common_db:
            common_db.close()
