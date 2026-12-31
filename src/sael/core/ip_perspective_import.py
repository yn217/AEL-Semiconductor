"""Import source-bound SEC-006 IP perspective results without overwriting attempts."""
import argparse
import json
from pathlib import Path
import sqlite3

import extraction_perspectives as common
import ip_perspective_packs as packs_model
from ip_perspective_view import binding, build_page
from source_coverage_store import SourceCoverageStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS results (
 coverage TEXT, generation INTEGER, manifest TEXT, packs TEXT, ip_scope TEXT, occurrence TEXT,
 pack TEXT, revision INTEGER, perspective TEXT, attempt INTEGER, body TEXT NOT NULL,
 PRIMARY KEY(coverage,generation,manifest,packs,ip_scope,occurrence,pack,revision,perspective,attempt));
CREATE TABLE IF NOT EXISTS summaries (
 coverage TEXT, generation INTEGER, manifest TEXT, packs TEXT, body TEXT NOT NULL,
 PRIMARY KEY(coverage,generation,manifest,packs));
"""


def import_results(db, scope, manifest, packs, results, bindings):
    if any(not isinstance(r, dict) or r.get('reviewState') != 'PENDING' for r in results):
        raise ValueError('imported IP results must await independent human review')
    build_page(scope, manifest, packs, limit=1)
    common_ids = list(common.common_library()['perspectives'])
    plans = {s['scopeId']: (s, {(r['packId'], r['revision'], r['perspectiveId']): r
                               for r in packs_model.scope_plan(s, packs, common_ids)[0]})
             for s in manifest['scopes']}
    members = {sid: set(s['occurrences']) for sid, (s, _) in plans.items()}
    key = binding(scope, manifest, packs)
    with db:
        for result in results:
            sid, occ = result.get('scopeId'), result.get('occurrenceId')
            pk = (result.get('packId'), result.get('packRevision'), result.get('perspectiveId'))
            plan = plans.get(sid)
            source = bindings.get(occ)
            if not plan or plan[0]['status'] != 'confirmed' or occ not in members[sid] or not source:
                raise ValueError('unconfirmed scope, unknown occurrence or missing source binding')
            row = plan[1].get(pk)
            if not row or pk[0] == 'COMMON' or result.get('inputDigest') != source['hash']:
                raise ValueError('unknown or stale IP obligation')
            errors = common._result_errors(result, source['text'])
            if row['state'] == 'undetermined' and result.get('disposition') != 'UNCERTAIN':
                errors.append('applicability_undetermined')
            attempt = result.get('attempt', 1)
            if type(attempt) is not int or attempt < 1 or errors:
                raise ValueError('invalid result: ' + ', '.join(errors))
            identity = (*key, sid, occ, *pk, attempt)
            body = json.dumps(result, sort_keys=True)
            previous = db.execute('SELECT body FROM results WHERE coverage=? AND generation=? AND manifest=? '
                'AND packs=? AND ip_scope=? AND occurrence=? AND pack=? AND revision=? AND perspective=? AND attempt=?',
                identity).fetchone()
            if previous and previous[0] != body:
                raise ValueError('attempt already exists with different evidence')
            db.execute('INSERT OR IGNORE INTO results VALUES(?,?,?,?,?,?,?,?,?,?,?)', (*identity, body))
        counts = dict(processed=0, approved=0, uncertain=0, conflict=0, unapproved=0)
        query = """SELECT r.body FROM results r JOIN (
          SELECT ip_scope,occurrence,pack,revision,perspective,MAX(attempt) AS attempt FROM results
          WHERE coverage=? AND generation=? AND manifest=? AND packs=?
          GROUP BY ip_scope,occurrence,pack,revision,perspective) latest
          USING(ip_scope,occurrence,pack,revision,perspective,attempt)
          WHERE r.coverage=? AND r.generation=? AND r.manifest=? AND r.packs=?"""
        for (body,) in db.execute(query, (*key, *key)):
            r = json.loads(body)
            counts['processed'] += 1
            counts['approved'] += r['reviewState'] == 'APPROVED'
            counts['unapproved'] += r['reviewState'] != 'APPROVED'
            counts['uncertain'] += r['disposition'] == 'UNCERTAIN'
            counts['conflict'] += r['disposition'] == 'CONFLICT'
        db.execute('INSERT OR REPLACE INTO summaries VALUES(?,?,?,?,?)', (*key, json.dumps(counts)))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('scope-db', 'identity-db', 'manifest', 'results-db', 'results'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--scope', required=True)
    args = parser.parse_args()
    store = SourceCoverageStore(args.scope_db, readonly=True)
    identity = sqlite3.connect(args.identity_db.resolve().as_uri() + '?mode=ro', uri=True)
    args.results_db.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(args.results_db)
    try:
        scope = store.load_scope(args.scope)
        manifest = json.loads(args.manifest.read_text(encoding='utf8'))
        results = json.loads(args.results.read_text(encoding='utf8'))
        bindings = {}
        for occ in {r['occurrenceId'] for r in results}:
            row = identity.execute('SELECT content_hash,text FROM occurrences WHERE occurrence_id=?', (occ,)).fetchone()
            if row and row[1] is not None:
                bindings[occ] = dict(hash=row[0], text=row[1])
        db.executescript(SCHEMA)
        print(json.dumps(import_results(db, scope, manifest, packs_model.load_packs(), results, bindings)))
    finally:
        db.close()
        identity.close()
        store.close()


if __name__ == '__main__':
    main()
