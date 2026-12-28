"""Paged target-first requirement lookup for one immutable browse snapshot."""
from collections import defaultdict, OrderedDict
from concurrent.futures import Future


def _combined_review_state(*states):
    """A chain is approved only when every constituent link is approved."""
    return next((s for s in ('rejected', 'stale', 'deferred', 'reproposed', 'proposed') if s in states),
                'approved' if all(s == 'approved' for s in states) else 'unknown')


def _index(records, anchors):
    incoming, sources, coverage = defaultdict(list), defaultdict(list), defaultdict(list)
    outgoing, results, requirement_coverage = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in records.values():
        if row.get('kind') == 'Trace':
            incoming[row['to']['id']].append(row)
            outgoing[row['from']['id']].append(row)
        elif row.get('kind') == 'Requirement':
            for aid in row.get('sourceAnchors', ()):
                anchor = anchors.get(aid)
                if anchor:
                    sources[anchor['artifact']].append((row['id'], aid))
        elif row.get('kind') == 'EvidenceRun':
            for result in row.get('results', ()):
                results[result['patternId']].append((row, result))
            for measurement in row.get('coverageMeasurements', ()):
                coverage[measurement['artifactId']].append((row, measurement))
                requirement_coverage[measurement['requirementId']].append((row, measurement))
    return incoming, sources, coverage, outgoing, results, requirement_coverage


def _get_index(index):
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
    return future.result()


def _trace_page(index, key, start, size, build):
    """Reuse a bounded sorted result across pages of the same immutable snapshot."""
    if type(start) is not int or type(size) is not int or not 0 <= start <= 10**9 or not 1 <= size <= 100:
        raise ValueError('Invalid trace target page')
    with index.impact_lock:
        cache = getattr(index, '_trace_page_cache', None)
        if cache is None:
            cache = index._trace_page_cache = OrderedDict()
            index._trace_page_builds = {}
        if key in cache:
            cache.move_to_end(key)
            result = cache[key]
            future, owner = None, False
        else:
            future = index._trace_page_builds.get(key)
            owner = future is None
            if owner:
                future = index._trace_page_builds[key] = Future()
    if future is not None:
        if owner:
            try:
                result = build()
            except BaseException as exc:
                with index.impact_lock:
                    index._trace_page_builds.pop(key, None)
                    future.set_exception(exc)
                raise
            with index.impact_lock:
                if len(result['items']) <= 20000:
                    cache[key] = result
                    while len(cache) > 2:
                        cache.popitem(last=False)
                index._trace_page_builds.pop(key, None)
                future.set_result(result)
        else:
            result = future.result()
    return dict(result, start=start, items=result['items'][start:start + size])


def reverse_target_page(index, target, start=0, size=20):
    return _trace_page(index, ('reverse', target), start, size, lambda: _build_reverse_target(index, target))


def _build_reverse_target(index, target):
    record = index.records.get(target)
    if not record or record.get('kind') not in ('Artifact', 'VerificationPattern', 'EvidenceRun'):
        raise KeyError(target)
    incoming, sources, coverage, _, _, _ = _get_index(index)
    def requirements_for(pattern):
        return [t for t in incoming.get(pattern, ()) if t['relation'] == 'verified_by'
                and index.records.get(t['from']['id'], {}).get('kind') == 'Requirement']
    rows = {}
    def add(req, via, relation, state, version_matches=True, role=None, rationale=None):
        if index.records.get(req, {}).get('kind') == 'Requirement':
            rows[req, via, relation] = dict(requirement=req, via=via, relation=relation,
                state=state, versionMatches=version_matches, role=role, rationale=rationale)
    def target_roles(trace):
        roles = set()
        for ref in trace.get('anchors', ()):
            aid = ref.get('anchorId') if isinstance(ref, dict) else ref
            anchor = index.anchors.get(aid, {})
            if isinstance(ref, dict) and anchor.get('artifact') == target and ref.get('role'):
                roles.add(ref['role'])
        return ', '.join(sorted(roles)) or None
    if record['kind'] == 'Artifact':
        for req, anchor in sources.get(target, ()):
            add(req, anchor, 'source', 'source')
    for trace in incoming.get(target, ()):
        src, rel = trace['from']['id'], trace['relation']
        state = trace['reviewState']
        if rel in ('implemented_by', 'verified_by'):
            add(src, trace['id'], rel, state, role=target_roles(trace), rationale=trace.get('rationale'))
        elif rel in ('observed_by', 'realized_by', 'evidenced_by'):
            for verifier in requirements_for(src):
                # Preserve the least trusted link in the chain.
                states = (state, verifier['reviewState'])
                combined = _combined_review_state(*states)
                add(verifier['from']['id'], trace['id'] + '/' + verifier['id'], rel, combined,
                    role=target_roles(trace), rationale=trace.get('rationale'))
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
                items=ordered)


def forward_target_page(index, requirement, start=0, size=20):
    """List each linked range and recorded result without collapsing its provenance."""
    return _trace_page(index, ('forward', requirement), start, size, lambda: _build_forward_target(index, requirement))


def _build_forward_target(index, requirement):
    req = index.records.get(requirement)
    if not req or req.get('kind') != 'Requirement':
        raise KeyError(requirement)
    _, _, _, outgoing, results, coverage = _get_index(index)
    rows = {}
    def add(target, category, via, state, anchor_id=None, rationale=None, result=None, version_matches=True, role=None):
        record = index.records.get(target, {})
        anchor = index.anchors.get(anchor_id, {}) if anchor_id else {}
        key = (category, target, via, anchor_id or '')
        rows[key] = dict(target=target, category=category, via=via, state=state,
            revision=record.get('revision'), contentHash=record.get('contentHash'),
            anchor=anchor_id, span=anchor.get('snapshot', {}).get('span'),
            anchorValid=anchor.get('valid') if anchor_id else None, role=role, rationale=rationale,
            result=result, versionMatches=version_matches)
    def artifact(target, via, state, anchors, rationale=None):
        record = index.records.get(target, {})
        category = record.get('artifactKind') or ('pattern' if record.get('kind') == 'VerificationPattern' else 'unknown')
        for anchor in anchors or [None]:
            aid = anchor.get('anchorId') if isinstance(anchor, dict) else anchor
            role = anchor.get('role') if isinstance(anchor, dict) else None
            add(target, category, via, state, aid, rationale, role=role)
    for aid in req.get('sourceAnchors', ()):
        anchor = index.anchors.get(aid)
        if anchor:
            artifact(anchor['artifact'], 'sourceAnchors', 'source', [aid])
    for trace in outgoing.get(requirement, ()):
        if trace['relation'] not in ('implemented_by', 'verified_by'):
            continue
        target, state = trace['to']['id'], trace['reviewState']
        refs = trace.get('anchors', ())
        artifact(target, trace['id'], state, refs, trace.get('rationale'))
        if index.records.get(target, {}).get('kind') != 'VerificationPattern' or trace['relation'] != 'verified_by':
            continue
        def combined(other):
            return _combined_review_state(state, other)
        for check in outgoing.get(target, ()):
            if check['relation'] in ('observed_by', 'realized_by'):
                artifact(check['to']['id'], trace['id'] + '/' + check['id'], combined(check['reviewState']),
                         check.get('anchors', ()), check.get('rationale'))
            elif check['relation'] == 'evidenced_by':
                run = index.records.get(check['to']['id'], {})
                add(check['to']['id'], 'result', trace['id'] + '/' + check['id'], combined(check['reviewState']),
                    rationale=check.get('rationale'), result={'freshness': run.get('freshness', 'unknown')})
        for run, result in results.get(target, ()):
            add(run['id'], 'result', trace['id'] + '/' + target + '/' + result['checkpointId'], state,
                result=dict(status=result.get('status'), freshness=run.get('freshness', 'unknown'),
                            checkpoint=result['checkpointId']))
    for run, measurement in coverage.get(requirement, ()):
        target = measurement['artifactId']
        add(target, 'coverage', run['id'] + '/' + measurement['id'], 'recorded',
            result=dict(covered=measurement.get('covered'), total=measurement.get('total'),
                        metric=measurement.get('metric'), freshness=run.get('freshness', 'unknown')),
            version_matches=index.records.get(target, {}).get('contentHash') == measurement.get('contentHash'))
    ordered = [rows[key] for key in sorted(rows)]
    return dict(requirement=requirement, total=len(ordered),
                targetCount=len({row['target'] for row in ordered}), items=ordered)
