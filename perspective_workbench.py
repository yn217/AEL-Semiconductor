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
CREATE TABLE IF NOT EXISTS results (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, library TEXT NOT NULL,
 occurrence TEXT NOT NULL, perspective TEXT NOT NULL, revision INTEGER NOT NULL,
 attempt INTEGER NOT NULL, body TEXT NOT NULL,
 PRIMARY KEY(scope,generation,library,occurrence,perspective,revision,attempt));
CREATE TABLE IF NOT EXISTS summaries (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, library TEXT NOT NULL, body TEXT NOT NULL,
 PRIMARY KEY(scope,generation,library));
"""


def primary(scope):
    return [e for e in scope['entries'] if e['processingRole'] == 'PRIMARY' and e.get('occurrenceId')]


def import_results(db, scope, library, results, bindings):
    """Bindings map occurrence IDs to source text and its hash, obtained from the identity ledger."""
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
        db.execute('INSERT OR IGNORE INTO libraries VALUES(?,?,?,?)', (*key, digest, json.dumps(library)))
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


def page(db, scope, offset=0, limit=50, perspective=None):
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
    occurrences = primary(scope)
    total = len(occurrences) * len(perspectives)
    rows = []
    latest = {}
    if db is not None and offset < total:
        width = len(perspectives)
        selected = occurrences[offset // width:min(len(occurrences), (offset + limit - 1) // width + 1)]
        ids = [e['occurrenceId'] for e in selected]
        marks = ','.join('?' for _ in ids)
        query = ('''SELECT r.occurrence,r.perspective,r.revision,r.body FROM results r JOIN
            (SELECT occurrence,perspective,revision,MAX(attempt) AS attempt FROM results
             WHERE scope=? AND generation=? AND library=? AND occurrence IN (''' + marks +
            ''') GROUP BY occurrence,perspective,revision) latest
            USING(occurrence,perspective,revision,attempt)
            WHERE r.scope=? AND r.generation=? AND r.library=?''')
        for occ, pid, revision, body in db.execute(query, (*key, digest, *ids, *key, digest)):
            latest[(occ, pid, revision)] = body
    for i in range(offset, min(offset + limit, total)):
        e = occurrences[i // len(perspectives)]
        p = perspectives[i % len(perspectives)]
        result = None
        body = latest.get((e['occurrenceId'], p['perspectiveId'], p['revision']))
        if body:
            result = json.loads(body)
        rows.append(dict(occurrenceId=e['occurrenceId'], sourceId=e['sourceId'], locator=e.get('locator'),
                         perspectiveId=p['perspectiveId'], question=p['question'], result=result))
    return dict(items=rows, total=total, nextOffset=offset + limit if offset + limit < total else None,
                expected=model.expected_count(len(occurrences), library), libraryDigest=digest, summary=summary,
                perspectives=[dict(id=p['perspectiveId'], name=p['name']) for p in model.active_perspectives(library)],
                provisional=scope.get('denominatorState') != 'FIXED' or bool(scope.get('denominatorIssues')))


def workbench_page(root, snapshot, profile, scope_id=None, offset=0, limit=50, perspective=None):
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
        return dict(available=True, scopes=scopes, **page(db, scope, offset, limit, perspective))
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
