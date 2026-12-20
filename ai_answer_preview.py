"""Validate a manually supplied AI answer against the current local snapshot.

This preview never creates a Review, writes source files, or runs a provider.
"""
from hashlib import sha256
import json
import reviews


def preview_answer(model, answer):
    fields = {'snapshotId', 'profileId', 'requirementId', 'targetRefs', 'modelLabel',
              'verdict', 'summary', 'findings', 'limitations'}
    if not isinstance(answer, dict) or set(answer) != fields:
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
    if not req or req['kind'] != 'Requirement':
        raise ValueError('Unknown requirement')
    allowed = set(req.get('sourceAnchors', []))
    for ref in answer['targetRefs']:
        if not text(ref, 128):
            raise ValueError('Invalid trace reference')
        trace = model.records.get(ref)
        if (not trace or trace['kind'] != 'Trace' or trace['from']['id'] != req['id']
                or trace['relation'] != 'implemented_by' or model.profile not in trace['scope']
                or ref not in model.valid_traces
                or reviews.describe(model, trace)['reviewState'] not in ('approved', 'proposed')):
            raise ValueError('Trace is outside the selected requirement')
        allowed.update(a['anchorId'] for a in trace['anchors'])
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
        anchor = model.records[anchor_id]
        span = model.anchor_spans[anchor_id]
        source = model.sources[anchor['artifact']]
        actual = source.range_text(span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
        if item['quote'] != actual:
            raise ValueError('Quote differs from the registered anchor')
        findings.append(dict(item, artifactId=anchor['artifact'], span=span))
    digest = sha256(json.dumps(answer, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, requirementId=req['id'],
                targetRefs=answer['targetRefs'],
                targetId=', '.join(answer['targetRefs']) or req['id'], inputDigest=digest,
                modelId=answer['modelLabel'] + '（自己申告）', verdict=answer['verdict'], summary=answer['summary'],
                findings=findings, limitations=answer['limitations'], status='candidate_review')
