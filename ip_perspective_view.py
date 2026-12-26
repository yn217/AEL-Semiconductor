"""Read-only SEC-006 IP scope and obligation pages for the Workbench."""
import json
from pathlib import Path
import sqlite3

import extraction_perspectives as common
import ip_perspective_packs as packs_model
from source_coverage_ledger import _digest
from source_coverage_store import SourceCoverageStore


def binding(scope, manifest, packs):
    return (scope['coverageScopeId'], scope['generation'], _digest(manifest), _digest(packs))


def build_page(scope, manifest, packs, *, ip_scope=None, offset=0, limit=50, db=None):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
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
    common_ids = [p['perspectiveId'] for p in common.active_perspectives(common.common_library())]
    questions = {('COMMON', p['perspectiveId']): p['question']
                 for p in common.active_perspectives(common.common_library())}
    for pack in packs.values():
        questions.update({(pack['packId'], p['id']): p['question'] for p in pack['perspectives']})
    plans = []
    for item in scopes:
        rows, exclusions = packs_model.scope_plan(item, packs, common_ids)
        plans.append((item, rows, exclusions))
    selected = [p for p in plans if not ip_scope or p[0]['scopeId'] == ip_scope]
    if ip_scope and not selected:
        raise KeyError('unknown IP scope')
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
            result = None
            if db is not None:
                stored = db.execute('SELECT body FROM results WHERE coverage=? AND generation=? AND manifest=? '
                    'AND packs=? AND ip_scope=? AND occurrence=? AND pack=? AND revision=? AND perspective=? '
                    'ORDER BY attempt DESC LIMIT 1',
                    (*key, item['scopeId'], occurrence, row['packId'], row['revision'], row['perspectiveId'])).fetchone()
                result = json.loads(stored[0]) if stored else None
            items.append(dict(scopeId=item['scopeId'], occurrenceId=occurrence,
                              locator=source[occurrence].get('locator'), question=questions[(row['packId'], row['perspectiveId'])],
                              result=result, **row))
        position += count
    summary = None
    if db is not None:
        stored = db.execute('SELECT body FROM summaries WHERE coverage=? AND generation=? AND manifest=? AND packs=?', key).fetchone()
        summary = json.loads(stored[0]) if stored else None
    return dict(items=items, total=total, summary=summary, nextOffset=offset + limit if offset + limit < total else None,
                scopes=[dict(id=s['scopeId'], parent=s.get('parent'), status=s['status'],
                             ipKinds=s.get('ipKinds', []), packs=sorted({r['packId'] for r in rows}))
                        for s, rows, _ in plans],
                expected=packs_model.obligation_count(scopes, packs, common_ids),
                issues=issues, unassignedCount=len(unassigned), unassigned=unassigned[:limit],
                exclusions=[e for _, _, excluded in plans for e in excluded])


def workbench_page(root, snapshot, profile, coverage_scope=None, ip_scope=None, offset=0, limit=50):
    import security_confidentiality
    path = security_confidentiality.check_relative_path(root, '.sael/coverage/source.sqlite3')
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, '.sael/coverage/source.sqlite3' + suffix)
    manifest_path = security_confidentiality.check_relative_path(root, '.sael/coverage/ip-scopes.json')
    result_path = security_confidentiality.check_relative_path(root, '.sael/coverage/ip-perspectives.sqlite3')
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, '.sael/coverage/ip-perspectives.sqlite3' + suffix)
    if not path.exists() or not manifest_path.exists():
        return dict(available=False, scopes=[])
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf8'))
    store = SourceCoverageStore(path, readonly=True)
    db = None
    try:
        scopes = store.list_scopes(snapshot, profile)
        if not coverage_scope or not any(s['scopeId'] == coverage_scope for s in scopes):
            return dict(available=True, scopes=scopes)
        scope = store.load_scope(coverage_scope)
        if scope['snapshotId'] != snapshot or scope['profileId'] != profile:
            raise KeyError('scope changed')
        packs = packs_model.load_packs()
        if result_path.exists():
            db = sqlite3.connect(result_path.resolve().as_uri() + '?mode=ro', uri=True)
        return dict(available=True, coverageScopes=scopes,
                    **build_page(scope, manifest, packs, ip_scope=ip_scope, offset=offset, limit=limit, db=db))
    finally:
        if db:
            db.close()
        store.close()
