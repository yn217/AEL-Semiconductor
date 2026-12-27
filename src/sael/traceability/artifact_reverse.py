"""Paged target-first requirement lookup for one immutable browse snapshot."""
from collections import defaultdict, OrderedDict
from concurrent.futures import Future


def _index(records, anchors):
    incoming, sources, coverage = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in records.values():
        if row.get('kind') == 'Trace':
            incoming[row['to']['id']].append(row)
        elif row.get('kind') == 'Requirement':
            for aid in row.get('sourceAnchors', ()):
                anchor = anchors.get(aid)
                if anchor:
                    sources[anchor['artifact']].append((row['id'], aid))
        elif row.get('kind') == 'EvidenceRun':
            for measurement in row.get('coverageMeasurements', ()):
                coverage[measurement['artifactId']].append((row, measurement))
    return incoming, sources, coverage


def reverse_target_page(index, target, start=0, size=20):
    if not 0 <= start <= 10**9 or not 1 <= size <= 100:
        raise ValueError('Invalid reverse target page')
    record = index.records.get(target)
    if not record or record.get('kind') not in ('Artifact', 'VerificationPattern', 'EvidenceRun'):
        raise KeyError(target)
    # Build the reverse index once per snapshot, sharing concurrent readers.
    with index.impact_lock:
        future = getattr(index, '_artifact_reverse_future', None)
        builder = future is None
        if builder:
            future = index._artifact_reverse_future = Future()
    if builder:
        try:
            future.set_result(_index(index.records, index.anchors))
        except BaseException as exc:
            with index.impact_lock:
                index._artifact_reverse_future = None
                future.set_exception(exc)
            raise
    incoming, sources, coverage = future.result()
    def requirements_for(pattern):
        return [t for t in incoming.get(pattern, ()) if t['relation'] == 'verified_by'
                and index.records.get(t['from']['id'], {}).get('kind') == 'Requirement']
    rows = {}
    def add(req, via, relation, state, version_matches=True):
        if index.records.get(req, {}).get('kind') == 'Requirement':
            rows[req, via, relation] = dict(requirement=req, via=via, relation=relation,
                state=state, versionMatches=version_matches)
    if record['kind'] == 'Artifact':
        for req, anchor in sources.get(target, ()):
            add(req, anchor, 'source', 'source')
    for trace in incoming.get(target, ()):
        src, rel = trace['from']['id'], trace['relation']
        state = trace['reviewState']
        if rel in ('implemented_by', 'verified_by'):
            add(src, trace['id'], rel, state)
        elif rel in ('observed_by', 'realized_by', 'evidenced_by'):
            for verifier in requirements_for(src):
                # Preserve the least trusted link in the chain.
                states = (state, verifier['reviewState'])
                combined = next((s for s in ('rejected', 'stale', 'proposed') if s in states), 'approved')
                add(verifier['from']['id'], trace['id'] + '/' + verifier['id'], rel, combined)
    if record['kind'] == 'EvidenceRun':
        for result in record.get('results', ()):
            for verifier in requirements_for(result['patternId']):
                add(verifier['from']['id'], result['patternId'] + '/' + result['checkpointId'],
                    'result', verifier['reviewState'])
    for run, measurement in coverage.get(target, ()):
        add(measurement['requirementId'], run['id'], 'coverage', 'recorded',
            record.get('contentHash') == measurement.get('contentHash'))
    ordered = [rows[key] for key in sorted(rows)]
    return dict(target=target, revision=record.get('revision'), contentHash=record.get('contentHash'),
                total=len(ordered), requirementCount=len({row['requirement'] for row in ordered}),
                start=start, items=ordered[start:start + size])
