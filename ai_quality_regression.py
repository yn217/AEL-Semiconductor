"""88 §7.2 AI quality metrics. Pure scoring; runners and gold loading are separate.

gold case: {id, control?:bool, required:[{id, role, alternatives?:[anchor]}],
            forbidden?:[anchor], undefinedExpected?:bool}
result:    {caseId, status:'ok'|'partial'|'failed'|'unprocessed', candidates:[
            {anchor, role, byteStart?, byteEnd?, refIds?:[id], approvable?:bool,
             flaggedUndefined?:bool}], seconds?, tokens?, cost?, humanFixSeconds?,
            canonicalChanged?:bool}
Missing results count as unprocessed; they are never dropped from denominators.

88 §7.3 regression rules (below): pure functions; no I/O, no approval.
"""
import json

RESEARCH_RECALL_TARGET = 0.9
_STATUSES = ('ok', 'partial', 'failed', 'unprocessed')
_UNKNOWN = {'value': None, 'status': 'unknown'}


def _ratio(num, den):
    if den == 0:
        return {'value': None, 'status': 'N/A', 'num': num, 'den': den}
    return {'value': num / den, 'status': 'ok', 'num': num, 'den': den}


def _iou(a0, a1, b0, b1):
    inter = max(0, min(a1, b1) - max(a0, b0))
    union = (a1 - a0) + (b1 - b0) - inter
    return inter / union if union > 0 else None


def _span(item):
    s, e = item.get('byteStart'), item.get('byteEnd')
    if type(s) is int and type(e) is int and 0 <= s < e:
        return s, e
    return None


def _sum(results, key, expected):
    if len(results) != expected or expected == 0:
        return dict(_UNKNOWN)
    values = [r.get(key) for r in results]
    if any(type(v) not in (int, float) or v < 0 for v in values):
        return dict(_UNKNOWN)
    return {'value': sum(values), 'status': 'ok'}


def score(gold_cases, results, known_ids=None):
    """Aggregate metrics over gold_cases. known_ids=None leaves hallucination unknown."""
    ids = [c['id'] for c in gold_cases]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate gold case id')
    by_id = {}
    for r in results:
        if r.get('caseId') not in ids:
            raise ValueError('Result for unknown case: %r' % (r.get('caseId'),))
        if r['caseId'] in by_id:
            raise ValueError('Duplicate result for case: %r' % r['caseId'])
        if r.get('status') not in _STATUSES:
            raise ValueError('Invalid status: %r' % (r.get('status'),))
        by_id[r['caseId']] = r
    known = None if known_ids is None else set(known_ids)

    t = dict(duplicates=0, unique=0, matched=0, required=0, wrong=0, halluc=0,
             approvable_missing=0, canon_changed=0, canon_unknown=0)
    role_req, role_hit = {}, {}
    exact = iou_n = 0
    iou_sum = 0.0
    undef_cases = undef_found = controls = alarms = unprocessed = 0
    seen = []

    for case in gold_cases:
        res = by_id.get(case['id'])
        if res is None:
            res = {'caseId': case['id'], 'status': 'unprocessed', 'candidates': []}
        else:
            seen.append(res)
        if res['status'] != 'ok':
            unprocessed += 1
        cands = res.get('candidates') or []
        required = case.get('required') or []
        forbidden = set(case.get('forbidden') or [])
        t['required'] += len(required)
        for req in required:
            role_req[req['role']] = role_req.get(req['role'], 0) + 1

        unique = {}
        for c in cands:
            k = (c['anchor'], c.get('role'))
            if k in unique:
                t['duplicates'] += 1
            else:
                unique[k] = c
        t['unique'] += len(unique)

        taken = set()
        for req in required:
            accepted = {req['id']} | set(req.get('alternatives') or [])
            hit = next((k for k in unique if k not in taken and k[0] in accepted
                        and k[1] == req['role']), None)
            if hit is None:
                continue
            taken.add(hit)
            t['matched'] += 1
            role_hit[req['role']] = role_hit.get(req['role'], 0) + 1
            sp, gs = _span(unique[hit]), _span(req)
            if sp and gs:
                iou_n += 1
                iou_sum += _iou(*sp, *gs)
                exact += sp == gs
        t['wrong'] += sum(1 for k in unique if k[0] in forbidden)

        if case.get('undefinedExpected'):
            undef_cases += 1
            undef_found += any(c.get('flaggedUndefined') for c in cands)
        if case.get('control'):
            controls += 1
            alarms += bool(cands)

        for c in cands:
            bad = [i for i in (c.get('refIds') or []) if known is not None and i not in known]
            t['halluc'] += len(bad)
            if bad and c.get('approvable'):
                t['approvable_missing'] += 1
        flag = res.get('canonicalChanged')
        if flag is True:
            t['canon_changed'] += 1
        elif flag is not False:
            t['canon_unknown'] += 1

    n = len(gold_cases)
    role_recall = _ratio(t['matched'], t['required'])
    metrics = {
        'precision': _ratio(t['matched'], t['unique']) if t['required'] else _ratio(0, 0),
        'recall': role_recall,
        'roleRecall': role_recall,
        'roleRecallByRole': {r: _ratio(role_hit.get(r, 0), c)
                             for r, c in sorted(role_req.items())},
        'spanExactMatches': exact,
        'spanMeanIoU': {'value': iou_sum / iou_n if iou_n else None,
                        'status': 'ok' if iou_n else 'N/A', 'n': iou_n},
        'undefinedDetection': _ratio(undef_found, undef_cases),
        'controlFalseAlarmRate': _ratio(alarms, controls),
        'wrongRelations': t['wrong'],
        'duplicates': t['duplicates'],
        'hallucinatedIds': None if known is None else t['halluc'],
        'unprocessedCases': unprocessed,
        'totalCases': n,
        'seconds': _sum(seen, 'seconds', n),
        'tokens': _sum(seen, 'tokens', n),
        'cost': _sum(seen, 'cost', n),
        'humanFixSeconds': _sum(seen, 'humanFixSeconds', n),
    }
    return {'metrics': metrics, 'gates': _gates(metrics, t, known, n)}


def _gates(metrics, t, known, n):
    if n == 0 or known is None:
        missing_id = 'unknown'
    else:
        missing_id = 'pass' if t['approvable_missing'] == 0 else 'fail'
    if n == 0:
        canonical = 'unknown'
    elif t['canon_changed']:
        canonical = 'fail'
    elif t['canon_unknown']:
        canonical = 'unknown'
    else:
        canonical = 'pass'
    v = metrics['roleRecall']['value']
    if v is None:
        research = 'unknown'
    elif v < RESEARCH_RECALL_TARGET:
        research = 'unmet'
    else:
        research = 'unknown' if metrics['unprocessedCases'] else 'met'
    return {
        'nonexistentIdApprovableZero': missing_id,
        'noUnauthorizedCanonicalChange': canonical,
        'researchRoleRecall90': research,
        'productReleaseCriterion': 'not_established',
    }



CAUSES = ('retrieval_missing', 'context_missing', 'generation_error',
          'validation_error', 'review_error', 'scheduler_loss')
UNKNOWN = 'unknown'


def classify_failure(causes):
    """Exactly one observed cause is accepted. The spec defines no priority among
    several causes, so none/multiple/unlisted causes are returned as unknown."""
    found = set(causes or ())
    if len(found) == 1:
        cause = next(iter(found))
        if cause in CAUSES:
            return cause
    return UNKNOWN


def pair_fixtures(fixtures):
    """Pair each fault fixture with its normal control by controlId.
    fixtures: dicts {id, kind: 'fault'|'control', controlId?}."""
    by_id = {f['id']: f for f in fixtures}
    pairs, unpaired = [], []
    used = set()
    for f in fixtures:
        if f.get('kind') != 'fault':
            continue
        ctl = by_id.get(f.get('controlId'))
        if ctl and ctl.get('kind') == 'control':
            pairs.append((f['id'], ctl['id']))
            used.add(ctl['id'])
        else:
            unpaired.append(f['id'])
    unpaired += [f['id'] for f in fixtures if f.get('kind') == 'control' and f['id'] not in used]
    return dict(pairs=pairs, unpaired=sorted(unpaired))


def compare_runs(before, after):
    """Compare two runs on the same gold. run: {goldDigest, cases:{caseId:{passed, falsePositives[]}}}.
    New false alarms and existing-case improvements are separate columns."""
    if not before.get('goldDigest') or before.get('goldDigest') != after.get('goldDigest'):
        return dict(status='incomparable', reason='goldDigest differs or missing',
                    newFalsePositives={}, improvements=[], regressions=[], unmatched=[])
    b, a = before.get('cases', {}), after.get('cases', {})
    new_fp, improved, regressed = {}, [], []
    for cid in sorted(set(b) & set(a)):
        added = sorted(set(a[cid].get('falsePositives', ())) - set(b[cid].get('falsePositives', ())))
        if added:
            new_fp[cid] = added
        if not b[cid].get('passed') and a[cid].get('passed'):
            improved.append(cid)
        elif b[cid].get('passed') and not a[cid].get('passed'):
            regressed.append(cid)
    return dict(status='compared', newFalsePositives=new_fp, improvements=improved,
                regressions=regressed, unmatched=sorted(set(b) ^ set(a)))


def check_gold_change(old, new, remeasured_digests=()):
    """A gold change needs a different version, a reason, and a re-measurement on the new digest."""
    problems = []
    if not new.get('version') or new.get('version') == old.get('version'):
        problems.append('new version required')
    if not str(new.get('reason', '')).strip():
        problems.append('reason required')
    if not new.get('digest') or new.get('digest') == old.get('digest'):
        problems.append('new digest required')
    if problems:
        return dict(status='rejected', problems=problems)
    if new['digest'] not in set(remeasured_digests):
        return dict(status='remeasure_required', problems=[])
    return dict(status='accepted', problems=[])


def build_run_manifest(runs):
    """Keep measured runs only. DEMO and unmeasured (no metrics) runs are excluded and counted."""
    kept, excluded = [], []
    for r in runs:
        if r.get('demo') or str(r.get('source', '')).upper() == 'DEMO':
            excluded.append(dict(id=r.get('id'), reason='demo'))
        elif r.get('metrics') is None:
            excluded.append(dict(id=r.get('id'), reason='not_measured'))
        else:
            kept.append(dict(id=r['id'], goldDigest=r.get('goldDigest'), metrics=r['metrics']))
    return dict(runs=kept, excluded=excluded)


def dump_manifest(manifest):
    return json.dumps(manifest, sort_keys=True, ensure_ascii=False)
