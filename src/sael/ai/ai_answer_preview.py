"""Validate a manually supplied AI answer against the current local snapshot.

This preview never creates a Review, writes source files, or runs a provider.
"""
from hashlib import sha256
import json
import reviews


def selected_targets(model, requirement, refs):
    """Resolve direct traces and explicitly selected children of selected patterns."""
    if len(set(refs)) != len(refs):
        raise ValueError('Duplicate trace reference')
    anchors, patterns = set(), []
    references = 0
    def add_anchor(anchor_id):
        nonlocal references
        references += 1
        if references > 4096:
            raise ValueError('Too many anchor references')
        anchors.add(anchor_id)
        if len(anchors) > 40:
            raise ValueError('Too many source anchors')
    for anchor_id in requirement.get('sourceAnchors', ()):
        add_anchor(anchor_id)
    traces = []
    for ref in refs:
        trace = model.records.get(ref)
        if (not trace or trace['kind'] != 'Trace'
                or model.profile not in trace['scope'] or ref not in model.valid_traces
                or reviews.describe(model, trace)['reviewState'] not in ('approved', 'proposed')):
            raise ValueError('Trace is outside the selected requirement')
        traces.append(trace)
        target = model.records.get(trace['to']['id'])
        if (trace['from']['id'] == requirement['id'] and trace['relation'] == 'verified_by'
                and target and target['kind'] == 'VerificationPattern'):
            patterns.append(dict(traceId=ref, reviewState=reviews.describe(model, trace)['reviewState'],
                                 pattern=target))
    pattern_ids = {p['pattern']['id'] for p in patterns}
    for trace in traces:
        direct = trace['from']['id'] == requirement['id'] and trace['relation'] in ('implemented_by', 'verified_by')
        support = trace['from']['id'] in pattern_ids and trace['relation'] in ('realized_by', 'observed_by')
        if not direct and not support:
            raise ValueError('Trace is outside the selected requirement')
        for ref in trace['anchors']:
            add_anchor(ref['anchorId'])
    return anchors, patterns


def question_bundle(model, request):
    """Build a bounded local export from registered source anchors only."""
    if not isinstance(request, dict) or set(request) != {'snapshotId', 'profileId', 'requirementId', 'targetRefs', 'question'}:
        raise ValueError('Invalid question fields')
    if request['snapshotId'] != model.snapshot_id or request['profileId'] != model.profile:
        raise ValueError('Question snapshot or profile differs')
    if (not isinstance(request['requirementId'], str) or not isinstance(request['question'], str)
            or not 0 < len(request['question'].strip()) <= 4000
            or not isinstance(request['targetRefs'], list) or len(request['targetRefs']) > 20
            or not all(isinstance(x, str) and len(x) <= 128 for x in request['targetRefs'])):
        raise ValueError('Invalid question scope')
    req = model.records.get(request['requirementId'])
    if not req or req['kind'] != 'Requirement' or model.profile not in req['applicability']['profiles']:
        raise ValueError('Unknown requirement')
    anchors, patterns = selected_targets(model, req, request['targetRefs'])
    if len(json.dumps(patterns, ensure_ascii=False).encode('utf8')) > 65536:
        raise ValueError('Selected verification patterns exceed the export limit')
    citations, unavailable = [], []
    for anchor_id in sorted(anchors):
        if anchor_id not in model.resolved:
            unavailable.append(dict(anchorId=anchor_id, reason='unresolved'))
            continue
        anchor = model.records.get(anchor_id)
        span = model.anchor_spans.get(anchor_id)
        source = model.sources.get(anchor['artifact']) if anchor else None
        if not span or source is None:
            unavailable.append(dict(anchorId=anchor_id, reason='source_unavailable'))
            continue
        try:
            quote = source.range_text(span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
        except ValueError:
            unavailable.append(dict(anchorId=anchor_id, reason='range_unavailable'))
            continue
        status, _ = _citation_status(model, dict(anchorId=anchor_id, quote=quote), anchors)
        if status != 'exact_match':
            unavailable.append(dict(anchorId=anchor_id, reason=status))
            continue
        citations.append(dict(anchorId=anchor_id, artifactId=anchor['artifact'], span=span, quote=quote,
                              sourceHash=source.hash, anchorDigest=answer_digest(anchor)))
    source_digests = [dict(anchorId=c['anchorId'], sha256=sha256(c['quote'].encode('utf8')).hexdigest())
                      for c in citations]
    bundle = dict(request, citations=citations, unavailableAnchors=unavailable, verificationPatterns=patterns,
                  sourceDigests=source_digests, provenance='local source anchors; review before sharing')
    bundle['inputBundleDigest'] = answer_digest(bundle)
    return bundle


def answer_digest(answer):
    return sha256(json.dumps(answer, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def preview_answer(model, answer, *, question_request=None):
    fields = {'snapshotId', 'profileId', 'requirementId', 'targetRefs', 'modelLabel',
              'verdict', 'summary', 'findings', 'limitations'}
    if not isinstance(answer, dict) or not fields <= set(answer) or set(answer) - fields - {'counterevidence'}:
        raise ValueError('Invalid answer fields')
    if answer['snapshotId'] != model.snapshot_id or answer['profileId'] != model.profile:
        raise ValueError('Answer snapshot or profile differs')
    def text(value, limit):
        return isinstance(value, str) and 0 < len(value.strip()) <= limit
    if (not text(answer['requirementId'], 128) or not text(answer['modelLabel'], 128)
            or not text(answer['summary'], 4000)
            or answer['verdict'] not in ('supported', 'contradicted', 'insufficient')
            or not isinstance(answer['targetRefs'], list) or len(answer['targetRefs']) > 20
            or not isinstance(answer['findings'], list) or len(answer['findings']) > 50
            or not isinstance(answer['limitations'], list) or len(answer['limitations']) > 20
            or not all(text(x, 1000) for x in answer['limitations'])):
        raise ValueError('Invalid answer content')
    req = model.records.get(answer['requirementId'])
    if not req or req['kind'] != 'Requirement' or model.profile not in req['applicability']['profiles']:
        raise ValueError('Unknown requirement')
    if not all(text(ref, 128) for ref in answer['targetRefs']):
        raise ValueError('Invalid trace reference')
    allowed, _ = selected_targets(model, req, answer['targetRefs'])
    counter = answer.get('counterevidence', [])
    if not isinstance(counter, list) or len(counter) > 50:
        raise ValueError('Invalid counterevidence')
    checked_counter = []
    for item in counter:
        if not isinstance(item, dict) or set(item) != {'anchorId', 'quote'}:
            raise ValueError('Invalid counterevidence citation')
        status, span = _citation_status(model, item, allowed)
        if status != 'exact_match':
            raise ValueError('Counterevidence citation: ' + status)
        anchor = model.records[item['anchorId']]
        checked_counter.append(dict(item, artifactId=anchor['artifact'], span=span, quoteCheck=status))
    findings, seen = [], set()
    for item in answer['findings']:
        if (not isinstance(item, dict) or set(item) != {'anchorId', 'quote', 'category', 'severity', 'issue', 'impact'}
                or not text(item['anchorId'], 128) or item['anchorId'] not in allowed
                or not text(item['quote'], 4000) or not text(item['category'], 128)
                or item['severity'] not in ('low', 'medium', 'high')
                or not text(item['issue'], 2000) or not text(item['impact'], 2000)):
            raise ValueError('Invalid or out-of-scope finding')
        anchor_id = item['anchorId']
        if anchor_id in seen or anchor_id not in model.resolved:
            raise ValueError('Duplicate or unresolved anchor')
        seen.add(anchor_id)
        status, span = _citation_status(model, item, allowed)
        if status != 'exact_match':
            raise ValueError('Finding citation: ' + status)
        anchor = model.records[anchor_id]
        findings.append(dict(item, artifactId=anchor['artifact'], span=span))
    # This identifies the selected local source scope, independently of answer
    # content. It does not attest to the actual prompt or provider independence.
    scope_digest = answer_digest(dict(snapshotId=model.snapshot_id, profileId=model.profile,
        requirementId=req['id'], targetRefs=sorted(answer['targetRefs']),
        anchors=[dict(id=a, record=model.records.get(a),
                      sourceHash=model.sources[model.records[a]['artifact']].hash
                      if a in model.resolved and model.records.get(a, {}).get('artifact') in model.sources else None)
                 for a in sorted(allowed)]))
    bundle_digest = None
    if question_request is not None:
        if any(question_request.get(k) != answer[k] for k in ('snapshotId', 'profileId', 'requirementId', 'targetRefs')):
            raise ValueError('Question and answer scope differ')
        bundle_digest = question_bundle(model, question_request)['inputBundleDigest']
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, requirementId=req['id'],
                targetRefs=answer['targetRefs'],
                targetId=', '.join(sorted(answer['targetRefs'])) or req['id'], inputDigest=bundle_digest or scope_digest,
                inputBundleDigest=bundle_digest, answerDigest=answer_digest(answer),
                inputBasis='question_bundle' if bundle_digest else 'source_scope_only',
                semanticSupport='not_evaluated', truthAssured=False, approved=False,
                sourceScopeDigest=scope_digest, targetScopeOnly=True,
                modelId=answer['modelLabel'] + '（自己申告）', verdict=answer['verdict'], summary=answer['summary'],
                findings=findings, counterevidence=checked_counter, limitations=answer['limitations'], status='candidate_review')


CITATION_NOTE = 'Exact quote match shows source identity only; it does not establish truth, semantic support, or approval.'


def _citation_status(model, item, allowed):
    if not isinstance(item, dict) or not isinstance(item.get('anchorId'), str) or not isinstance(item.get('quote'), str):
        return 'malformed', None
    anchor_id = item['anchorId']
    anchor = model.records.get(anchor_id)
    if anchor is None or anchor_id not in model.resolved:
        return 'invalid_reference', None
    if anchor_id not in allowed:
        return 'out_of_scope', None
    span = model.anchor_spans.get(anchor_id)
    source = model.sources.get(anchor['artifact'])
    if not span or source is None:
        return 'source_unavailable', None
    artifact = model.records.get(anchor['artifact'], {})
    accepted_hashes = {source.hash, source.lf_hash}
    if (artifact.get('contentHash') not in accepted_hashes or
            anchor.get('snapshot', {}).get('contentHash') not in accepted_hashes):
        return 'source_digest_mismatch', None
    try:
        actual = source.range_text(span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
    except ValueError:
        return 'source_unavailable', None
    return ('exact_match' if item['quote'] == actual else 'quote_mismatch'), span


def check_citations(model, answer):
    """Classify each cited quote against the registered source without approving it."""
    if not isinstance(answer, dict) or not isinstance(answer.get('findings'), list):
        raise ValueError('Invalid answer fields')
    stale = answer.get('snapshotId') != model.snapshot_id or answer.get('profileId') != model.profile
    req_id = answer.get('requirementId')
    req = model.records.get(req_id) if isinstance(req_id, str) else None
    refs = answer.get('targetRefs')
    allowed = set()
    if (not stale and req and req['kind'] == 'Requirement' and model.profile in req['applicability']['profiles']
            and isinstance(refs, list) and len(refs) <= 20 and all(isinstance(r, str) for r in refs)):
        try:
            allowed = selected_targets(model, req, refs)[0]
        except ValueError:
            allowed = set()
    results = []
    for item in answer['findings']:
        status, span = ('stale_version', None) if stale else _citation_status(model, item, allowed)
        anchor = item.get('anchorId') if isinstance(item, dict) else None
        result = dict(anchorId=anchor, status=status, span=span, semanticSupport='not_evaluated')
        if span is not None:
            artifact_id = model.records[anchor]['artifact']
            artifact = model.records.get(artifact_id, {})
            result.update(artifactId=artifact_id, contentHash=artifact.get('contentHash'),
                          sourceDigest=model.sources[artifact_id].hash)
        results.append(result)
    counter_results = []
    counter = answer.get('counterevidence', [])
    if not isinstance(counter, list) or len(counter) > 50:
        raise ValueError('Invalid counterevidence')
    for item in counter:
        status, span = ('stale_version', None) if stale else _citation_status(model, item, allowed)
        anchor = item.get('anchorId') if isinstance(item, dict) else None
        counter_results.append(dict(anchorId=anchor, status=status, span=span, semanticSupport='not_evaluated'))
    counts = {}
    for r in results:
        counts[r['status']] = counts.get(r['status'], 0) + 1
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, citations=results, counterevidence=counter_results, counts=counts,
                allExact=bool(results) and all(r['status'] == 'exact_match' for r in results),
                approved=False, truthAssured=False, note=CITATION_NOTE)
