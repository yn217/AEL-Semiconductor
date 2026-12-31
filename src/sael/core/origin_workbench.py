"""SEC-008 source-bound origin review and bounded propositional derivation checks."""
import itertools
import json
import argparse
from pathlib import Path
import sqlite3
import time

import requirement_origin as model
import requirement_atoms as logic
from atomic_workbench import current_binding
from requirement_atom_store import Store as AtomStore
from source_coverage_store import SourceCoverageStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
 scope TEXT NOT NULL, generation INTEGER NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL,
 kind TEXT NOT NULL, body TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL, at REAL NOT NULL,
 PRIMARY KEY(scope,id,version));
"""


def _validate_formula(node, depth=0, budget=None):
    budget = [0] if budget is None else budget
    budget[0] += 1
    if depth > 32 or budget[0] > 512 or not isinstance(node, dict):
        raise ValueError('invalid formula')
    if set(node) == {'symbol'} and isinstance(node['symbol'], str) and node['symbol']:
        return
    if node.get('op') == 'not' and set(node) == {'op', 'arg'}:
        _validate_formula(node['arg'], depth + 1, budget)
    elif node.get('op') in ('and', 'or') and set(node) == {'op', 'args'} and isinstance(node['args'], list) and node['args']:
        for arg in node['args']:
            _validate_formula(arg, depth + 1, budget)
    else:
        raise ValueError('invalid formula')


def prove(premises, conclusion, assumptions=None):
    """Check P => Q; preserve the counterexample and reject vacuous premises."""
    formulas = list(premises) + [conclusion] + ([assumptions] if assumptions else [])
    if not premises:
        return dict(status='UNKNOWN', premiseStatus='UNKNOWN', reason='no premises')
    for formula in formulas:
        _validate_formula(formula)
    symbols = set()
    for formula in formulas:
        logic._symbols(formula, symbols)
    if len(symbols) > logic.MAX_SYMBOLS:
        return dict(status='UNKNOWN', premiseStatus='UNKNOWN', reason='symbol budget exceeded')
    names, satisfiable = sorted(symbols), False
    for values in itertools.product((False, True), repeat=len(names)):
        env = dict(zip(names, values))
        if assumptions and not logic._eval(assumptions, env):
            continue
        if all(logic._eval(p, env) for p in premises):
            satisfiable = True
            if not logic._eval(conclusion, env):
                return dict(status='SAT', premiseStatus='SAT', counterexample=env)
    return dict(status='UNSAT', premiseStatus='SAT' if satisfiable else 'UNSAT',
                scope='bounded propositional model')


class OriginStore:
    def __init__(self, path=':memory:'):
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def latest(self, scope, generation):
        rows = self.db.execute("""SELECT r.id,r.body FROM records r JOIN (
          SELECT id,MAX(version) AS version FROM records WHERE scope=? AND generation=? GROUP BY id
          ) x USING(id,version) WHERE r.scope=? AND r.generation=?""", (scope, generation, scope, generation))
        return {rid: json.loads(body) for rid, body in rows}

    def dependencies(self, scope, generation, rid):
        found, pending = {}, [rid]
        while pending:
            key = pending.pop()
            if key in found:
                continue
            row = self.db.execute('SELECT body FROM records WHERE scope=? AND generation=? AND id=? '
                                  'ORDER BY version DESC LIMIT 1', (scope, generation, key)).fetchone()
            if not row:
                continue
            item = found[key] = json.loads(row[0])
            pending.extend(item.get('premises') or [])
        return found

    def save(self, scope, generation, item, kind, actor, reason, source_bindings):
        if not actor or not reason or kind not in ('candidate', 'finding'):
            raise ValueError('actor, reason and record kind required')
        item = dict(item)
        item.pop('history', None)
        item.pop('reviewAttestation', None)
        rid = item.get('candidateId') if kind == 'candidate' else item.get('findingId')
        if not isinstance(rid, str) or not rid:
            raise ValueError('record id required')
        current = self.latest(scope, generation)
        old = current.get(rid)
        if old and ((kind == 'candidate' and old.get('origin') != item.get('origin')) or
                    (kind == 'finding' and old.get('kind') != item.get('kind'))):
            raise ValueError('origin or finding kind is immutable')
        if old:
            raise ValueError('existing record requires a review transition')
        previous = self.db.execute('SELECT body FROM records WHERE scope=? AND id=? ORDER BY version DESC LIMIT 1',
                                   (scope, rid)).fetchone()
        if previous:
            previous = json.loads(previous[0])
            if previous.get('origin') != item.get('origin') or previous.get('kind') != item.get('kind'):
                raise ValueError('origin or finding kind is immutable across revisions')
        for evidence in item.get('sourceEvidence') or []:
            bound = source_bindings.get(evidence.get('occurrenceId'))
            if (not bound or evidence.get('locatorRef') != bound['locatorRef'] or
                evidence.get('revisionId') != bound['revisionId'] or not evidence.get('quote') or
                evidence['quote'] not in bound['text']):
                raise ValueError('source evidence does not match the current bound source')
        if kind == 'candidate':
            if not isinstance(item.get('statement'), str) or not item['statement'].strip():
                raise ValueError('statement required')
            if (item.get('scope') or {}).get('revisionId') is None:
                raise ValueError('scope revision required')
            if item.get('formula') is not None:
                _validate_formula(item['formula'])
            item.update(reviewState='PENDING', publicationState='DRAFT')
            if item.get('origin') == 'DERIVED':
                premises = [current.get(p) for p in item.get('premises', [])]
                derivation = dict(item.get('derivation') or {})
                derivation.setdefault('assumptionRefs', [])
                if premises and item.get('formula') and all(
                        p and p.get('formula') and p.get('reviewState') == 'APPROVED' and
                        not self.use_check(p['candidateId'], current, 'obligation') for p in premises):
                    proof = prove([p['formula'] for p in premises], item.get('formula'), derivation.get('assumptions'))
                else:
                    proof = dict(status='NOT_RUN', premiseStatus='NOT_RUN', reason='unapproved or missing premise')
                item['derivation'] = dict(derivation, **proof, method='bounded-propositional')
            issues = model.candidate_issues(item, current)
        else:
            item['resolutionState'] = 'CANDIDATE'
            issues = model.finding_issues(item)
        if issues:
            raise ValueError(', '.join(issues))
        self._append(scope, generation, rid, kind, item, actor, reason)
        return item

    @staticmethod
    def use_check(rid, current, use, seen=frozenset()):
        if rid in seen:
            return ['premise_cycle']
        item = current.get(rid)
        if not item or 'origin' not in item:
            return ['candidate_missing']
        issues = model.use_issues(item, use, current)
        if item.get('origin') == 'DERIVED':
            for premise in item.get('premises', []):
                issues += OriginStore.use_check(premise, current, 'obligation', seen | {rid})
        return list(dict.fromkeys(issues))

    def _append(self, scope, generation, rid, kind, item, actor, reason):
        with self.db:
            version = self.db.execute('SELECT COALESCE(MAX(version),0)+1 FROM records WHERE scope=? AND id=?',
                                      (scope, rid)).fetchone()[0]
            self.db.execute('INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?)',
                            (scope, generation, rid, version, kind, json.dumps(item, ensure_ascii=False),
                             actor, reason, time.time()))

    def review(self, scope, generation, rid, decision, actor, reason, attestation=None):
        if decision not in model.REVIEW_STATES - {'PENDING'} or not actor or not reason:
            raise ValueError('review decision, actor and reason required')
        current = self.latest(scope, generation)
        item = current[rid]
        if 'origin' not in item:
            raise ValueError('not a requirement candidate')
        updated = dict(item, reviewState=decision)
        if decision == 'APPROVED':
            issues = model.candidate_issues(updated, current)
            attestation = attestation or {}
            if item['origin'] == 'EXPLICIT' and not (attestation.get('sourceEntails') is True and
                                                       attestation.get('scopeConfirmed') is True):
                issues.append('source_entailment_review_required')
            if item['origin'] == 'EXTERNAL' and attestation.get('adoptionConfirmed') is not True:
                issues.append('external_adoption_review_required')
            if item['origin'] == 'DERIVED':
                if attestation.get('formulaReviewed') is not True:
                    issues.append('formula_review_required')
                if model.derivation_state(item) != 'proven':
                    issues.append('derivation_not_proven')
                for premise in item.get('premises', []):
                    issues += self.use_check(premise, current, 'obligation')
            if issues:
                raise ValueError(', '.join(issues))
            updated['reviewAttestation'] = attestation
        self._append(scope, generation, rid, 'candidate', updated, actor, reason)
        return updated

    def transition(self, scope, generation, rid, state, actor, reason, human_review=None, found_in=None):
        if not actor or not reason:
            raise ValueError('actor and reason required')
        item = self.latest(scope, generation)[rid]
        updated = model.advance(item, state, human_review, found_in)
        self._append(scope, generation, rid, 'finding', updated, actor, reason)
        return updated


def context(root, snapshot, profile, scope_id, run_id):
    import security_confidentiality
    def path(name):
        relative = '.sael/coverage/' + name
        for suffix in ('', '-wal', '-shm'):
            security_confidentiality.check_relative_path(root, relative + suffix)
        return security_confidentiality.check_relative_path(root, relative)
    coverage_path, atom_path = path('source.sqlite3'), path('atoms.sqlite3')
    if not coverage_path.exists() or not atom_path.exists():
        raise KeyError('source or atomic ledger unavailable')
    coverage, atoms = SourceCoverageStore(coverage_path, readonly=True), AtomStore(atom_path, readonly=True)
    try:
        scope = coverage.load_scope(scope_id)
        review = atoms.review_run(run_id)
        group = review.get('group') or {}
        if (scope['snapshotId'] != snapshot or scope['profileId'] != profile or
            group.get('coverageScopeId') != scope_id or not current_binding(root, snapshot, profile, review)):
            raise ValueError('atomic run is not current for this scope')
        documents = {d['sourceId']: d for d in scope['documents']}
        entries = {e.get('occurrenceId'): e for e in scope['entries']}
        bindings = {}
        for s in group['sources']:
            entry = entries[s['occurrenceId']]
            revision = documents[entry['sourceId']].get('revisionId')
            if not revision:
                raise ValueError('source revision missing')
            bindings[s['occurrenceId']] = dict(locatorRef=s['locatorRef'], text=s['text'], revisionId=revision)
        return scope, bindings, review
    finally:
        atoms.db.close()
        coverage.close()


def submit(root, snapshot, profile, scope_id, run_id, item, kind, actor, reason):
    import security_confidentiality
    scope, bindings, review = context(root, snapshot, profile, scope_id, run_id)
    if kind == 'candidate' and (item.get('scope') or {}).get('revisionId') != snapshot:
        raise ValueError('candidate scope revision must match the current snapshot')
    path = security_confidentiality.check_relative_path(root, '.sael/coverage/origins.sqlite3')
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, '.sael/coverage/origins.sqlite3' + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    store = OriginStore(path)
    try:
        item = dict(item, atomicBinding=dict(runId=run_id, inputDigest=review['inputDigest']))
        if kind == 'candidate' and item.get('origin') == 'DERIVED':
            current = store.latest(scope_id, scope['generation'])
            if any(bound_issues(root, snapshot, profile, scope_id, p, current) for p in item.get('premises', [])):
                raise ValueError('premise is stale or unavailable')
        return store.save(scope_id, scope['generation'], item, kind, actor, reason, bindings)
    finally:
        store.db.close()


def location(root, name):
    import security_confidentiality
    relative = '.sael/coverage/' + name
    for suffix in ('', '-wal', '-shm'):
        security_confidentiality.check_relative_path(root, relative + suffix)
    return security_confidentiality.check_relative_path(root, relative)


def current_scope(root, snapshot, profile, scope_id):
    path = location(root, 'source.sqlite3')
    if not path.exists():
        raise KeyError('source coverage unavailable')
    store = SourceCoverageStore(path, readonly=True)
    try:
        scopes = store.list_scopes(snapshot, profile)
        if scope_id is None:
            return scopes, None
        if not any(s['scopeId'] == scope_id for s in scopes):
            raise KeyError('scope unavailable')
        scope = store.load_scope(scope_id)
        if scope['snapshotId'] != snapshot or scope['profileId'] != profile:
            raise KeyError('scope changed')
        return scopes, scope
    finally:
        store.close()


def binding_current(root, snapshot, profile, scope_id, item):
    binding = item.get('atomicBinding') or {}
    try:
        _, _, review = context(root, snapshot, profile, scope_id, binding['runId'])
        return review['inputDigest'] == binding['inputDigest']
    except (KeyError, ValueError):
        return False


def bound_issues(root, snapshot, profile, scope_id, rid, current, seen=frozenset()):
    if rid in seen or rid not in current:
        return ['missing_or_cyclic_premise']
    item = current[rid]
    if not binding_current(root, snapshot, profile, scope_id, item):
        return ['stale_source']
    issues = []
    for evidence in item.get('sourceEvidence') or []:
        other_run = evidence.get('atomicRunId')
        if other_run is not None:
            try:
                _, sources, _ = context(root, snapshot, profile, scope_id, other_run)
                source = sources.get(evidence.get('occurrenceId'))
                if (not source or source['locatorRef'] != evidence.get('locatorRef') or
                    source['revisionId'] != evidence.get('revisionId') or
                    not evidence.get('quote') or evidence['quote'] not in source['text']):
                    issues.append('stale_supporting_source')
            except (KeyError, ValueError):
                issues.append('stale_supporting_source')
    if item.get('origin') == 'DERIVED':
        for p in item.get('premises', []):
            issues += bound_issues(root, snapshot, profile, scope_id, p, current, seen | {rid})
    return issues


def page(root, snapshot, profile, scope_id=None, record_id=None, offset=0, limit=50, category=None):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('invalid page')
    if category not in (None, 'explicit_only', 'inferred_only', 'evidence_missing', 'unproven', 'stale',
                        'GAP_CANDIDATE', 'AMBIGUOUS', 'CONFLICT'):
        raise ValueError('invalid filter')
    scopes, scope = current_scope(root, snapshot, profile, scope_id)
    if scope is None:
        return dict(scopes=scopes)
    path = location(root, 'origins.sqlite3')
    if not path.exists():
        return dict(scopes=scopes, items=[])
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
    store = OriginStore.__new__(OriginStore)
    store.db = db
    try:
        query = """SELECT r.id,r.body FROM records r JOIN
          (SELECT id,MAX(version) AS version FROM records WHERE scope=? AND generation=? GROUP BY id) x
          USING(id,version) WHERE r.scope=? AND r.generation=?"""
        args = (scope_id, scope['generation'], scope_id, scope['generation'])
        if category in ('explicit_only', 'inferred_only'):
            query += " AND json_extract(r.body,'$.origin')=?"
            args += ('EXPLICIT' if category == 'explicit_only' else 'INFERRED',)
        elif category in ('GAP_CANDIDATE', 'AMBIGUOUS', 'CONFLICT'):
            query += " AND json_extract(r.body,'$.kind')=?"
            args += (category,)
        elif category == 'unproven':
            query += " AND json_extract(r.body,'$.origin')='DERIVED' AND (json_extract(r.body,'$.derivation.status')<>'UNSAT' OR json_extract(r.body,'$.derivation.premiseStatus')<>'SAT')"
        elif category == 'evidence_missing':
            query += " AND COALESCE(json_array_length(r.body,'$.sourceEvidence'),0)=0"
        elif category == 'stale':
            atom_path = location(root, 'atoms.sqlite3')
            stale_runs = []
            if atom_path.exists():
                atoms = AtomStore(atom_path, readonly=True)
                try:
                    stale_runs = [r[0] for r in atoms.db.execute('SELECT runId FROM run WHERE stale=1')]
                finally:
                    atoms.db.close()
            query += """ AND (json_extract(r.body,'$.publicationState')='STALE' OR
              json_extract(r.body,'$.atomicBinding.runId') IN (SELECT value FROM json_each(?)))"""
            args += (json.dumps(stale_runs),)
        total = db.execute('SELECT COUNT(*) FROM (' + query + ')', args).fetchone()[0]
        rows = [(rid, json.loads(body)) for rid, body in db.execute(query + ' ORDER BY r.id LIMIT ? OFFSET ?',
                                                                  (*args, limit, offset))]
        detail = None
        if record_id:
            current = store.dependencies(scope_id, scope['generation'], record_id)
            item = current.get(record_id)
            if not item:
                raise KeyError(record_id)
            binding_issues = bound_issues(root, snapshot, profile, scope_id, record_id, current)
            valid = not binding_issues
            sources = {}
            if valid:
                _, sources, _ = context(root, snapshot, profile, scope_id, item['atomicBinding']['runId'])
            history = [dict(version=v, actor=a, reason=r, at=t) for v, a, r, t in db.execute(
                'SELECT version,actor,reason,at FROM records WHERE scope=? AND id=? ORDER BY version', (scope_id, record_id))]
            gates = {u: binding_issues + store.use_check(record_id, current, u) for u in ('obligation', 'pass_judgement', 'assumption_analysis')} \
                if 'origin' in item else {}
            dependent = [r[0] for r in db.execute("""SELECT DISTINCT r.id FROM records r,
              json_each(r.body,'$.premises') p WHERE r.scope=? AND r.generation=? AND p.value=?
              AND r.version=(SELECT MAX(x.version) FROM records x WHERE x.scope=r.scope AND x.id=r.id)
              ORDER BY r.id LIMIT 101""", (scope_id, scope['generation'], record_id))]
            detail = dict(item=item, current=valid, gates=gates, history=history, sources=sources,
                          eligibleForRegistration=bool('origin' in item and not gates.get('obligation')),
                          dependentPreview=dependent[:100], dependentPreviewTruncated=len(dependent) > 100,
                          transitions=sorted(model.RESOLUTION.get(item.get('resolutionState'), [])))
        return dict(scopes=scopes, items=[dict(id=rid, origin=item.get('origin'),
            kind=item.get('kind'), review=item.get('reviewState'),
            resolution=item.get('resolutionState')) for rid, item in rows], total=total, detail=detail,
            nextOffset=offset + limit if offset + limit < total else None)
    finally:
        db.close()


def review_bound(root, snapshot, profile, scope_id, rid, action, value, actor, reason,
                 human_review=None, found_in=None):
    _, scope = current_scope(root, snapshot, profile, scope_id)
    path = location(root, 'origins.sqlite3')
    if not path.exists():
        raise KeyError(rid)
    store = OriginStore(path)
    try:
        item = store.latest(scope_id, scope['generation'])[rid]
        if bound_issues(root, snapshot, profile, scope_id, rid, store.latest(scope_id, scope['generation'])):
            raise ValueError('source or atomic decomposition changed')
        if action == 'review':
            return store.review(scope_id, scope['generation'], rid, value, actor, reason, human_review)
        if action == 'transition':
            if found_in:
                for ev in found_in:
                    run = ev.get('atomicRunId', item['atomicBinding']['runId'])
                    _, bindings, _ = context(root, snapshot, profile, scope_id, run)
                    b = bindings.get(ev.get('occurrenceId'))
                    if not b or ev.get('locatorRef') != b['locatorRef'] or ev.get('revisionId') != b['revisionId'] \
                            or not ev.get('quote') or ev['quote'] not in b['text']:
                        raise ValueError('found evidence is not bound to the current source')
            return store.transition(scope_id, scope['generation'], rid, value, actor, reason, human_review, found_in)
        raise ValueError('unknown action')
    finally:
        store.db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--profile', required=True)
    parser.add_argument('--scope', required=True)
    parser.add_argument('--run', type=int, required=True)
    parser.add_argument('--kind', choices=['candidate', 'finding'], required=True)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--actor', required=True)
    parser.add_argument('--reason', required=True)
    args = parser.parse_args()
    item = json.loads(args.input.read_text(encoding='utf8'))
    result = submit(args.project, args.snapshot, args.profile, args.scope, args.run, item,
                    args.kind, args.actor, args.reason)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
