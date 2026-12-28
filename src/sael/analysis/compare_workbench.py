"""SEC-017 bounded, source-bound comparison of independently accepted pass results."""
import json
from bisect import bisect_right
from collections import defaultdict

import ai_task_planner as planner
import extraction_compare as cmp

SCHEMA = """
CREATE TABLE IF NOT EXISTS comparisons (
 id TEXT PRIMARY KEY, scope_digest TEXT NOT NULL, body TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS comparison_reviews (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, comparison_id TEXT NOT NULL, group_id TEXT NOT NULL,
 decision TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL);
"""


def with_source_excerpts(groups, manifest, limit=1500):
    """Project original occurrence text for the displayed groups only."""
    targets = []
    for group in groups:
        try:
            key = json.loads(group['obligation'])
            oid = key[0] if isinstance(key, list) and key else None
        except (ValueError, TypeError, KeyError):
            oid = None
        targets.append((group, oid))
    result = []
    for group, oid in targets:
        excerpt = None
        for revision, doc in manifest.get('documents', {}).items():
            text = doc.get('occurrenceTexts', {}).get(oid)
            if text is not None:
                excerpt = dict(documentRevisionId=revision, occurrenceId=oid, documentId=doc['sourceId'],
                    occurrenceDigest=doc['occurrenceDigests'][oid], locator=doc.get('occurrences', {}).get(oid),
                    text=text[:limit], nextOffset=limit if len(text)>limit else None, truncated=len(text) > limit)
                break
        result.append(dict(group, sourceExcerpt=excerpt))
    return result


def source_window(manifest, occurrence, digest, offset, limit=1500):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 1500:
        raise ValueError('invalid source window')
    for revision, doc in manifest.get('documents', {}).items():
        if occurrence not in doc.get('occurrenceTexts', {}):
            continue
        if digest != doc['occurrenceDigests'][occurrence]:
            raise ValueError('source version changed')
        text = doc['occurrenceTexts'][occurrence]
        if offset > len(text):
            raise ValueError('source window outside occurrence')
        end = min(offset + limit, len(text))
        return dict(documentRevisionId=revision, documentId=doc['sourceId'], occurrenceId=occurrence,
            occurrenceDigest=digest, offset=offset, text=text[offset:end], nextOffset=end if end<len(text) else None)
    raise ValueError('source occurrence unavailable')


def common_gap_candidates(sections, links, draft_pass, pass_a, pass_b, common_occ):
    """Find source ranges covered by neither pass, including partial sentence gaps."""
    intervals = defaultdict(list)
    for link in links:
        loc = link.get('locator') or {}
        start, end = loc.get('start'), loc.get('end')
        if (draft_pass.get(link.get('requirementDraftId')) in (pass_a, pass_b) and
                type(start) is int and type(end) is int and 0 <= start < end):
            intervals[link['occurrenceId']].append((start, end))
    merged, ends = {}, {}
    for oid, ranges in intervals.items():
        union = []
        for start, end in sorted(ranges):
            if union and start <= union[-1][1]:
                union[-1] = (union[-1][0], max(end, union[-1][1]))
            else:
                union.append((start, end))
        merged[oid], ends[oid] = union, [end for _, end in union]
    gaps = []
    for sec in sections:
        oid = sec['occurrenceId']
        if oid not in common_occ:
            continue
        start, end = sec['start'], sec['end']
        cursor, uncovered = start, []
        ranges = merged.get(oid, [])
        i = bisect_right(ends.get(oid, []), start)
        while i < len(ranges) and ranges[i][0] < end:
            a, b = ranges[i]
            if a > cursor:
                uncovered.append([cursor, min(a, end)])
            cursor = max(cursor, b)
            i += 1
        if cursor < end:
            uncovered.append([cursor, end])
        if uncovered:
            gaps.append(dict(sectionId=sec['sectionId'], occurrenceId=oid, start=start, end=end,
                             uncoveredRanges=uncovered, difference=cmp.DIF['common_gap'], reviewState='PENDING'))
    return gaps


def bool_expr(node, signals):
    if not isinstance(node, dict):
        raise ValueError('unformalized')
    op = node.get('op')
    if op == 'symbol' and node.get('name') in signals:
        return node['name']
    if op == 'literal' and type(node.get('value')) in (bool, int) and node['value'] in (0, 1):
        return str(int(node['value']))
    if op == 'not':
        return '!(' + bool_expr(node.get('arg', node.get('args', [None])[0]), signals) + ')'
    args = node.get('args', [])
    if op in ('and', 'or') and len(args) >= 2:
        return '(' + (' && ' if op == 'and' else ' || ').join(bool_expr(a, signals) for a in args) + ')'
    if op in ('eq', 'ne') and len(args) == 2:
        a, b = (bool_expr(x, signals) for x in args)
        equal = '((' + a + ' && ' + b + ') || (!(' + a + ') && !(' + b + ')))'
        return equal if op == 'eq' else '!(' + equal + ')'
    raise ValueError('outside declared boolean model')


def normalize(record, draft, ident, model):
    guard, action, formal = None, {}, False
    if model:
        signals = set(model['signals'])
        try:
            guard = bool_expr(draft.get('condition'), signals)
            effect = draft.get('effect') or {}
            args = effect.get('args', [])
            if effect.get('op') != 'eq' or len(args) != 2 or args[0].get('op') != 'symbol' or \
                    args[0].get('name') not in signals or args[1].get('op') != 'literal' or \
                    type(args[1].get('value')) not in (int, bool) or args[1]['value'] not in (0, 1):
                raise ValueError('unsupported effect')
            action = {args[0]['name']: int(args[1]['value'])}
            formal = True
        except (ValueError, IndexError, TypeError, AttributeError):
            pass
    return dict(id=ident, guard=guard, action=action, formal=formal, origin=draft.get('origin'),
        statement=draft.get('statement'), condition=draft.get('condition'), effect=draft.get('effect'),
        timing=draft.get('timing'), exceptions=draft.get('exceptions'), numeric=draft.get('numeric'),
        evidence=draft.get('evidence'), unformalized=draft.get('unformalized'),
        relations=draft.get('relatedObligations'), negated=draft.get('negated'),
        sourceRange=record['occurrenceId'])


def compare_structural(a, b, model):
    if a['formal'] and b['formal'] and model:
        result = cmp.compare_pair(a, b, model.get('assumptions', []))
        result['formalCheck']['model'] = 'DECLARED_BOOLEAN_2STATE'
        result['formalCheck']['equivalenceScope'] = 'GUARD_AND_BOOLEAN_EFFECT_ONLY'
        result['formalCheck']['naturalLanguageSupport'] = 'PENDING'
        return result
    differences = []
    for field, code in (('condition', 'incomparable'), ('effect', 'incomparable'), ('timing', 'timing'),
                        ('exceptions', 'exception'), ('numeric', 'numeric'), ('evidence', 'evidence'),
        ('origin', 'origin'), ('relations', 'exception'), ('unformalized', 'incomparable')):
        if a.get(field) != b.get(field):
            differences.append(cmp.DIF[code])
    same = all(a.get(k) == b.get(k) for k in ('condition', 'effect', 'statement', 'unformalized'))
    if same and not differences and a.get('condition') is not None and a.get('effect') is not None:
        differences = [cmp.DIF['structural']]
    else:
        differences.append(cmp.DIF['incomparable'])
    return dict(leftRef=a['id'], rightRef=b['id'], differences=sorted(set(differences)),
        formalCheck=dict(status='UNSUPPORTED', reason='no supported declared boolean model'),
        reviewState='PENDING')


def evaluate(shard, ledger, pass_a, pass_b, model=None, limit=10000, source_context=None):
    import run_workbench as rw
    if pass_a == pass_b or type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError('distinct passes and bounded search limit required')
    passes = {p['passId'] for p in shard['plan']['passes']}
    if not {pass_a, pass_b} <= passes:
        raise ValueError('unknown pass')
    if model is not None:
        if (not isinstance(model, dict) or model.get('kind') != 'BOOLEAN_2STATE' or
            not isinstance(model.get('signals'), list) or not model['signals'] or
            any(not isinstance(s, str) or not s.isidentifier() for s in model['signals']) or
            not model.get('approvedBy') or not isinstance(model.get('assumptions', []), list)):
            raise ValueError('explicit reviewed two-state model required')
        try:
            for assumption in model.get('assumptions', []):
                if not isinstance(assumption, str):
                    raise ValueError('invalid model assumption')
                tree = cmp._guard_tree(assumption)
                if cmp._vars(tree, set()) - set(model['signals']):
                    raise ValueError('assumption contains undeclared signals')
        except cmp.Unsupported as exc:
            raise ValueError('unsupported model assumption') from exc
    task_pass, expected = {}, {pass_a: set(), pass_b: set()}
    for t in shard['plan']['tasks']:
        if t['status'] == 'SUPERSEDED' or t['passId'] not in expected:
            continue
        task_pass[t['taskId']] = t['passId']
        expected[t['passId']].update(rw.key(e) for e in t['primary'])
    states = {p: {} for p in expected}
    records = {p: {} for p in expected}
    have = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='pass_attempts'").fetchone()
    clean = {r[0] for r in ledger.db.execute('SELECT attempt,body FROM pass_attempts')
             if json.loads(r[1])['isolation']['blindInput']} if have else set()
    result_digests = []
    for row in ledger.db.execute('SELECT task_id,key,attempt_id,digest,payload FROM results ORDER BY task_id,key'):
        p = task_pass.get(row['task_id'])
        if p is None:
            continue
        result_digests.append([row['task_id'], row['key'], row['digest'], row['attempt_id']])
        if row['attempt_id'] not in clean:
            states[p][row['key']] = 'QUARANTINED_OR_UNVERIFIED'
            continue
        record = json.loads(row['payload']).get('outputRecord') or {}
        if record.get('disposition') == 'PARTIAL' or not record:
            states[p][row['key']] = 'PARTIAL'
            continue
        if record.get('disposition') in ('UNCERTAIN', 'CONFLICT'):
            states[p][row['key']] = 'UNRESOLVED'
            continue
        states[p][row['key']] = 'RETURNED'
        records[p][row['key']] = record
    union = expected[pass_a] | expected[pass_b]
    for p in expected:
        for key in union - expected[p]:
            states[p][key] = 'NOT_TARGETED'
    for t in shard['plan']['tasks']:
        if t['passId'] in states and t['status'] == 'BLOCKED':
            for e in t['primary']:
                states[t['passId']].setdefault(rw.key(e), 'BLOCKED')
    scope = cmp.build_scope(dict(planId=shard['plan']['planId'], scopeDigest=shard['plan']['scopeDigest'],
        snapshotId=shard['plan']['snapshotId'], profileId=shard['plan']['profileId'], passA=pass_a, passB=pass_b,
        inputManifestDigest=planner.digest(sorted([t['taskId'], t.get('inputDigest')] for t in shard['plan']['tasks']
            if t['passId'] in expected)), contractVersion=planner.RESULT_CONTRACT_VERSION,
        sourceDigest=planner.digest(sorted([oid, ref.get('version'), ref.get('digest')]
            for oid, ref in shard.get('occurrenceRefs', {}).items())),
        resultsDigest=planner.digest(result_digests), model=model, searchLimit=limit), union, states[pass_a], states[pass_b])
    comparable = set(scope['comparable']) & expected[pass_a] & expected[pass_b]
    groups, examined, incomplete = [], 0, False
    for obligation in sorted(comparable):
        left, right = records[pass_a][obligation], records[pass_b][obligation]
        da, db = left['disposition'], right['disposition']
        gid = 'CMPG-' + planner.digest([scope['scopeDigest'], obligation])[:20]
        if da != 'EXTRACTED' or db != 'EXTRACTED':
            dif = [cmp.DIF['negation']] if da != db else [cmp.DIF['incomparable']]
            groups.append(dict(id=gid, obligation=obligation, leftDisposition=da, rightDisposition=db,
                differences=dif, relation='DISPOSITION', reviewState='PENDING'))
            continue
        la = [normalize(left, d, 'D-' + planner.digest([pass_a, obligation, d['localDraftId']])[:20], model)
              for d in left['requirements']]
        ra = [normalize(right, d, 'D-' + planner.digest([pass_b, obligation, d['localDraftId']])[:20], model)
              for d in right['requirements']]
        pairs = []
        def index_keys(d):
            keys = set()
            for ev in d.get('evidence') or []:
                if isinstance(ev, dict) and ev.get('locatorRef') and ev.get('quote'):
                    keys.add(('evidence', ev['locatorRef'], ev['quote']))
            effect = d.get('effect') or {}
            for arg in effect.get('args', []) if isinstance(effect, dict) else []:
                if isinstance(arg, dict) and arg.get('op') == 'symbol' and arg.get('name'):
                    keys.add(('signal', arg['name']))
            if d.get('statement'):
                keys.add(('statement', d['statement']))
            return keys
        index = defaultdict(set)
        for i, b in enumerate(ra):
            for k in index_keys(b):
                index[k].add(i)
        matched_left, matched_right = set(), set()
        for a in la:
            choices = set().union(*(index.get(k, set()) for k in index_keys(a)))
            for i in sorted(choices):
                if examined >= limit:
                    incomplete = True
                    break
                examined += 1
                matched_left.add(a['id'])
                matched_right.add(ra[i]['id'])
                pairs.append(compare_structural(a, ra[i], model))
            if incomplete:
                break
        relation = 'ONE_TO_ONE' if len(la) == len(ra) == 1 else (
            'ONE_TO_N' if len(la) == 1 else 'N_TO_ONE' if len(ra) == 1 else 'N_TO_M')
        differences = sorted({d for p in pairs for d in p['differences']})
        if relation != 'ONE_TO_ONE':
            differences.append(cmp.DIF['granularity'])
        group = dict(id=gid, obligation=obligation, relation=relation, left=la, right=ra, pairs=pairs,
                     differences=sorted(set(differences)), reviewState='PENDING',
                     leftOnly=[] if incomplete else [a['id'] for a in la if a['id'] not in matched_left],
                     rightOnly=[] if incomplete else [b['id'] for b in ra if b['id'] not in matched_right])
        if group['leftOnly']:
            group['differences'].append(cmp.DIF['left_only'])
        if group['rightOnly']:
            group['differences'].append(cmp.DIF['right_only'])
        if not incomplete and not group['leftOnly'] and not group['rightOnly'] and relation == 'ONE_TO_N' and model and la[0]['formal'] and all(r['formal'] for r in ra):
            group['groupFormalCheck'] = cmp.compare_one_to_many(la[0], ra, model.get('assumptions', []))
        if not incomplete and not group['leftOnly'] and not group['rightOnly'] and relation == 'N_TO_ONE' and model and ra[0]['formal'] and all(r['formal'] for r in la):
            group['groupFormalCheck'] = cmp.compare_many_to_one(la, ra[0], model.get('assumptions', []))
        check = group.get('groupFormalCheck')
        if check:
            # Pairwise guards differ naturally in a partition. Report the
            # group-level guard finding while retaining pair details below.
            if check['status'] == 'DECOMPOSITION_CANDIDATE':
                group['differences'] = [d for d in group['differences'] if d not in
                    (cmp.DIF['missing_condition'], cmp.DIF['extra_condition'])]
            group['differences'] = sorted(set(group['differences']) | set(check['differences']))
        groups.append(group)
        if incomplete:
            break
    gaps = []
    if source_context:
        sections, links, draft_pass = source_context
        common_occ = {json.loads(k)[0] for k in comparable}
        gaps = common_gap_candidates(sections, links, draft_pass, pass_a, pass_b, common_occ)
    return dict(scope=scope, groups=groups, commonGapCandidates=gaps,
                searchStatus='SEARCH_INCOMPLETE' if incomplete else 'COMPLETE',
                examinedPairs=examined, comparableCount=len(comparable), comparedCount=len(groups),
                uncomparedCount=len(comparable)-len(groups), commonGapCount=len(gaps),
                comparisonId='CMP-' + scope['scopeDigest'].split('-')[-1][:24])


def action(root, snapshot, profile, shard, ledger, operation, actor, reason, payload):
    if not isinstance(payload, dict):
        raise ValueError('comparison parameters required')
    if operation == 'compare-source':
        from evidence_workbench import projection
        manifest, _, _, _ = projection(root, snapshot, profile, shard, ledger)
        return source_window(manifest, payload.get('occurrenceId'), payload.get('occurrenceDigest'),
                             payload.get('offset'))
    if payload.get('model') is not None:
        model = payload['model']
        if not isinstance(model, dict):
            raise ValueError('invalid formal model')
        if model.get('approvedBy') != actor:
            saved = False
            if operation in ('compare-review-preview', 'compare-review') and ledger.db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='comparisons'").fetchone():
                for row in ledger.db.execute('SELECT body FROM comparisons'):
                    m = json.loads(row[0])['scope']['meta']
                    if (m.get('model') == model and m.get('passA') == payload.get('passA') and
                            m.get('passB') == payload.get('passB')):
                        saved = True
                        break
            if not saved:
                raise ValueError('reviewed model must identify its approver')
    source_manifest = {}
    def compute():
        nonlocal source_manifest
        from evidence_workbench import projection
        source_manifest, _, sections, links = projection(root, snapshot, profile, shard, ledger)
        draft_pass = {}
        task_pass = {t['taskId']: t['passId'] for t in shard['plan']['tasks']}
        clean = {r[0] for r in ledger.db.execute('SELECT attempt,body FROM pass_attempts')
                 if json.loads(r[1])['isolation']['blindInput']} if ledger.db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='pass_attempts'").fetchone() else set()
        for row in ledger.db.execute('SELECT task_id,key,payload,attempt_id FROM results'):
            if row['attempt_id'] not in clean:
                continue
            record = json.loads(row['payload']).get('outputRecord') or {}
            for d in record.get('requirements', []):
                rid = 'DRAFT-' + planner.digest([row['task_id'], row['key'], d['localDraftId']])[:24]
                draft_pass[rid] = task_pass.get(row['task_id'])
        return evaluate(shard, ledger, payload.get('passA'), payload.get('passB'), payload.get('model'),
                        payload.get('limit', 10000), (sections, links, draft_pass))
    if operation == 'compare-page':
        have = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='comparisons'").fetchone()
        row = ledger.db.execute('SELECT body FROM comparisons WHERE id=?', (payload.get('comparisonId'),)).fetchone() if have else None
        if not row:
            raise ValueError('saved comparison unavailable')
        result = json.loads(row[0])
        meta = result['scope']['meta']
        current = evaluate(shard, ledger, meta['passA'], meta['passB'], meta.get('model'), meta['searchLimit'])
        offset, limit = payload.get('offset', 0), payload.get('limit', 50)
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('invalid comparison page')
        stale = current['scope']['scopeDigest'] != result['scope']['scopeDigest']
        groups = result['groups'][offset:offset+limit]
        if not stale:
            from evidence_workbench import projection
            manifest, _, _, _ = projection(root, snapshot, profile, shard, ledger)
            groups = with_source_excerpts(groups, manifest)
        return dict(comparisonId=result['comparisonId'], scope=result['scope'],
            stale=stale, groups=groups, total=len(result['groups']),
            commonGapCandidates=result['commonGapCandidates'][:200], searchStatus=result['searchStatus'],
            reviews=[dict(r) for r in ledger.db.execute('SELECT * FROM comparison_reviews WHERE comparison_id=?',
                                                         (result['comparisonId'],))])
    result = compute()
    token = planner.digest([result, actor, reason])
    def summary():
        return dict(result, groups=with_source_excerpts(result['groups'][:50], source_manifest),
                    commonGapCandidates=result['commonGapCandidates'][:200],
                    groupCount=len(result['groups']), previewDigest=token)
    if operation == 'compare-preview':
        return summary()
    if operation == 'compare-save':
        if payload.get('previewDigest') != token:
            raise ValueError('comparison preview changed')
        ledger.db.executescript(SCHEMA)
        with ledger._tx():
            if planner.digest([compute(), actor, reason]) != token:
                raise ValueError('comparison changed during save')
            ledger.db.execute('INSERT OR IGNORE INTO comparisons VALUES(?,?,?,?,?)',
                (result['comparisonId'], result['scope']['scopeDigest'], json.dumps(result, ensure_ascii=False), actor, reason))
        return summary()
    if operation == 'compare-review-preview':
        gid, decision = payload.get('groupId'), payload.get('decision')
        if gid not in {g['id'] for g in result['groups']} or decision not in ('ACCEPT_DIFFERENCE', 'DISMISS', 'NEEDS_CONTEXT'):
            raise ValueError('invalid comparison review')
        return dict(comparisonId=result['comparisonId'], groupId=gid, decision=decision,
                    previewDigest=planner.digest([token, gid, decision]))
    if operation == 'compare-review':
        gid, decision = payload.get('groupId'), payload.get('decision')
        if payload.get('previewDigest') != planner.digest([token, gid, decision]):
            raise ValueError('comparison preview changed')
        if gid not in {g['id'] for g in result['groups']} or decision not in ('ACCEPT_DIFFERENCE', 'DISMISS', 'NEEDS_CONTEXT'):
            raise ValueError('invalid comparison review')
        ledger.db.executescript(SCHEMA)
        if not ledger.db.execute('SELECT 1 FROM comparisons WHERE id=?', (result['comparisonId'],)).fetchone():
            raise ValueError('save comparison first')
        with ledger._tx():
            if planner.digest([compute(), actor, reason]) != token:
                raise ValueError('comparison changed during review')
            ledger.db.execute('INSERT INTO comparison_reviews(comparison_id,group_id,decision,actor,reason) VALUES(?,?,?,?,?)',
                (result['comparisonId'], gid, decision, actor, reason))
        return dict(comparisonId=result['comparisonId'], groupId=gid, decision=decision)
    raise ValueError('unknown comparison operation')
