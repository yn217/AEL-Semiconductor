"""STR-13 pipeline: requirement atoms -> candidate runs -> pending/approved traces -> change impact.

Everything produced here is a candidate. A trace becomes approved only through
approve() by a human actor, and a changed fragment digest makes it stale with the
old approval dropped (no inheritance). The semantic IR queries (which symbols and
access mode realise each role) are supplied by the caller; this module does not
derive them from specification text. Matching a moved fragment to its new
position is not implemented (no ratified rule), so any move reads as stale.
"""
from hashlib import sha256
import json
from collections import Counter, defaultdict

from semantic_fixture_eval import evaluate

HUMAN_ACTORS = ('human',)
STATES = ('pending', 'approved', 'rejected', 'stale')
MODES = ('write', 'read', 'control')


class TraceError(Exception):
    def __init__(self, code, message=''):
        super().__init__(code + (': ' + message if message else ''))
        self.code = code


def digest(data):
    return sha256(data).hexdigest()


def trace_id(case_id, role, path, start, end):
    # A byte range is only unique within its source file. Include the path
    # and structured fields so separate candidates cannot overwrite each other.
    identity = json.dumps([case_id, role, path, start, end], ensure_ascii=False, separators=(',', ':'))
    return 'STR-' + digest(identity.encode('utf8'))


def run_searches(ir, search, *, path):
    """ir: [dict(caseId, role, symbols, mode)]. search(symbols, mode) -> RtlCandidateIndex.search result.

    Returns runs for semantic_fixture_eval.evaluate. A case with no candidates is
    'unknown'; a truncated search stays 'truncated'; neither counts as resolved.
    """
    seen = set()
    runs = {}
    for query in ir:
        if (not isinstance(query.get('caseId'), str) or not query['caseId']
                or not isinstance(query.get('role'), str) or not query['role']
                or query.get('mode') not in MODES or not isinstance(query.get('symbols'), (list, tuple))
                or not 1 <= len(query['symbols']) <= 32
                or any(not isinstance(s, str) or not s or len(s) > 256 for s in query['symbols'])):
            raise TraceError('INVALID_IR_QUERY', str(query))
        symbols = tuple(sorted(set(query['symbols'])))
        key = (query['caseId'], query['role'], symbols, query['mode'])
        if key in seen:
            raise TraceError('DUPLICATE_IR_QUERY', str(key))
        seen.add(key)
        result = search(list(symbols), query['mode'])
        run = runs.setdefault(query['caseId'], dict(status='unknown', candidates=[]))
        if not result['candidates']:
            run.setdefault('missingRoles', []).append(query['role'])
        for c in result['candidates']:
            run['candidates'].append(dict(role=query['role'], path=path,
                                          byteStart=c['byteStart'], byteEnd=c['byteEnd']))
        if result.get('truncated'):
            run['truncated'] = True
    for run in runs.values():
        if run.pop('truncated', False):
            run['status'] = 'truncated'
        elif run['candidates'] and not run.get('missingRoles'):
            run['status'] = 'resolved'
    return runs


def build_traces(runs, sources):
    """One pending trace per candidate. sources: {path: bytes} at the analysed revision."""
    traces = {}
    for case_id, run in runs.items():
        for c in run.get('candidates', []):
            data = sources.get(c['path'])
            a, b = c['byteStart'], c['byteEnd']
            if (data is None or type(a) is not int or type(b) is not int or not 0 <= a < b <= len(data)):
                raise TraceError('SPAN_OUT_OF_SOURCE', '%s:%s-%s' % (c['path'], a, b))
            tid = trace_id(case_id, c['role'], c['path'], a, b)
            traces[tid] = dict(traceId=tid, caseId=case_id, role=c['role'], path=c['path'],
                               byteStart=a, byteEnd=b, fragmentDigest=digest(data[a:b]),
                               state='pending', approval=None, origin='candidate_search')
    return traces


def approve(traces, trace_id, actor, sources):
    """Only a human may approve, and only against the current fragment digest."""
    trace = traces.get(trace_id)
    if trace is None:
        raise TraceError('UNKNOWN_TRACE', str(trace_id))
    if actor not in HUMAN_ACTORS:
        raise TraceError('APPROVAL_REQUIRES_HUMAN', str(actor))
    if trace['state'] != 'pending':
        raise TraceError('NOT_PENDING', trace['state'])
    data = sources.get(trace['path'])
    if (data is None or trace['byteEnd'] > len(data)
            or digest(data[trace['byteStart']:trace['byteEnd']]) != trace['fragmentDigest']):
        raise TraceError('FRAGMENT_CHANGED', trace_id)
    traces[trace_id] = dict(trace, state='approved',
                            approval=dict(by=actor, fragmentDigest=trace['fragmentDigest']))
    return traces[trace_id]


def reject(traces, trace_id, actor):
    if actor not in HUMAN_ACTORS:
        raise TraceError('APPROVAL_REQUIRES_HUMAN', str(actor))
    trace = traces.get(trace_id)
    if trace is None:
        raise TraceError('UNKNOWN_TRACE', str(trace_id))
    if trace['state'] != 'pending':
        raise TraceError('NOT_PENDING', trace['state'])
    traces[trace_id] = dict(trace, state='rejected')
    return traces[trace_id]


def apply_change(traces, new_sources):
    """Mark every non-rejected trace stale whose fragment digest no longer matches; return the stale IDs."""
    stale = []
    for tid, trace in list(traces.items()):
        if trace['state'] in ('rejected', 'stale'):
            continue
        data = new_sources.get(trace['path'])
        if (data is None or trace['byteEnd'] > len(data)
                or digest(data[trace['byteStart']:trace['byteEnd']]) != trace['fragmentDigest']):
            traces[tid] = dict(trace, state='stale', approval=None)
            stale.append(tid)
    return stale


def canonical(traces):
    """Only human-approved, non-stale traces are canonical."""
    return {tid: t for tid, t in traces.items() if _approved(t)}


def _approved(trace):
    approval = trace.get('approval')
    return (trace.get('state') == 'approved' and isinstance(approval, dict)
            and approval.get('by') in HUMAN_ACTORS and bool(trace.get('fragmentDigest'))
            and approval.get('fragmentDigest') == trace['fragmentDigest'])


def classify_atoms(ir, traces):
    """Per caseId: approved when every required role has an approved trace; partial when only some do.

    Required roles are the roles listed in ir. Without approval: stale, then ambiguous (several
    live traces for one role), then candidate_only; a case with no live trace is unrelated.
    """
    required = {}
    for query in ir:
        required.setdefault(query['caseId'], set()).add(query['role'])
    by_case = defaultdict(list)
    for trace in traces.values():
        if trace['state'] != 'rejected':
            by_case[trace['caseId']].append(trace)
    result = {}
    for case_id, roles in required.items():
        live = by_case.get(case_id, ())
        approved = {t['role'] for t in live if _approved(t)}
        counts = Counter(t['role'] for t in live)
        if approved:
            result[case_id] = 'approved' if roles <= approved else 'partial'
        elif any(t['state'] == 'stale' for t in live):
            result[case_id] = 'stale'
        elif any(counts[r] > 1 for r in roles):
            result[case_id] = 'ambiguous'
        elif live:
            result[case_id] = 'candidate_only'
        else:
            result[case_id] = 'unrelated'
    return result


def measure(fixture, runs, traces, *, approximate=False):
    result = evaluate(fixture, runs, approximate=approximate)
    counts = {s: 0 for s in STATES}
    for t in traces.values():
        counts[t['state']] += 1
    result['traceStates'] = counts
    result['canonicalCount'] = len(canonical(traces))
    return result
