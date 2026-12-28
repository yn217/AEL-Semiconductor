"""Build resumable SEC-009 plan shards from the local source and perspective ledgers."""
import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path
import sqlite3

import ai_task_planner as planner
import extraction_perspectives as common
import ip_perspective_packs as ip
import planner_budget
import token_budget
from ip_perspective_view import build_page, binding
from source_identity_import import registered_manifest_digest
from source_coverage_store import SourceCoverageStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS plan_meta(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shards(number INTEGER PRIMARY KEY, digest TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, shard INTEGER NOT NULL, status TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS tasks_status ON tasks(status,shard);
CREATE TABLE IF NOT EXISTS shard_history(number INTEGER, version INTEGER, digest TEXT, body TEXT,
 actor TEXT, reason TEXT, at REAL, PRIMARY KEY(number,version));
CREATE TABLE IF NOT EXISTS shard_stats(number INTEGER PRIMARY KEY, tasks INTEGER, blocked INTEGER,
 primary_tokens INTEGER, supplementary_tokens INTEGER, output_tokens INTEGER);
"""


def readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)


def source_metadata(scope, identity, structures):
    by_occ, diagnostics = {}, []
    for doc in scope['documents']:
        digest = doc.get('sha256')
        from sael.core.document_structure import existing_manifest_path
        path = existing_manifest_path(structures, doc['sourceId'], doc.get('revisionId'), digest) if digest else None
        if not path or not path.is_file():
            diagnostics.append(dict(code='STRUCTURE_UNAVAILABLE', documentId=doc['sourceId']))
            continue
        manifest = json.loads(path.read_text(encoding='utf8'))
        if (manifest['documentId'] != doc['sourceId'] or manifest['revisionId'] != doc.get('revisionId') or
                manifest['source']['hash'] != digest):
            diagnostics.append(dict(code='STRUCTURE_STALE', documentId=doc['sourceId']))
            continue
        md = registered_manifest_digest(identity, manifest)
        rows = identity.execute('SELECT local_id,occurrence_id,content_hash,text FROM occurrences '
            'WHERE document_id=? AND revision_id=? AND manifest_digest=?',
            (doc['sourceId'], doc['revisionId'], md)).fetchall()
        local = {r[0]: r for r in rows}
        elements = {e['localId']: e for e in manifest['elements']}
        for order, e in enumerate(manifest['elements']):
            row = local.get(e['localId'])
            if not row or not row[1]:
                continue
            _, oid, digest, text = row
            kind, parent = e['kind'], e.get('parentLocalId')
            requires = []
            context_refs = list(e.get('contextRefs', []))
            if kind == 'TABLE_CELL' and parent in elements:
                context_refs.extend(elements[parent].get('contextRefs', []))
            for ref in dict.fromkeys(context_refs):
                target = elements.get(ref, {})
                if target.get('kind') == 'TABLE':
                    continue
                target_id = local.get(ref, (None, None))[1] or ('missing:' + doc['sourceId'] + ':' + ref)
                if target_id == oid:
                    continue
                requires.append(dict(occurrenceId=target_id, reason='STRUCTURE_CONTEXT', required=True))
            if kind == 'REFERENCE':
                targets = e.get('targetCandidates') or []
                target = local.get(targets[0], (None, None))[1] if len(targets) == 1 else None
                requires.append(dict(occurrenceId=target or ('missing:' + oid),
                                     reason='REFERENCE_TARGET', required=True))
            if parent in elements and elements[parent]['kind'] == 'SECTION' and parent in local and local[parent][1]:
                requires.append(dict(occurrenceId=local[parent][1], reason='SECTION_CONTEXT', required=False))
            if kind == 'TABLE_ROW':
                group = 'TABLE:' + doc['sourceId'] + ':' + str(parent)
            elif kind == 'TABLE_CELL':
                group = 'ROW:' + doc['sourceId'] + ':' + str(parent)
            else:
                group = 'ELEMENT:' + oid
            available = bool(text) and kind not in ('UNKNOWN_REGION', 'FIGURE') and e.get('quality') != 'UNPARSED'
            fmt = ('TABLE' if kind in ('TABLE_CELL', 'TABLE_ROW') else 'MATH' if kind == 'EQUATION'
                   else 'SYSTEMVERILOG' if kind == 'CODE_BLOCK' else 'ENGLISH')
            estimate = token_budget.estimate_tokens(text or '', fmt)
            by_occ[oid] = dict(occurrenceId=oid, order=order, groupId=group, elementType=kind,
                status='available' if available else 'unavailable', blockedReason='SOURCE_CONTENT_UNAVAILABLE',
                tokens=max(1, estimate['tokens'] + estimate['errorBound']), tokenEstimate=estimate,
                version=doc['revisionId'],
                digest=digest, locator=e['locator'], requires=requires, documentId=doc['sourceId'])
    return by_occ, diagnostics


def obligations(scope, metadata, manifest, common_library, packs):
    common_ps = common.active_perspectives(common_library)
    ip_by_occ = {}
    if manifest:
        build_page(scope, manifest, packs, limit=1)
        for s in manifest['scopes']:
            if s['status'] != 'confirmed':
                continue
            rows, exclusions = ip.scope_plan(s, packs, [p['perspectiveId'] for p in common_ps])
            ip_rows = [r for r in rows if r['packId'] != 'COMMON']
            for exclusion in exclusions:
                pack = packs[exclusion['packId']]
                ip_rows.append(dict(packId=pack['packId'], revision=pack['revision'],
                    perspectiveId=exclusion['perspectiveId'], state='exclusion_pending',
                    exclusionReason=exclusion['reason']))
            for oid in s['occurrences']:
                ip_by_occ.setdefault(oid, []).append((s['scopeId'], ip_rows))
    for e in scope['entries']:
        if e['processingRole'] != 'PRIMARY':
            continue
        oid = e.get('occurrenceId') or ('UNRESOLVED:' + e['entryId'])
        refs = [dict(perspectiveId=p['perspectiveId'], revision=p['revision'],
                     ref=dict(packId='COMMON', perspectiveId=p['perspectiveId'], revision=p['revision']))
                for p in common_ps]
        for sid, rows in ip_by_occ.get(oid, []):
            for r in rows:
                qualified = json.dumps([sid, r['packId'], r['perspectiveId']], separators=(',', ':'))
                refs.append(dict(perspectiveId=qualified, revision=r['revision'], ref=dict(ipScope=sid, **r)))
        yield oid, refs


def make_plan(scope, metadata, manifest, packs, library, *, policy=None, model=None,
              completed=None, shard_size=64, diagnostics=(), passes=None, budget_config=None, requeue_keys=()):
    if type(shard_size) is not int or not 1 <= shard_size <= 500:
        raise ValueError('invalid shard size')
    if passes and (not isinstance(passes, list) or any(not isinstance(p, dict) or
            not p.get('passId') or not p.get('role') for p in passes) or
            len({p['passId'] for p in passes}) != len(passes)):
        raise ValueError('invalid passes')
    if passes:
        import pass_workbench
        pass_workbench.validate_passes(passes, scope)
    completed = completed or set()
    budget_config = budget_config or planner_budget.settings()
    base_options = dict(policy=policy, model=model, passes=passes)
    policy, model = planner_budget.planner_options(policy, model, budget_config)
    # Existing perspective ledgers do not distinguish independent passes.
    if passes and (len(passes) > 1 or any(p.get('mode') for p in passes)):
        completed = set()
        diagnostics = [*diagnostics, dict(code='PASS_RESULTS_REVALIDATION_REQUIRED')]
    stream = lambda: obligations(scope, metadata, manifest, library, packs)
    fingerprint_hash, obligation_hash, seen, count, assignment_count = hashlib.sha256(), hashlib.sha256(), set(), 0, 0
    matchers = [planner.pass_predicate(p) for p in (passes or [planner.DEFAULT_PASS])]
    for oid, refs in stream():
        if oid in seen:
            raise ValueError('duplicate primary occurrence')
        seen.add(oid)
        count += len(refs)
        obligation_hash.update((planner.canonical([oid, sorted((r['perspectiveId'], r['revision']) for r in refs)])
                                + '\n').encode())
        assignment_count += sum(matches(dict(occurrenceId=oid, perspectiveId=r['perspectiveId']))
                                for r in refs for matches in matchers)
        fingerprint_hash.update(planner.canonical([oid, metadata.get(oid), refs,
            [r['perspectiveId'] for r in refs if (oid, r['perspectiveId'], r['revision']) in completed]]).encode())
        fingerprint_hash.update(b'\n')
    for oid in sorted(metadata):
        fingerprint_hash.update(planner.canonical([oid, metadata[oid]]).encode())
        fingerprint_hash.update(b'\n')
    obligation_digest = obligation_hash.hexdigest()
    if any(p.get('expectedObligationSetDigest', obligation_digest) != obligation_digest for p in (passes or [])):
        raise ValueError('pass expected obligation set changed')
    fingerprint = planner.digest([scope['coverageScopeId'], scope['generation'], scope['snapshotId'],
        scope['profileId'], scope['decompositionDigest'], common.library_digest(library),
        planner.digest(packs), manifest, policy, model, passes, budget_config, shard_size,
        fingerprint_hash.hexdigest(), list(diagnostics), sorted(requeue_keys),
        planner.PLANNER_VERSION])
    meta = dict(planId='PLAN-' + fingerprint[:16], fingerprint=fingerprint, scopeId=scope['coverageScopeId'],
                snapshotId=scope['snapshotId'], profileId=scope['profileId'], projectId=scope['projectId'],
                generation=scope['generation'], decompositionDigest=scope['decompositionDigest'],
                expected=count, expectedAssignments=assignment_count, obligationSetDigest=obligation_digest,
                requeueDigest=planner.digest(sorted(requeue_keys)),
                commonLibraryDigest=common.library_digest(library),
                shardCount=-(-len(seen) // shard_size),
                passes=passes or [planner.DEFAULT_PASS],
                diagnostics=list(diagnostics), plannerVersion=planner.PLANNER_VERSION,
                provisional=scope.get('denominatorState') != 'FIXED' or manifest is None or bool(diagnostics))

    def shards(skip=()):
        iterator = stream()
        for number in itertools.count():
            chunk = list(itertools.islice(iterator, shard_size))
            if not chunk:
                break
            if number in skip:
                continue
            primary_ids = {oid for oid, _ in chunk}
            context_ids, queue = set(primary_ids), list(primary_ids)
            depth = (policy or {}).get('maxContextDepth', planner.DEFAULT_POLICY['maxContextDepth'])
            for _ in range(depth):
                following = []
                for oid in queue:
                    for ref in metadata.get(oid, {}).get('requires', []):
                        target = ref['occurrenceId']
                        if target not in context_ids:
                            context_ids.add(target)
                            following.append(target)
                queue = following
            occ = []
            for index, oid in enumerate(sorted(context_ids)):
                base = metadata.get(oid) or dict(occurrenceId=oid, status='unavailable', tokens=1,
                                                 blockedReason='SOURCE_UNAVAILABLE')
                # Stable document order, including context outside the shard.
                factor = (budget_config.get('correction') or {}).get('input', 1)
                occ.append(dict(base, order=index, rawTokens=base['tokens'], tokens=math.ceil(base['tokens'] * factor)))
            occ.sort(key=lambda o: (o.get('documentId', ''), metadata.get(o['occurrenceId'], {}).get('order', 0),
                                    o['occurrenceId']))
            for order, o in enumerate(occ):
                o['order'] = order
            refs, mapping = [], {}
            for oid, rows in chunk:
                for row in rows:
                    key = (oid, row['perspectiveId'], row['revision'])
                    refs.append(dict(occurrenceId=oid, perspectiveId=row['perspectiveId'], revision=row['revision'],
                                     state='valid' if key in completed else 'pending'))
                    mapping[planner.canonical(key)] = row['ref']
            inputs = dict(scopeId=scope['coverageScopeId'], projectId=scope['projectId'], snapshotId=scope['snapshotId'],
                          profileId=scope['profileId'], occurrences=occ, obligations=refs, policy=policy, model=model,
                          passes=passes)
            plan = planner.plan_tasks(inputs)
            task_ids = {t['taskId']: f"{meta['planId']}-S{number:06d}-{t['taskId']}" for t in plan['tasks']}
            for task in plan['tasks']:
                task['taskId'] = task_ids[task['taskId']]
                task['dependencies'] = [task_ids[d] for d in task['dependencies']]
                if task.get('parentTaskId'):
                    task['parentTaskId'] = task_ids[task['parentTaskId']]
                task['planId'] = meta['planId']
            plan['planId'] = meta['planId']
            planner_budget.attach(plan, {o['occurrenceId']: o for o in occ}, budget_config)
            findings = planner.check_assignment(plan)
            if findings:
                raise ValueError('shard assignment failed: ' + planner.canonical(findings[:3]))
            questions = {p['perspectiveId']: p['question'] for p in common.active_perspectives(library)}
            pack_questions = {(p['packId'], q['id']): q['question'] for p in packs.values() for q in p['perspectives']}
            for row in mapping.values():
                row.setdefault('question', questions.get(row['perspectiveId']) if row['packId'] == 'COMMON'
                               else pack_questions.get((row['packId'], row['perspectiveId'])))
            yield number, dict(plan=plan, budgetConfig=budget_config, planningOptions=base_options, obligationRefs=mapping,
                               occurrenceRefs={o['occurrenceId']: o for o in occ})
    return meta, shards


def persist(path, meta, shards):
    db = sqlite3.connect(path, timeout=30)
    db.executescript(SCHEMA)
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT body FROM plan_meta WHERE id=1').fetchone()
            if row and json.loads(row[0])['fingerprint'] != meta['fingerprint']:
                raise planner.PlanConflict('plan inputs changed; use a new plan database')
            db.execute('INSERT OR IGNORE INTO plan_meta VALUES(1,?)', (planner.canonical(meta),))
        existing = {r[0] for r in db.execute('SELECT number FROM shards')}
        for number, body in db.execute('SELECT number,body FROM shards WHERE number NOT IN (SELECT number FROM shard_stats)'):
            with db:
                save_stats(db, number, json.loads(body))
        for number, shard in shards(existing):
            digest = planner.digest(shard)
            with db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT digest FROM shards WHERE number=?', (number,)).fetchone()
                if row:
                    if row[0] != digest:
                        raise planner.PlanConflict('shard digest mismatch')
                    continue
                db.execute('INSERT INTO shards VALUES(?,?,?)', (number, digest, planner.canonical(shard)))
                save_stats(db, number, shard)
                db.executemany('INSERT INTO tasks VALUES(?,?,?)', ((t['taskId'], number, t['status'])
                               for t in shard['plan']['tasks']))
        return dict(shards=db.execute('SELECT COUNT(*) FROM shards').fetchone()[0], stats=stats(db),
                    tasks=db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],
                    complete=db.execute('SELECT COUNT(*) FROM shards').fetchone()[0] == meta['shardCount'])
    finally:
        db.close()


def save_stats(db, number, shard):
    s = shard['plan']['summary']
    db.execute('INSERT OR REPLACE INTO shard_stats VALUES(?,?,?,?,?,?)', (number, s['taskCount'],
        s['blockedCount'], s['primaryTokensEstimate'], s['supplementaryTokensEstimate'], s['outputTokensReserve']))


def stats(db):
    row = db.execute('SELECT SUM(tasks),SUM(blocked),SUM(primary_tokens),SUM(supplementary_tokens),SUM(output_tokens) '
                     'FROM shard_stats').fetchone()
    return dict(zip(('tasks', 'blocked', 'primaryTokens', 'supplementaryTokens', 'outputTokens'), (n or 0 for n in row)))


def completed_results(scope, metadata, library, packs, manifest, common_path=None, ip_path=None):
    completed = set()
    if common_path and Path(common_path).is_file():
        db = readonly(common_path)
        try:
            digest = common.library_digest(library)
            from perspective_workbench import pending_requeues
            queued = pending_requeues(db, scope, digest)
            rows = db.execute('SELECT occurrence,perspective,revision,body FROM results '
                'WHERE scope=? AND generation=? AND library=?',
                (scope['coverageScopeId'], scope['generation'], digest))
            for oid, pid, revision, body in rows:
                if oid in metadata and json.loads(body).get('inputDigest') == metadata[oid]['digest']:
                    completed.add((oid, pid, revision))
            completed.difference_update(queued)
        finally:
            db.close()
    if manifest and ip_path and Path(ip_path).is_file():
        db = readonly(ip_path)
        try:
            rows = db.execute('SELECT ip_scope,occurrence,pack,revision,perspective,body FROM results '
                'WHERE coverage=? AND generation=? AND manifest=? AND packs=?', binding(scope, manifest, packs))
            for sid, oid, pack, revision, pid, body in rows:
                if oid in metadata and json.loads(body).get('inputDigest') == metadata[oid]['digest']:
                    qualified = json.dumps([sid, pack, pid], separators=(',', ':'))
                    completed.add((oid, qualified, revision))
        finally:
            db.close()
    return completed


def workbench_page(root, snapshot, profile, offset=0, limit=50, task_id=None, status=None):
    import security_confidentiality
    if type(offset) is not int or offset < 0 or not 1 <= limit <= 100:
        raise ValueError('invalid page')
    if status not in (None, 'PLANNED', 'BLOCKED', 'SUPERSEDED'):
        raise ValueError('invalid status')
    from pass_workbench import plan_path
    path = plan_path(root)
    if not path.exists():
        return dict(available=False)
    db = readonly(path)
    try:
        meta = json.loads(db.execute('SELECT body FROM plan_meta WHERE id=1').fetchone()[0])
        stale = meta['snapshotId'] != snapshot or meta['profileId'] != profile
        if not stale:
            from origin_workbench import current_scope
            try:
                _, scope = current_scope(root, snapshot, profile, meta['scopeId'])
                stale = scope['generation'] != meta['generation'] or scope['decompositionDigest'] != meta['decompositionDigest']
                from perspective_workbench import pending_requeues
                media_path = security_confidentiality.check_relative_path(root, '.sael/coverage/perspectives.sqlite3')
                queued = set()
                if media_path.exists():
                    qdb = readonly(media_path)
                    try:
                        selected = qdb.execute('SELECT digest FROM selections WHERE scope=? AND generation=?',
                                               (scope['coverageScopeId'], scope['generation'])).fetchone()
                        library_digest = selected[0] if selected else common.library_digest(common.common_library())
                        if meta.get('commonLibraryDigest', library_digest) != library_digest:
                            stale = True
                        queued = pending_requeues(qdb, scope, library_digest)
                    finally:
                        qdb.close()
                if queued and meta.get('requeueDigest') != planner.digest(sorted(queued)):
                    stale = True
                elif meta.get('requeueDigest') and meta['requeueDigest'] != planner.digest(sorted(queued)):
                    stale = True
            except KeyError:
                stale = True
        where, args = (' WHERE status=?', (status,)) if status else ('', ())
        total = db.execute('SELECT COUNT(*) FROM tasks' + where, args).fetchone()[0]
        rows = db.execute('SELECT id,shard,status FROM tasks' + where + ' ORDER BY shard,id LIMIT ? OFFSET ?',
                          (*args, limit, offset)).fetchall()
        detail = None
        if task_id:
            row = db.execute('SELECT shard FROM tasks WHERE id=?', (task_id,)).fetchone()
            if not row:
                raise KeyError(task_id)
            digest, body = db.execute('SELECT digest,body FROM shards WHERE number=?', row).fetchone()
            shard = json.loads(body)
            if planner.digest(shard) != digest:
                raise ValueError('plan shard digest mismatch')
            task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
            identity_name = '.sael/coverage/identity.sqlite3'
            identity_path = security_confidentiality.check_relative_path(root, identity_name)
            for suffix in ('-wal', '-shm'):
                security_confidentiality.check_relative_path(root, identity_name + suffix)
            identity = readonly(identity_path) if identity_path.exists() else None
            sources = {}
            try:
                ids = {e['occurrenceId'] for e in task['primary'] + task['supplementary']}
                for oid in ids:
                    source = dict(shard['occurrenceRefs'].get(oid) or {})
                    if identity and source.get('digest'):
                        row = identity.execute('SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?',
                                               (oid, source['digest'])).fetchone()
                        if row and row[0] is not None:
                            source.update(text=row[0][:32768], textTruncated=len(row[0]) > 32768)
                    sources[oid] = source
            finally:
                if identity:
                    identity.close()
            obligations = []
            for entry in task['primary']:
                key = planner.canonical([entry['occurrenceId'], entry['perspectiveId'], planner._entry_revision(entry)])
                obligations.append(dict(**entry, reference=shard['obligationRefs'][key],
                                        sourceRef=entry['occurrenceId']))
            detail = dict(task=task, obligations=obligations, shardDigest=digest, sources=sources,
                          budgetConfig=shard.get('budgetConfig'),
                          supplementary=task['supplementary'])
        stored = db.execute('SELECT COUNT(*) FROM shards').fetchone()[0]
        return dict(available=True, meta=meta, stale=stale, complete=stored == meta['shardCount'],
                    storedShards=stored, stats=stats(db), items=[dict(id=i, shard=n, status=s) for i, n, s in rows],
                    total=total, nextOffset=offset + limit if offset + limit < total else None, detail=detail)
    finally:
        db.close()


def edit_shard(shard, task_ids, operation, split_reason=None):
    plan = shard['plan']
    tasks = {t['taskId']: t for t in plan['tasks']}
    if len(set(task_ids)) != len(task_ids) or any(t not in tasks for t in task_ids):
        raise ValueError('unknown or duplicate task')
    selected = [tasks[t] for t in task_ids]
    if any(t['status'] == 'SUPERSEDED' for t in selected):
        raise ValueError('task already superseded')
    occurrences = list(shard['occurrenceRefs'].values())
    before = len(plan['tasks'])
    if operation == 'split' and len(selected) == 1:
        children = planner.resplit_task(plan, task_ids[0], split_reason, occurrences=occurrences)
    elif operation == 'merge' and len(selected) >= 2:
        if len({t['passId'] for t in selected}) != 1 or any(t['status'] != 'PLANNED' for t in selected):
            raise ValueError('only planned tasks in the same pass can be merged')
        if max(t['splitDepth'] for t in selected) >= plan['policy']['maxSplitDepth']:
            raise ValueError('edit depth limit reached')
        expected = {planner.obligation_key(o): o for o in plan['expected']}
        refs = [expected[(e['occurrenceId'], e['perspectiveId'])] for t in selected for e in t['primary']]
        context = planner._Context({o['occurrenceId']: o for o in occurrences}, plan['policy'], plan['model'])
        if not context.estimate(refs)[4]:
            raise ValueError('merged task exceeds budget or lacks required context')
        pass_info = next(p for p in plan['passes'] if p['passId'] == selected[0]['passId'])
        builder = planner._Builder(plan['planId'], plan['scopeId'], plan['scopeDigest'], pass_info)
        builder.tasks = plan['tasks']
        child = builder.add(refs, context, depth=max(t['splitDepth'] for t in selected) + 1)
        children = [child]
        for t in selected:
            t['status'], t['supersededReason'] = 'SUPERSEDED', 'MANUAL_MERGE'
            t['childTaskIds'] = [child['taskId']]
    else:
        raise ValueError('invalid edit operation')
    # Newly created local IDs may overlap other shards. Namespace them by this shard's plan.
    prefix = plan['tasks'][0]['taskId'].rsplit('-TASK-', 1)[0]
    rename = {t['taskId']: prefix + '-' + t['taskId'] for t in plan['tasks'][before:]}
    for t in plan['tasks']:
        t['taskId'] = rename.get(t['taskId'], t['taskId'])
        t['dependencies'] = [rename.get(d, d) for d in t['dependencies']]
        if t.get('parentTaskId'):
            t['parentTaskId'] = rename.get(t['parentTaskId'], t['parentTaskId'])
        if 'childTaskIds' in t:
            t['childTaskIds'] = [rename.get(d, d) for d in t['childTaskIds']]
    if operation == 'merge':
        planner._link_dependencies(plan['tasks'], {o['occurrenceId']: o for o in occurrences})
    if shard.get('budgetConfig'):
        planner_budget.attach(plan, {o['occurrenceId']: o for o in occurrences}, shard['budgetConfig'])
        if operation == 'merge' and any(t['status'] != 'PLANNED' for t in children):
            raise ValueError('merged task exceeds token budget')
    plan['summary'] = planner._summary(plan['tasks'])
    plan['planDigest'] = planner.digest({k: v for k, v in plan.items() if k != 'planDigest'})
    findings = planner.check_assignment(plan)
    if findings:
        raise ValueError('edit failed assignment check: ' + planner.canonical(findings[:3]))
    return dict(previous=task_ids, children=[t['taskId'] for t in children], summary=plan['summary'])


def budget_preview(root, snapshot, profile, task_id, options):
    view = workbench_page(root, snapshot, profile, limit=1, task_id=task_id)
    if not view.get('available') or view['stale']:
        raise ValueError('plan is stale or unavailable')
    if not isinstance(options, dict) or set(options) - {'profile', 'limits', 'reserves', 'correction', 'policy_revision'}:
        raise ValueError('invalid budget options')
    config = planner_budget.settings(**options)
    from pass_workbench import plan_path
    path = plan_path(root)
    db = readonly(path)
    try:
        row = db.execute('SELECT shard FROM tasks WHERE id=?', (task_id,)).fetchone()
        digest, body = db.execute('SELECT digest,body FROM shards WHERE number=?', row).fetchone()
        shard = json.loads(body)
        if planner.digest(shard) != digest:
            raise ValueError('shard digest mismatch')
        old = shard['plan']
        opts = shard.get('planningOptions') or {}
        policy, model = planner_budget.planner_options(opts.get('policy'), opts.get('model'), config)
        factor = (config.get('correction') or {}).get('input', 1)
        occ = [dict(o, tokens=math.ceil(o.get('rawTokens', o['tokens']) * factor))
               for o in shard['occurrenceRefs'].values()]
        inputs = dict(scopeId=old['scopeId'], projectId=old['projectId'], snapshotId=old['snapshotId'],
                      profileId=old['profileId'], occurrences=occ, obligations=old['expected'],
                      policy=policy, model=model, passes=opts.get('passes') or old['passes'])
        new = planner.plan_tasks(inputs)
        planner_budget.attach(new, {o['occurrenceId']: o for o in occ}, config)
        def groups(plan):
            result = {}
            for task in plan['tasks']:
                if task['status'] == 'SUPERSEDED':
                    continue
                keys = frozenset((e['occurrenceId'], e['perspectiveId']) for e in task['primary'])
                for key in keys:
                    result[(task['passId'], key)] = keys
            return result
        a, b = groups(old), groups(new)
        changed = sum(a.get(k) != b.get(k) for k in a.keys() | b.keys())
        return dict(shardDigest=digest, before=old['summary'], after=new['summary'],
                    changedAssignments=changed, budgetConfig=config, qualityEvaluation='NOT_RUN',
                    note='Preview only; create a new plan to apply a policy change.')
    finally:
        db.close()


def revise(root, snapshot, profile, task_ids, operation, split_reason, actor, reason, expected_digest=None,
           preview_digest=None, commit=False):
    import security_confidentiality
    if not task_ids or len(task_ids) > 20 or not actor or not reason:
        raise ValueError('tasks, actor and reason required')
    if operation == 'split' and split_reason not in ('BUDGET_EXCEEDED', 'OUTPUT_TRUNCATED'):
        raise ValueError('invalid split reason')
    view = workbench_page(root, snapshot, profile, limit=1)
    if not view.get('available') or view['stale'] or not view['complete']:
        raise ValueError('plan is unavailable, incomplete or stale')
    from pass_workbench import plan_path
    path = plan_path(root)
    db = sqlite3.connect(path, timeout=30)
    try:
        db.executescript(SCHEMA)
        with db:
            db.execute('BEGIN IMMEDIATE')
            rows = [db.execute('SELECT shard FROM tasks WHERE id=?', (t,)).fetchone() for t in task_ids]
            if any(r is None for r in rows) or len({r[0] for r in rows}) != 1:
                raise ValueError('tasks must belong to the same shard')
            number = rows[0][0]
            digest, body = db.execute('SELECT digest,body FROM shards WHERE number=?', (number,)).fetchone()
            shard = json.loads(body)
            if planner.digest(shard) != digest or expected_digest != digest:
                raise ValueError('shard changed; reload before editing')
            diff = edit_shard(shard, task_ids, operation, split_reason)
            preview = planner.digest([digest, shard, operation, task_ids])
            if commit:
                if preview_digest != preview:
                    raise ValueError('preview changed; review again')
                import time
                version = db.execute('SELECT COALESCE(MAX(version),0)+1 FROM shard_history WHERE number=?',
                                     (number,)).fetchone()[0]
                db.execute('INSERT INTO shard_history VALUES(?,?,?,?,?,?,?)',
                           (number, version, digest, body, actor, reason, time.time()))
                new_digest = planner.digest(shard)
                db.execute('UPDATE shards SET digest=?,body=? WHERE number=?',
                           (new_digest, planner.canonical(shard), number))
                save_stats(db, number, shard)
                db.execute('DELETE FROM tasks WHERE shard=?', (number,))
                db.executemany('INSERT INTO tasks VALUES(?,?,?)', ((t['taskId'], number, t['status'])
                               for t in shard['plan']['tasks']))
            return dict(previewDigest=preview, diff=diff)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('scope-db', 'identity-db', 'structures', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    for name in ('ip-manifest', 'common-results', 'ip-results', 'policy', 'model', 'passes', 'budget-profile',
                 'quality-limits', 'reserves', 'correction'):
        parser.add_argument('--' + name, type=Path)
    parser.add_argument('--scope', required=True)
    parser.add_argument('--shard-size', type=int, default=64)
    parser.add_argument('--budget-policy-revision', type=int, default=1)
    parser.add_argument('--budget-policy-db', type=Path, help='Use the latest approved local budget policy')
    parser.add_argument('--write', action='store_true', help='Persist or resume the plan database')
    args = parser.parse_args()
    read_json = lambda path: json.loads(path.read_text(encoding='utf8')) if path else None
    coverage = SourceCoverageStore(args.scope_db, readonly=True)
    identity = readonly(args.identity_db)
    try:
        scope = coverage.load_scope(args.scope)
        metadata, diagnostics = source_metadata(scope, identity, args.structures)
        import reference_workbench
        publication_path = args.identity_db.parent / 'references.sqlite3'
        reference_diagnostics = reference_workbench.apply_publication(publication_path, scope, metadata)
        diagnostics.extend(reference_diagnostics)
        if any(d['code'] == 'REFERENCE_PUBLICATION_STALE' for d in reference_diagnostics):
            for occurrence in metadata.values():
                occurrence['requires'].append(dict(occurrenceId='missing:reference-publication',
                    reason='REFERENCE_CONTEXT_STALE', required=True))
        missing = sum(e['processingRole'] == 'PRIMARY' and e.get('occurrenceId') not in metadata
                      for e in scope['entries'])
        if missing:
            diagnostics.append(dict(code='SOURCE_BINDING_UNAVAILABLE', count=missing))
        from source_coverage_ledger import aggregate
        if aggregate(scope)['scope']['denominatorState'] != 'FIXED':
            diagnostics.append(dict(code='SOURCE_DENOMINATOR_PROVISIONAL'))
        manifest, packs, library = read_json(args.ip_manifest), ip.load_packs(), common.common_library()
        if manifest:
            view = build_page(scope, manifest, packs, limit=1)
            if view['unassignedCount'] or view['issues']:
                diagnostics.append(dict(code='IP_ATTRIBUTION_INCOMPLETE', unassigned=view['unassignedCount'],
                                        issues=view['issues']))
            if view['exclusions']:
                diagnostics.append(dict(code='IP_EXCLUSION_REVIEW_REQUIRED', count=len(view['exclusions'])))
        else:
            diagnostics.append(dict(code='IP_MANIFEST_UNAVAILABLE'))
        if args.common_results and args.common_results.is_file():
            db = readonly(args.common_results)
            try:
                row = db.execute('SELECT body FROM selections JOIN libraries USING(scope,generation,digest) '
                    'WHERE scope=? AND generation=?', (args.scope, scope['generation'])).fetchone()
                if row:
                    library = json.loads(row[0])
            finally:
                db.close()
        common.validate_library(library)
        completed = completed_results(scope, metadata, library, packs, manifest, args.common_results, args.ip_results)
        requeue_keys = set()
        if args.common_results and args.common_results.is_file():
            from perspective_workbench import pending_requeues
            db = readonly(args.common_results)
            try:
                requeue_keys = pending_requeues(db, scope, common.library_digest(library))
            finally:
                db.close()
        if args.budget_policy_db:
            if any((args.budget_profile, args.quality_limits, args.reserves, args.correction)) or args.budget_policy_revision != 1:
                raise ValueError('policy database cannot be combined with budget overrides')
            if not args.budget_policy_db.is_file():
                raise ValueError('budget policy database not found')
            store = planner_budget.PolicyStore(args.budget_policy_db)
            try:
                revision, approved = store.current()
            finally:
                store.close()
            config = planner_budget.settings(**approved, policy_revision=revision)
        else:
            config = planner_budget.settings(read_json(args.budget_profile), read_json(args.quality_limits),
                                             read_json(args.reserves), read_json(args.correction), args.budget_policy_revision)
        meta, shards = make_plan(scope, metadata, manifest, packs, library, policy=read_json(args.policy),
            model=read_json(args.model), passes=read_json(args.passes), completed=completed,
            shard_size=args.shard_size, diagnostics=diagnostics, budget_config=config, requeue_keys=requeue_keys)
        if args.write:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            meta['stored'] = persist(args.output, meta, shards)
        else:
            totals = dict(tasks=0, blocked=0, primaryTokens=0, supplementaryTokens=0, outputTokens=0)
            for _, shard in shards():
                s = shard['plan']['summary']
                for key, field in (('tasks', 'taskCount'), ('blocked', 'blockedCount'),
                    ('primaryTokens', 'primaryTokensEstimate'), ('supplementaryTokens', 'supplementaryTokensEstimate'),
                    ('outputTokens', 'outputTokensReserve')):
                    totals[key] += s[field]
            meta['stats'] = totals
        print(json.dumps(meta, ensure_ascii=False))
    finally:
        identity.close()
        coverage.close()


if __name__ == '__main__':
    main()
