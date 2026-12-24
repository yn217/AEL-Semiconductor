"""STR-13 fixed sync FIFO measurement: joins pinned fixture cases with candidate runs.

Candidates come from a separate searcher run and are never approved here. The
fixture has no scope/kind, so both sides use the fixed values below; this is a
span-and-role comparison only. The fixture is not independently reviewed gold.
"""
from semantic_trace_metrics import score_case, summarize

EXCLUDED = {'F09'}
SCOPE, KIND = 'fixture', 'span'


def _span(profile, role, path, start, end):
    return dict(profileId=profile, role=role, artifact=path, scope=SCOPE, kind=KIND,
                byteStart=start, byteEnd=end)


def evaluate(fixture, runs, *, approximate=False):
    """runs: {caseId: dict(status, candidates=[dict(role, path, byteStart, byteEnd)])}."""
    profile = fixture['profile']
    cases, per_case, wrong_total = [], {}, 0
    for case in fixture['cases']:
        cid = case['id']
        if cid in EXCLUDED:
            per_case[cid] = dict(status='excluded', wrongCandidates=0)
            continue
        run = runs.get(cid)
        if run is None:
            cases.append(dict(status='unknown'))
            per_case[cid] = dict(status='unknown', wrongCandidates=0)
            continue
        status = run['status']
        gold = [[_span(profile, r['role'], r['span']['path'], r['span']['byteStart'], r['span']['byteEnd'])
                 for r in case['requiredRoles']]]
        cands = [_span(profile, c['role'], c['path'], c['byteStart'], c['byteEnd'])
                 for c in run.get('candidates', [])]
        wrong = sum(any(c['artifact'] == n['path'] and c['byteStart'] < n['byteEnd']
                        and n['byteStart'] < c['byteEnd'] for n in case['negativeFragments'])
                    for c in cands)
        wrong_total += wrong
        cases.append(dict(status=status, alternatives=gold, candidates=cands))
        entry = dict(status=status, wrongCandidates=wrong)
        if status == 'resolved':
            entry['score'] = score_case(gold, cands, approximate=approximate)
        per_case[cid] = entry
    return dict(cases=per_case, summary=summarize(cases, approximate=approximate),
                wrongCandidates=wrong_total, reviewState='candidate',
                goldStatus=fixture['status'], approved=False)
