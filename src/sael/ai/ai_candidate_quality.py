"""REM-045 / docs/88 7.2: score AI candidates against an independent gold set.

Case: id, status ('ok' | 'not_run' | 'failed'), required [key], forbidden [key],
control (bool), candidates [{key, provenance: {anchorExists, digestMatch}}].
Candidates failing provenance are tallied separately and never count as hits
or as false positives. Cases that did not run are undetermined, never PASS.
"""

REQUIRED_PROV = ('anchorExists', 'digestMatch')


def _ratio(n, d):
    return None if d == 0 else n / d


def _provenance_ok(cand):
    prov = cand.get('provenance')
    return isinstance(prov, dict) and all(prov.get(k) is True for k in REQUIRED_PROV)


def score_case(case):
    required, forbidden = set(case.get('required', [])), set(case.get('forbidden', []))
    status = case.get('status')
    if status != 'ok':
        return dict(id=case['id'], status='undetermined', reason=status or 'missing_status',
                    missed=len(required), remaining=sorted(required))
    hits, false_pos, prov_fail, dupes, seen = set(), [], [], 0, set()
    for cand in case.get('candidates', []):
        key = cand['key']
        if not _provenance_ok(cand):
            prov_fail.append(key)
            continue
        if key in seen:
            dupes += 1
            continue
        seen.add(key)
        if key in required:
            hits.add(key)
        else:
            false_pos.append(key)
    return dict(id=case['id'], status='scored', hits=len(hits), required=len(required),
                missed=len(required - hits), missedKeys=sorted(required - hits),
                falsePositives=len(false_pos), falsePositiveKeys=false_pos,
                forbiddenHits=len(seen & forbidden), duplicates=dupes,
                provenanceFailures=len(prov_fail), provenanceFailureKeys=prov_fail,
                control=bool(case.get('control')),
                controlFalseAlarm=bool(case.get('control')) and bool(false_pos))


def summarize(cases):
    rows = [score_case(c) for c in cases]
    scored = [r for r in rows if r['status'] == 'scored']
    undet = [r for r in rows if r['status'] == 'undetermined']
    hits = sum(r['hits'] for r in scored)
    required = sum(r['required'] for r in scored)
    fp = sum(r['falsePositives'] for r in scored)
    controls = [r for r in scored if r['control']]
    return dict(
        cases=rows,
        precision=_ratio(hits, hits + fp),
        recall=_ratio(hits, required),
        recallCountingUndetermined=_ratio(hits, required + sum(r['missed'] for r in undet)),
        misses=sum(r['missed'] for r in scored),
        falsePositives=fp,
        forbiddenHits=sum(r['forbiddenHits'] for r in scored),
        duplicates=sum(r['duplicates'] for r in scored),
        provenanceFailures=sum(r['provenanceFailures'] for r in scored),
        undetermined=len(undet),
        controlFalseAlarmRate=_ratio(sum(r['controlFalseAlarm'] for r in controls), len(controls)),
        total=len(rows))
