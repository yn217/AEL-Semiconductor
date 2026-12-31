"""Source coverage ledger for exhaustive specification extraction (#597, SEC-002/003/004/011/012/015/026/027).

The harness, not the AI, decides what is processed. Every source element gets a stable Source ID; the work set is
the finite product Source ID x perspective. Nothing here calls an AI: results are submitted and validated.
Coverage is reported per axis with explicit denominators and is never merged into one percentage.
"""
import hashlib
import json
import math
import re

PERSPECTIVES = (
    'NORMAL', 'ABNORMAL', 'PROHIBITED', 'START_COND', 'END_COND', 'PERMIT_COND', 'INHIBIT_COND', 'EXCEPTION_COND',
    'STATE_DEF', 'STATE_TRANS', 'STATE_HOLD', 'UNREACHABLE', 'LATENCY', 'ORDER', 'TIMEOUT', 'CONCURRENT',
    'PRIORITY', 'EXCLUSIVE', 'ARBITRATION', 'BIT_WIDTH', 'MIN_MAX', 'BOUNDARY', 'OVERFLOW', 'RESET', 'INIT_VALUE',
    'RECOVERY', 'HANDSHAKE', 'BACKPRESSURE', 'ERROR_RESPONSE', 'CLOCK_CDC')
PERSPECTIVE_LIBRARY_VERSION = 1
STATUSES = ('PENDING', 'RUNNING', 'EXTRACTED', 'NO_REQUIREMENT', 'NOT_APPLICABLE', 'UNCERTAIN', 'PARTIAL',
            'CONFLICT', 'REVIEW_REQUIRED', 'REVIEWED')
SUBMITTABLE = ('EXTRACTED', 'NO_REQUIREMENT', 'NOT_APPLICABLE', 'UNCERTAIN', 'PARTIAL', 'CONFLICT')
DONE = ('EXTRACTED', 'NO_REQUIREMENT', 'NOT_APPLICABLE')        # processed; review is tracked separately
REVIEW_STATUSES = ('PENDING', 'REVIEWED')
CLASSIFICATIONS = ('EXPLICIT', 'INFERRED')


def estimate_tokens(text):
    return max(1, math.ceil(len(text) / 3))


def decompose(text, doc_id, revision):
    """Split into heading / paragraph / table / code elements. Every non-blank line lands in exactly one element."""
    if not isinstance(text, str) or not doc_id or not revision:
        raise ValueError('text, doc_id and revision are required')
    lines = text.split('\n')
    spans, i = [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        start, kind = i, 'paragraph'
        if line.startswith('```'):
            kind, i = 'code', i + 1
            while i < len(lines) and not lines[i].startswith('```'):
                i += 1
            i = min(i + 1, len(lines))
        elif re.match(r'#{1,6}\s', line):
            kind, i = 'heading', i + 1
        elif line.lstrip().startswith('|'):
            kind = 'table'
            while i < len(lines) and lines[i].lstrip().startswith('|'):
                i += 1
        else:
            i += 1
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(('```', '#')) \
                    and not lines[i].lstrip().startswith('|'):
                i += 1
        spans.append((kind, start, i))
    elements, seen = [], {}
    section = None
    for kind, start, end in spans:
        body = '\n'.join(lines[start:end])
        if kind == 'heading':
            section = body.lstrip('#').strip()
        digest = hashlib.sha256(f'{doc_id}\0{kind}\0{body}'.encode('utf-8')).hexdigest()[:10]
        ordinal = seen[digest] = seen.get(digest, 0) + 1          # identical text twice still gets distinct IDs
        sid = f'SRC-{digest}' + ('' if ordinal == 1 else f'-{ordinal}')
        elements.append(dict(sourceId=sid, kind=kind, text=body, lineStart=start + 1, lineEnd=end,
                             section=section, tokens=estimate_tokens(body)))
    covered = sum(e['lineEnd'] - e['lineStart'] + 1 for e in elements)
    nonblank = sum(1 for e in elements for ln in e['text'].split('\n') if ln.strip())
    if nonblank != sum(1 for ln in lines if ln.strip()) or covered < nonblank:
        raise AssertionError('decomposition lost source lines')
    return dict(docId=doc_id, revision=revision, elements=elements)


def new_ledger(documents, perspectives=PERSPECTIVES):
    """Create a ledger with one PENDING entry per (Source ID, perspective)."""
    if not documents or len(set(p for p in perspectives)) != len(perspectives) or not perspectives:
        raise ValueError('need documents and unique perspectives')
    sources, items = {}, {}
    for doc in documents:
        for el in doc['elements']:
            if el['sourceId'] in sources:
                raise ValueError('duplicate source id ' + el['sourceId'])
            sources[el['sourceId']] = dict(el, docId=doc['docId'], revision=doc['revision'], stale=False)
            for p in perspectives:
                items[f"{el['sourceId']}|{p}"] = dict(sourceId=el['sourceId'], perspective=p, status='PENDING',
                                                      review='PENDING', requirements=[], reason=None,
                                                      unprocessedRanges=[], unresolvedReferences=[], attempts=0)
    return dict(perspectiveVersion=PERSPECTIVE_LIBRARY_VERSION, perspectives=list(perspectives),
                sources=sources, items=items)


def _item(ledger, source_id, perspective):
    try:
        return ledger['items'][f'{source_id}|{perspective}']
    except KeyError:
        raise ValueError(f'unknown ledger entry {source_id} x {perspective}') from None


def claim(ledger, source_id, perspective):
    item = _item(ledger, source_id, perspective)
    if item['status'] not in ('PENDING', 'PARTIAL', 'UNCERTAIN') or ledger['sources'][source_id]['stale']:
        raise ValueError(f'cannot claim {item["status"]} entry')
    item['status'], item['attempts'] = 'RUNNING', item['attempts'] + 1


def release_interrupted(ledger):
    """Interrupted RUNNING entries return to the queue (resume); nothing is silently marked done."""
    n = 0
    for item in ledger['items'].values():
        if item['status'] == 'RUNNING':
            item['status'] = 'PENDING'
            n += 1
    return n


def submit_result(ledger, result):
    """Validate and record an AI result. Empty or unsupported output never counts as processed."""
    if not isinstance(result, dict):
        raise ValueError('result must be an object')
    sid, persp, status = result.get('source_id'), result.get('perspective'), result.get('status')
    item = _item(ledger, sid, persp)
    src = ledger['sources'][sid]
    if item['status'] != 'RUNNING':
        raise ValueError('entry was not claimed')
    if result.get('source_revision') != src['revision']:
        raise ValueError('source_revision mismatch')
    if status not in SUBMITTABLE:
        raise ValueError('invalid status ' + repr(status))
    reqs = result.get('requirements', [])
    if not isinstance(reqs, list):
        raise ValueError('requirements must be a list')
    for r in reqs:
        if not isinstance(r, dict) or not r.get('requirement_id') or r.get('classification') not in CLASSIFICATIONS \
                or not r.get('condition') or not r.get('expected_behavior'):
            raise ValueError('incomplete requirement')
        if not isinstance(r.get('source_quote'), str) or not r['source_quote'] or r['source_quote'] not in src['text']:
            raise ValueError('source_quote does not appear in the source element')
    if status == 'EXTRACTED' and not reqs:
        raise ValueError('EXTRACTED without requirements')
    if status in ('NO_REQUIREMENT', 'NOT_APPLICABLE') and (reqs or not result.get('reason')):
        raise ValueError(status + ' needs a reason and no requirements')
    ranges = result.get('unprocessed_ranges', [])
    refs = result.get('unresolved_references', [])
    if status == 'PARTIAL' and not ranges:
        raise ValueError('PARTIAL needs unprocessed_ranges')
    if status in DONE and ranges:
        raise ValueError('unprocessed ranges contradict a done status')
    if status == 'UNCERTAIN' and not result.get('reason'):
        raise ValueError('UNCERTAIN needs a reason')
    item.update(status=status, requirements=reqs, reason=result.get('reason'), unprocessedRanges=ranges,
                unresolvedReferences=refs, review='PENDING')
    return item


def mark_review(ledger, source_id, perspective, reviewed_by):
    """Review state is independent of processing state; only processed entries can be reviewed."""
    item = _item(ledger, source_id, perspective)
    if item['status'] not in DONE or not reviewed_by:
        raise ValueError('only processed entries can be reviewed, with a reviewer')
    item['review'], item['reviewedBy'] = 'REVIEWED', reviewed_by


def apply_revision(ledger, document):
    """Spec change: elements with new IDs are added PENDING; vanished or changed ones become stale (SEC-028)."""
    old = {sid for sid, s in ledger['sources'].items() if s['docId'] == document['docId'] and not s['stale']}
    new = {e['sourceId']: e for e in document['elements']}
    added = sorted(new.keys() - ledger['sources'].keys())
    for sid in old - new.keys():
        ledger['sources'][sid]['stale'] = True
    for sid, el in new.items():
        if sid not in ledger['sources']:
            ledger['sources'][sid] = dict(el, docId=document['docId'], revision=document['revision'], stale=False)
            for p in ledger['perspectives']:
                ledger['items'][f'{sid}|{p}'] = dict(sourceId=sid, perspective=p, status='PENDING', review='PENDING',
                                                     requirements=[], reason=None, unprocessedRanges=[],
                                                     unresolvedReferences=[], attempts=0)
        elif ledger['sources'][sid]['stale']:
            ledger['sources'][sid].update(stale=False, revision=document['revision'])
    return dict(added=added, stale=sorted(old - new.keys()))


def _active(ledger):
    return [i for i in ledger['items'].values() if not ledger['sources'][i['sourceId']]['stale']]


def plan_tasks(ledger, max_tokens=2000, max_sources=3):
    """Group open entries into bounded tasks: one perspective, 1..max_sources whole elements, never cut mid-element.
    An element larger than the budget gets its own task flagged oversize rather than being truncated."""
    if max_tokens < 1 or max_sources < 1:
        raise ValueError('invalid limits')
    tasks = []
    for p in ledger['perspectives']:
        current, used = [], 0
        for sid, src in ledger['sources'].items():
            item = ledger['items'].get(f'{sid}|{p}')
            if src['stale'] or item['status'] not in ('PENDING', 'PARTIAL', 'UNCERTAIN'):
                continue
            if current and (used + src['tokens'] > max_tokens or len(current) >= max_sources):
                tasks.append(dict(perspective=p, sourceIds=current, tokens=used, oversize=used > max_tokens))
                current, used = [], 0
            current.append(sid)
            used += src['tokens']
        if current:
            tasks.append(dict(perspective=p, sourceIds=current, tokens=used, oversize=used > max_tokens))
    return tasks


def coverage(ledger):
    """Per-axis coverage with explicit denominators. There is deliberately no combined figure."""
    items = _active(ledger)
    total = len(items)
    count = lambda pred: sum(1 for i in items if pred(i))
    done = count(lambda i: i['status'] in DONE)
    sources = [s for s in ledger['sources'].values() if not s['stale']]
    touched = {i['sourceId'] for i in items if i['status'] in DONE}
    fully = {s['sourceId'] for s in sources
             if all(ledger['items'][f"{s['sourceId']}|{p}"]['status'] in DONE for p in ledger['perspectives'])}
    by_status = {s: count(lambda i, s=s: i['status'] == s) for s in STATUSES}
    return dict(
        source=dict(numerator=len(fully), denominator=len(sources)),
        perspective=dict(numerator=done, denominator=total),
        review=dict(numerator=count(lambda i: i['status'] in DONE and i['review'] == 'REVIEWED'), denominator=done),
        sourcesTouched=len(touched), byStatus=by_status,
        unresolvedReferences=sorted({r for i in items for r in i['unresolvedReferences']}),
        note='source-processing coverage is not semantic completeness')


def closure(ledger):
    """Coverage Closure: closed only when nothing is open, unreviewed, uncertain, conflicting or has leftovers."""
    items = _active(ledger)
    remaining = {
        'unprocessed': [k for k, i in ledger['items'].items() if i in items and i['status'] in ('PENDING', 'RUNNING')],
        'partial': [k for k, i in ledger['items'].items() if i in items and i['status'] == 'PARTIAL'],
        'uncertain': [k for k, i in ledger['items'].items() if i in items and i['status'] == 'UNCERTAIN'],
        'conflict': [k for k, i in ledger['items'].items() if i in items and i['status'] == 'CONFLICT'],
        'unreviewed': [k for k, i in ledger['items'].items() if i in items and i['status'] in DONE and i['review'] != 'REVIEWED'],
        'unresolvedReferences': sorted({r for i in items for r in i['unresolvedReferences']}),
    }
    return dict(closed=not any(remaining.values()), remaining=remaining)


def simulate(pages=500, tokens_per_page=800, main_tokens=2000, passes=3):
    """SEC-036 sizing estimate; excludes related context, retries, outputs, figures and cross-section analysis."""
    if pages not in range(50, 2001, 50) or tokens_per_page not in range(200, 2001, 100) \
            or main_tokens not in (1000, 2000, 4000) or passes not in (2, 3, 5):
        raise ValueError('parameter outside the specified range')
    source = pages * tokens_per_page
    tasks = math.ceil(source / main_tokens)
    return dict(sourceTokens=source, tasks=tasks, aiCalls=tasks * passes, totalSourceTokens=source * passes)


def save(ledger, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(ledger, f, ensure_ascii=False, sort_keys=True)


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)
