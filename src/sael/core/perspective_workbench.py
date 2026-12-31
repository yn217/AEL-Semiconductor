"""Local SEC-005 obligation evidence store and paged Workbench view."""
import argparse
import json
from pathlib import Path
import sqlite3

import extraction_perspectives as model
from source_coverage_store import SourceCoverageStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS libraries (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, digest TEXT NOT NULL, body TEXT NOT NULL,
 PRIMARY KEY(scope,generation,digest));
CREATE TABLE IF NOT EXISTS selections (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, digest TEXT NOT NULL,
 PRIMARY KEY(scope,generation));
CREATE TABLE IF NOT EXISTS library_history (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, digest TEXT NOT NULL, body_digest TEXT NOT NULL,
 body TEXT NOT NULL, PRIMARY KEY(scope,generation,digest,body_digest));
CREATE TABLE IF NOT EXISTS result_carryover (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, library TEXT NOT NULL, occurrence TEXT NOT NULL,
 perspective TEXT NOT NULL, revision INTEGER NOT NULL, attempt INTEGER NOT NULL, origin_library TEXT NOT NULL,
 PRIMARY KEY(scope,generation,library,occurrence,perspective,revision,attempt));
CREATE TABLE IF NOT EXISTS results (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, library TEXT NOT NULL,
 occurrence TEXT NOT NULL, perspective TEXT NOT NULL, revision INTEGER NOT NULL,
 attempt INTEGER NOT NULL, body TEXT NOT NULL,
 PRIMARY KEY(scope,generation,library,occurrence,perspective,revision,attempt));
CREATE TABLE IF NOT EXISTS summaries (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, library TEXT NOT NULL, body TEXT NOT NULL,
 PRIMARY KEY(scope,generation,library));
CREATE TABLE IF NOT EXISTS requeue_requests (
 id TEXT PRIMARY KEY, scope TEXT NOT NULL, generation INTEGER NOT NULL, library TEXT NOT NULL,
 occurrence TEXT NOT NULL, perspective TEXT NOT NULL, revision INTEGER NOT NULL,
 after_attempt INTEGER NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL, created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS requeue_scope ON requeue_requests(scope,generation,library,occurrence,perspective,revision);
"""


def pending_requeues(db, scope, library_digest):
    """Return requests still awaiting a newer result attempt."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='requeue_requests'").fetchone():
        return set()
    rows = db.execute('''SELECT DISTINCT q.occurrence,q.perspective,q.revision FROM requeue_requests q
        WHERE q.scope=? AND q.generation=? AND q.library=? AND NOT EXISTS
        (SELECT 1 FROM results r WHERE r.scope=q.scope AND r.generation=q.generation AND r.library=q.library
         AND r.occurrence=q.occurrence AND r.perspective=q.perspective AND r.revision=q.revision
         AND r.attempt>q.after_attempt)''',
        (scope['coverageScopeId'], scope['generation'], library_digest))
    return set(rows)


def request_requeue(root, snapshot, profile, scope_id, generation, occurrence, perspective, actor, reason,
                    expected_library=None):
    return request_requeues(root, snapshot, profile, scope_id, generation, [(occurrence, perspective)],
                            actor, reason, expected_library)[0]


def request_requeues(root, snapshot, profile, scope_id, generation, targets, actor, reason, expected_library=None):
    """Validate and register a bounded assignment in one transaction."""
    import security_confidentiality
    import readonly_scope_cache
    import time
    import uuid
    if (not isinstance(targets, (list, tuple)) or not 1 <= len(targets) <= 200 or
            any(not isinstance(t, (list, tuple)) or len(t) != 2 for t in targets) or
            not all(isinstance(s, str) and s.strip() and len(s) <= 500 for s in
                    (scope_id, actor, reason, *(v for t in targets for v in t)))):
        raise ValueError('scope, occurrence, perspective, actor and reason required')
    _, scope = readonly_scope_cache.current_scope(root, snapshot, profile, scope_id)
    if type(generation) is not int or scope['generation'] != generation:
        raise ValueError('scope generation changed')
    occurrences = {e['occurrenceId'] for e in primary(scope)}
    if any(occurrence not in occurrences for occurrence, _ in targets):
        raise ValueError('occurrence outside scope')
    path = security_confidentiality.check_relative_path(root, '.sael/coverage/perspectives.sqlite3')
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, '.sael/coverage/perspectives.sqlite3' + suffix)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        db.executescript(SCHEMA)
        db.execute('BEGIN IMMEDIATE')
        _, current = readonly_scope_cache.current_scope(root, snapshot, profile, scope_id)
        if (current['generation'], current['storeVersion']) != (scope['generation'], scope['storeVersion']):
            raise ValueError('scope changed; reload')
        key = (scope_id, scope['generation'])
        row = db.execute('SELECT body FROM selections JOIN libraries USING(scope,generation,digest) '
                         'WHERE scope=? AND generation=?', key).fetchone()
        library = json.loads(row[0]) if row else model.common_library()
        active = {p['perspectiveId']: p['revision'] for p in model.active_perspectives(library)}
        if any(perspective not in active for _, perspective in targets):
            raise ValueError('unknown active perspective')
        digest = model.library_digest(library)
        if expected_library is not None and digest != expected_library:
            raise ValueError('perspective library changed; preview again')
        pending = pending_requeues(db, scope, digest)
        results = []
        for occurrence, perspective in targets:
            revision = active[perspective]
            identity = (occurrence, perspective, revision)
            if identity in pending:
                results.append(dict(status='ALREADY_QUEUED'))
                continue
            attempt = db.execute('SELECT COALESCE(MAX(attempt),0) FROM results WHERE scope=? AND generation=? '
                                 'AND library=? AND occurrence=? AND perspective=? AND revision=?',
                                 (*key, digest, occurrence, perspective, revision)).fetchone()[0]
            request_id = 'RQ-' + uuid.uuid4().hex
            db.execute('INSERT INTO requeue_requests VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (request_id, *key, digest, occurrence, perspective, revision, attempt, actor, reason, time.time()))
            pending.add(identity)
            results.append(dict(status='QUEUED', requestId=request_id, afterAttempt=attempt))
        db.execute('COMMIT')
        return results
    except Exception:
        if db.in_transaction:
            db.execute('ROLLBACK')
        raise
    finally:
        db.close()


def primary(scope):
    return [e for e in scope['entries'] if e['processingRole'] == 'PRIMARY' and e.get('occurrenceId')]


def save_library(db, key, library):
    """Preserve name-only revisions while rejecting different contracts under the same digest."""
    import hashlib
    digest = model.library_digest(library)
    body = json.dumps(library, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    row = db.execute('SELECT body FROM libraries WHERE scope=? AND generation=? AND digest=?',
                     (*key, digest)).fetchone()
    if row:
        old = json.loads(row[0])
        if model.contract_digest(old) != model.contract_digest(library):
            raise ValueError('different perspective contract uses the same revision')
        old_history, new_history = old['history'], library['history']
        if new_history[:len(old_history)] == old_history and len(new_history) > len(old_history):
            db.execute('UPDATE libraries SET body=? WHERE scope=? AND generation=? AND digest=?', (body, *key, digest))
        elif old_history[:len(new_history)] != new_history or (len(old_history) == len(new_history) and old != library):
            raise ValueError('perspective history conflict')
        old_body = json.dumps(old, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        db.execute('INSERT OR IGNORE INTO library_history VALUES(?,?,?,?,?)',
                   (*key, digest, hashlib.sha256(old_body.encode()).hexdigest(), old_body))
    else:
        db.execute('INSERT INTO libraries VALUES(?,?,?,?)', (*key, digest, body))
    db.execute('INSERT OR IGNORE INTO library_history VALUES(?,?,?,?,?)',
               (*key, digest, hashlib.sha256(body.encode()).hexdigest(), body))
    return digest


def carry_forward(db, key, digest, library, bindings):
    """Reuse only independently valid results for unchanged perspective contracts in this scope."""
    selected = db.execute('SELECT digest,body FROM selections JOIN libraries USING(scope,generation,digest) '
                          'WHERE scope=? AND generation=?', key).fetchone()
    if not selected or selected[0] == digest:
        return
    old_digest, old_body = selected
    old = json.loads(old_body)['perspectives']
    current = library['perspectives']
    if not set(old) <= set(current):
        raise ValueError('perspectives must be disabled, never removed')
    reusable = {}
    for pid, previous in old.items():
        p = current[pid]
        if p['namespace'] != previous['namespace'] or p['revision'] < previous['revision']:
            raise ValueError('perspective identity or revision changed invalidly')
        if p['revision'] == previous['revision']:
            if model.perspective_contract(p) != model.perspective_contract(previous):
                raise ValueError('perspective contract changed without a revision')
            if previous['lifecycle'] == 'DISABLED' and p['lifecycle'] == 'ACTIVE':
                raise ValueError('disabled perspective cannot be silently reactivated')
            if p['lifecycle'] == previous['lifecycle'] == 'ACTIVE':
                reusable[pid] = p['revision']
    rows = db.execute('SELECT occurrence,perspective,revision,attempt,body FROM results '
                      'WHERE scope=? AND generation=? AND library=?', (*key, old_digest))
    for occurrence, pid, revision, attempt, body in rows:
        binding = bindings.get(occurrence)
        if reusable.get(pid) != revision or not binding:
            continue
        result = json.loads(body)
        if result.get('inputDigest') != binding['hash'] or model._result_errors(
                result, binding['text'], binding.get('image')):
            continue
        inserted = db.execute('INSERT OR IGNORE INTO results VALUES(?,?,?,?,?,?,?,?)',
                              (*key, digest, occurrence, pid, revision, attempt, body))
        if inserted.rowcount:
            db.execute('INSERT OR IGNORE INTO result_carryover VALUES(?,?,?,?,?,?,?,?)',
                       (*key, digest, occurrence, pid, revision, attempt, old_digest))
    pending = pending_requeues(db, dict(coverageScopeId=key[0], generation=key[1]), old_digest)
    for occurrence, pid, revision in pending:
        if reusable.get(pid) != revision:
            continue
        requests = db.execute('SELECT id,after_attempt,actor,reason,created FROM requeue_requests '
                              'WHERE scope=? AND generation=? AND library=? AND occurrence=? AND perspective=? AND revision=?',
                              (*key, old_digest, occurrence, pid, revision)).fetchall()
        for request_id, after, actor, reason, created in requests:
            new_id = 'RQ-' + uuid.uuid5(uuid.NAMESPACE_URL, request_id + ':' + digest).hex
            db.execute('INSERT OR IGNORE INTO requeue_requests VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (new_id, *key, digest, occurrence, pid, revision, after, actor, reason, created))


def import_results(db, scope, library, results, bindings):
    """Bindings map occurrence IDs to source text and its hash, obtained from the identity ledger."""
    if any(isinstance(r, dict) and r.get('reviewState') != 'PENDING' for r in results):
        raise ValueError('imported results must await independent human review')
    model.validate_library(library)
    digest = model.library_digest(library)
    occurrences = primary(scope)
    checked = model.check_results(scope['coverageScopeId'], occurrences, library, results,
                                  {k: v['hash'] for k, v in bindings.items()},
                                  {k: v['text'] for k, v in bindings.items()},
                                  source_images={k: v['image'] for k, v in bindings.items() if v.get('image')},
                                  include_missing=False)
    if checked['invalid'] or checked['unknown'] or checked['stale'] or checked['duplicates']:
        raise ValueError('invalid, unknown, stale or duplicate result; no changes saved')
    key = (scope['coverageScopeId'], scope['generation'])
    with db:
        save_library(db, key, library)
        carry_forward(db, key, digest, library, bindings)
        for result in results:
            occurrence, perspective, revision = (result['occurrenceId'], result['perspectiveId'],
                                                 result['perspectiveRevision'])
            attempt = result.get('attempt', 1)
            if type(attempt) is not int or attempt < 1:
                raise ValueError('attempt must be a positive integer')
            body = json.dumps(result, sort_keys=True)
            old = db.execute('SELECT body FROM results WHERE scope=? AND generation=? AND library=? '
                             'AND occurrence=? AND perspective=? AND revision=? AND attempt=?',
                             (*key, digest, occurrence, perspective, revision, attempt)).fetchone()
            if old and old[0] != body:
                raise ValueError('attempt already exists with different evidence')
            db.execute('INSERT OR IGNORE INTO results VALUES(?,?,?,?,?,?,?,?)',
                       (*key, digest, occurrence, perspective, revision, attempt, body))
        db.execute('INSERT OR REPLACE INTO selections VALUES(?,?,?)', (*key, digest))
        summary = summarize(db, key, digest, occurrences, library)
        db.execute('INSERT OR REPLACE INTO summaries VALUES(?,?,?,?)', (*key, digest, json.dumps(summary)))
    return len(checked['accepted'])


def summarize(db, key, digest, occurrences, library):
    ids = {e['occurrenceId'] for e in occurrences}
    active = {p['perspectiveId']: p['revision'] for p in model.active_perspectives(library)}
    counts = {pid: dict(processed=0, unprocessed=len(ids), conflict=0, noRequirementUnapproved=0)
              for pid in active}
    approved, requirements = 0, set()
    query = """SELECT r.occurrence,r.perspective,r.revision,r.body FROM results r
      JOIN (SELECT occurrence,perspective,revision,MAX(attempt) AS attempt FROM results
        WHERE scope=? AND generation=? AND library=? GROUP BY occurrence,perspective,revision) latest
      USING(occurrence,perspective,revision,attempt)
      WHERE r.scope=? AND r.generation=? AND r.library=?"""
    for occurrence, pid, revision, body in db.execute(query, (*key, digest, *key, digest)):
        if occurrence not in ids or active.get(pid) != revision:
            continue
        result = json.loads(body)
        counts[pid]['processed'] += 1
        counts[pid]['unprocessed'] -= 1
        counts[pid]['conflict'] += result['disposition'] == 'CONFLICT'
        counts[pid]['noRequirementUnapproved'] += (result['disposition'] == 'NO_REQUIREMENT'
                                                  and result['reviewState'] != 'APPROVED')
        approved += result['reviewState'] == 'APPROVED'
        requirements.update(result.get('requirementRefs', []))
    return dict(processed=sum(v['processed'] for v in counts.values()), approved=approved,
                requirementCount=len(requirements), perPerspective=counts)


def page(db, scope, offset=0, limit=50, perspective=None, chapter=None, ip=None, state=None):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('invalid page')
    key = (scope['coverageScopeId'], scope['generation'])
    library = model.common_library()
    summary = None
    if db is not None:
        row = db.execute('SELECT body FROM selections JOIN libraries USING(scope,generation,digest) '
                         'WHERE scope=? AND generation=?', key).fetchone()
        if row:
            library = json.loads(row[0])
    perspectives = model.active_perspectives(library)
    if perspective:
        perspectives = [p for p in perspectives if p['perspectiveId'] == perspective]
        if not perspectives:
            raise ValueError('unknown perspective')
    digest = model.library_digest(library)
    if db is not None:
        row = db.execute('SELECT body FROM summaries WHERE scope=? AND generation=? AND library=?',
                         (*key, digest)).fetchone()
        if row:
            summary = json.loads(row[0])
    all_occurrences = primary(scope)
    occurrences = [e for e in all_occurrences if (not chapter or e.get('chapter') == chapter)
                   and (not ip or e.get('ip') == ip)]
    facets = dict(chapters=sorted({e['chapter'] for e in all_occurrences if e.get('chapter')}),
                  ips=sorted({e['ip'] for e in all_occurrences if e.get('ip')}))
    review_states = {'REVIEW_' + s for s in model.REVIEW_STATES}
    if state and state not in set(model.STATES) | review_states:
        raise ValueError('unknown state')
    width = len(perspectives)
    filtered_expected = len(occurrences) * width
    indices = None
    if state:
        # Missing obligations are implicit. Read only the latest recorded attempts.
        positions = {e['occurrenceId']: i for i, e in enumerate(occurrences)}
        columns = {p['perspectiveId']: (i, p['revision']) for i, p in enumerate(perspectives)}
        recorded = {}
        if db is not None:
            query = '''SELECT r.occurrence,r.perspective,r.revision,r.body FROM results r JOIN
                (SELECT occurrence,perspective,revision,MAX(attempt) AS attempt FROM results
                 WHERE scope=? AND generation=? AND library=? GROUP BY occurrence,perspective,revision) latest
                USING(occurrence,perspective,revision,attempt)
                WHERE r.scope=? AND r.generation=? AND r.library=?'''
            for oid, pid, revision, body in db.execute(query, (*key, digest, *key, digest)):
                if oid in positions and pid in columns and columns[pid][1] == revision:
                    result = json.loads(body)
                    recorded[positions[oid] * width + columns[pid][0]] = (
                        'REVIEW_' + result['reviewState'] if state in review_states else result['disposition'])
        indices = [i for i in range(filtered_expected) if recorded.get(i, 'UNPROCESSED') == state]
    total = len(indices) if indices is not None else filtered_expected
    visible = (indices[offset:offset+limit] if indices is not None else
               range(offset, min(offset+limit, total)))
    rows = []
    latest = {}
    if db is not None and visible:
        ids = sorted({occurrences[i // width]['occurrenceId'] for i in visible})
        marks = ','.join('?' for _ in ids)
        query = ('''SELECT r.occurrence,r.perspective,r.revision,r.body FROM results r JOIN
            (SELECT occurrence,perspective,revision,MAX(attempt) AS attempt FROM results
             WHERE scope=? AND generation=? AND library=? AND occurrence IN (''' + marks +
            ''') GROUP BY occurrence,perspective,revision) latest
            USING(occurrence,perspective,revision,attempt)
            WHERE r.scope=? AND r.generation=? AND r.library=?''')
        for occ, pid, revision, body in db.execute(query, (*key, digest, *ids, *key, digest)):
            latest[(occ, pid, revision)] = body
    for i in visible:
        e = occurrences[i // len(perspectives)]
        p = perspectives[i % len(perspectives)]
        result = None
        body = latest.get((e['occurrenceId'], p['perspectiveId'], p['revision']))
        if body:
            result = json.loads(body)
        rows.append(dict(occurrenceId=e['occurrenceId'], sourceId=e['sourceId'], locator=e.get('locator'),
                         perspectiveId=p['perspectiveId'], question=p['question'], result=result))
    queued = pending_requeues(db, scope, digest) if db is not None else set()
    for item in rows:
        p = next(p for p in perspectives if p['perspectiveId'] == item['perspectiveId'])
        item['queued'] = (item['occurrenceId'], p['perspectiveId'], p['revision']) in queued
    return dict(items=rows, generation=scope['generation'], total=total, nextOffset=offset + limit if offset + limit < total else None,
                overallExpected=model.expected_count(len(all_occurrences), library), filteredExpected=filtered_expected,
                facets=facets,
                expected=model.expected_count(len(occurrences), library), libraryDigest=digest, summary=summary,
                perspectives=[dict(id=p['perspectiveId'], name=p['name']) for p in model.active_perspectives(library)],
                provisional=scope.get('denominatorState') != 'FIXED' or bool(scope.get('denominatorIssues')))


def workbench_page(root, snapshot, profile, scope_id=None, offset=0, limit=50, perspective=None,
                   chapter=None, ip=None, state=None):
    import security_confidentiality
    paths = []
    for name in ('.sael/coverage/source.sqlite3', '.sael/coverage/perspectives.sqlite3'):
        path = security_confidentiality.check_relative_path(root, name)
        for suffix in ('-wal', '-shm'):
            security_confidentiality.check_relative_path(root, name + suffix)
        paths.append(path)
    if not paths[0].exists():
        return dict(available=False, scopes=[])
    import readonly_scope_cache
    scopes, scope = readonly_scope_cache.current_scope(root, snapshot, profile, scope_id)
    db = None
    try:
        if scope_id is None:
            return dict(available=True, scopes=scopes)
        if paths[1].exists():
            db = sqlite3.connect(paths[1].resolve().as_uri() + '?mode=ro', uri=True)
        return dict(available=True, scopes=scopes, **page(db, scope, offset, limit, perspective, chapter, ip, state))
    finally:
        if db:
            db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('scope-db', 'identity-db', 'results-db', 'results'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--scope', required=True)
    parser.add_argument('--library', type=Path)
    args = parser.parse_args()
    store = SourceCoverageStore(args.scope_db, readonly=True)
    identity = sqlite3.connect(args.identity_db.resolve().as_uri() + '?mode=ro', uri=True)
    db = sqlite3.connect(args.results_db)
    try:
        scope = store.load_scope(args.scope)
        bindings = {}
        has_media = bool(identity.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='occurrence_media'").fetchone())
        for e in primary(scope):
            query = ('SELECT o.content_hash,o.text,o.locator,m.image_hash FROM occurrences o '
                     'LEFT JOIN occurrence_media m ON m.occurrence_id=o.occurrence_id '
                     'WHERE o.occurrence_id=?' if has_media else
                     'SELECT content_hash,text,locator,NULL FROM occurrences WHERE occurrence_id=?')
            row = identity.execute(query, (e['occurrenceId'],)).fetchone()
            if row and (row[1] is not None or row[3]):
                binding = dict(hash=row[0], text=row[1] or '')
                if row[3]:
                    binding['image'] = dict(hash=row[3], locator=json.loads(row[2]), occurrenceId=e['occurrenceId'])
                bindings[e['occurrenceId']] = binding
        db.executescript(SCHEMA)
        library = json.loads(args.library.read_text(encoding='utf8')) if args.library else model.common_library()
        results = json.loads(args.results.read_text(encoding='utf8'))
        print(json.dumps(dict(imported=import_results(db, scope, library, results, bindings))))
    finally:
        db.close()
        identity.close()
        store.close()


if __name__ == '__main__':
    main()
