"""Source-bound SEC-007 intake and read-only Workbench projection."""
import argparse
import json
from pathlib import Path
import sqlite3

from requirement_atom_store import Store, intake_human_decomposition
from source_coverage_ledger import _digest
from source_coverage_store import SourceCoverageStore


def prepare(spec, scope, identity):
    members = {e.get('occurrenceId') for e in scope['entries']}
    sources = spec.get('sources')
    if not isinstance(sources, list) or not sources:
        raise ValueError('sources with occurrenceId, locatorRef, text and start are required')
    by_id, hashes = {}, {}
    for source in sources:
        occ, locator, text, start = (source.get(k) for k in ('occurrenceId', 'locatorRef', 'text', 'start'))
        if occ not in members or occ in by_id or not locator or not isinstance(text, str) or type(start) is not int or start < 0:
            raise ValueError('invalid source binding')
        row = identity.execute('SELECT content_hash,text,locator FROM occurrences WHERE occurrence_id=?', (occ,)).fetchone()
        if not row or row[1] is None or row[1][start:start + len(text)] != text:
            raise ValueError('source text differs from identity ledger: ' + occ)
        by_id[occ] = dict(source, sourceLocator=json.loads(row[2]))
        hashes[occ] = row[0]
    for child in spec.get('children', []):
        evidence = child.get('sourceEvidence') or [child]
        for ev in evidence:
            src = by_id.get(ev.get('occurrenceId'))
            if not src or ev.get('locatorRef') != src['locatorRef']:
                raise ValueError('evidence locator does not match source binding')
    normalized = dict(spec, sources=list(by_id.values()))
    result = intake_human_decomposition(normalized)
    result['group'].update(coverageScopeId=scope['coverageScopeId'], snapshotId=scope['snapshotId'],
                           profileId=scope['profileId'], decompositionDigest=scope['decompositionDigest'])
    return result, _digest([normalized, hashes, scope['decompositionDigest']])


def list_runs(store, snapshot, profile, scope_id=None):
    rows = store.db.execute('SELECT r.runId,r.groupId,r.sourceVersion,r.stale,g.body FROM run r '
        'JOIN group_snapshot g USING(runId) WHERE r.sourceVersion=? ORDER BY r.runId DESC', (snapshot,))
    out = []
    for rid, gid, version, stale, body in rows:
        group = json.loads(body)
        if group.get('profileId') != profile or (scope_id and group.get('coverageScopeId') != scope_id):
            continue
        out.append(dict(runId=rid, groupId=gid, scopeId=group.get('coverageScopeId'), stale=bool(stale)))
        if len(out) == 100:
            break
    return out


def workbench_page(root, snapshot, profile, run_id=None, scope_id=None):
    import security_confidentiality
    path = security_confidentiality.check_relative_path(root, '.sael/coverage/atoms.sqlite3')
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, '.sael/coverage/atoms.sqlite3' + suffix)
    if not path.exists():
        return dict(available=False, runs=[])
    store = Store(path, readonly=True)
    try:
        runs = list_runs(store, snapshot, profile, scope_id)
        if run_id is None:
            return dict(available=True, runs=runs)
        if not any(r['runId'] == run_id for r in runs):
            raise KeyError('run unavailable for this snapshot')
        review = store.review_run(run_id)
        review['current'] = current_binding(root, snapshot, profile, review)
        return dict(available=True, runs=runs, review=review)
    finally:
        store.db.close()


def current_binding(root, snapshot, profile, review):
    import security_confidentiality
    group = review.get('group') or {}
    if group.get('snapshotId') != snapshot or group.get('profileId') != profile or review['stale']:
        return False
    path = security_confidentiality.check_relative_path(root, '.sael/coverage/source.sqlite3')
    if not path.exists():
        return False
    store = SourceCoverageStore(path, readonly=True)
    try:
        scope = store.load_scope(group['coverageScopeId'])
        members = {e.get('occurrenceId') for e in scope['entries']}
        return (scope['snapshotId'] == snapshot and scope['profileId'] == profile and
                scope['decompositionDigest'] == group.get('decompositionDigest') and
                all(s['occurrenceId'] in members for s in group.get('sources', [])))
    except KeyError:
        return False
    finally:
        store.close()


def decide_bound(root, snapshot, profile, run_id, draft, decision, actor, note):
    import security_confidentiality
    name = '.sael/coverage/atoms.sqlite3'
    path = security_confidentiality.check_relative_path(root, name)
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, name + suffix)
    if not path.exists():
        raise KeyError(run_id)
    store = Store(path)
    try:
        review = store.review_run(run_id)
        if not current_binding(root, snapshot, profile, review):
            raise ValueError('source changed; reload and review a current decomposition')
        store.decide(run_id, draft, decision, actor, note)
    finally:
        store.db.close()


def revise_bound(root, snapshot, profile, run_id, changes, actor, preview_digest=None):
    import security_confidentiality
    path = security_confidentiality.check_relative_path(root, '.sael/coverage/atoms.sqlite3')
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, '.sael/coverage/atoms.sqlite3' + suffix)
    if not path.exists():
        raise KeyError(run_id)
    store = Store(path)
    try:
        old = store.review_run(run_id)
        if not current_binding(root, snapshot, profile, old):
            raise ValueError('source changed; reload a current decomposition')
        if not isinstance(changes, dict) or set(changes) - {
                'children', 'scope', 'relations', 'edges', 'transactions', 'requiredRelations',
                'originalObligations', 'decomposedObligations', 'assumptions'}:
            raise ValueError('invalid revision fields')
        if not isinstance(changes.get('children'), list) or not actor.strip():
            raise ValueError('children and reviewer are required')
        group = old['group']
        spec = {k: group[k] for k in ('groupId', 'sources', 'relations', 'edges', 'transactions',
                'requiredRelations', 'originalObligations', 'decomposedObligations', 'assumptions') if k in group}
        spec['scope'] = old['drafts'][0]['scope'] if old['drafts'] else {}
        spec.update(changes)
        sources = {s['occurrenceId']: s for s in group['sources']}
        for child in spec['children']:
            for ev in child.get('sourceEvidence') or [child]:
                source = sources.get(ev.get('occurrenceId'))
                if not source or ev.get('locatorRef') != source['locatorRef']:
                    raise ValueError('evidence does not match the bound source')
        result = intake_human_decomposition(spec)
        result['group'].update({k: group[k] for k in ('coverageScopeId', 'snapshotId', 'profileId', 'decompositionDigest')})
        digest = _digest([old['inputDigest'], spec])
        before = {d['draftId']: d for d in old['drafts']}
        after = {d['draftId']: d for d in result['drafts']}
        diff = dict(added=sorted(after.keys() - before.keys()), removed=sorted(before.keys() - after.keys()),
                    changed=sorted(k for k in before.keys() & after.keys()
                                   if any(before[k].get(f) != after[k].get(f) for f in after[k])),
                    verificationLinks=sorted({str(v) for d in old['drafts'] for v in d.get('verificationLinks', [])}))
        if preview_digest is None:
            return dict(previewDigest=digest, findings=result['findings'], diff=diff)
        if preview_digest != digest:
            raise ValueError('revision changed since preview')
        new_id = store.record_run(result, snapshot, old['perspectiveVersion'], old['contractVersion'], digest, actor)
        return dict(runId=new_id, diff=diff)
    finally:
        store.db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    imp = sub.add_parser('import')
    for name in ('scope-db', 'identity-db', 'spec', 'db'):
        imp.add_argument('--' + name, type=Path, required=True)
    imp.add_argument('--scope', required=True)
    imp.add_argument('--actor', required=True)
    imp.add_argument('--perspective-version', required=True)
    dec = sub.add_parser('decide')
    dec.add_argument('--db', type=Path, required=True)
    dec.add_argument('--scope-db', type=Path, required=True)
    dec.add_argument('--run', type=int, required=True)
    dec.add_argument('--draft', required=True)
    dec.add_argument('--decision', choices=['APPROVED', 'REJECTED', 'HELD'], required=True)
    dec.add_argument('--actor', required=True)
    dec.add_argument('--note')
    args = parser.parse_args()
    if args.command == 'decide':
        if not args.db.exists():
            parser.error('database does not exist')
        store = Store(args.db)
        scopes = SourceCoverageStore(args.scope_db, readonly=True)
        try:
            review = store.review_run(args.run)
            group = review.get('group') or {}
            scope = scopes.load_scope(group['coverageScopeId'])
            if (review['stale'] or scope['snapshotId'] != group.get('snapshotId') or
                scope['profileId'] != group.get('profileId') or scope['decompositionDigest'] != group.get('decompositionDigest')):
                parser.error('source changed; review a current decomposition')
            store.decide(args.run, args.draft, args.decision, args.actor, args.note)
        finally:
            scopes.close()
            store.db.close()
        return
    scopes = SourceCoverageStore(args.scope_db, readonly=True)
    identity = sqlite3.connect(args.identity_db.resolve().as_uri() + '?mode=ro', uri=True)
    args.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(args.db)
    try:
        scope = scopes.load_scope(args.scope)
        result, digest = prepare(json.loads(args.spec.read_text(encoding='utf8')), scope, identity)
        rid = store.record_run(result, scope['snapshotId'], args.perspective_version, 'SEC-007-candidate-1', digest, args.actor)
        print(json.dumps(dict(runId=rid, findings=result['findings'], handoff=result['handoff']), ensure_ascii=False))
    finally:
        store.db.close()
        identity.close()
        scopes.close()


if __name__ == '__main__':
    main()
