"""AI quality regression rules (docs/88 7.3). Pure functions; no I/O, no approval."""
import json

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
