"""Candidate §8.1 bundle review over the existing clock/reset type loader."""
from . import clock_reset_model as model


def review_clock_reset_bundle(records, snapshot_id, profile_id, *, anchors=None, endpoints=None, instances=None):
    """Check scoped data and explicit references without asserting CDC safety."""
    if not isinstance(records, list) or not snapshot_id or not profile_id:
        return dict(status='unknown', diagnostics=['Records and scope required'], safety='unknown')
    loaded = model.load_clock_reset_records(records, snapshot_id, profile_id)
    problems = [dict(code='RECORD_REJECTED', **r) for r in loaded['rejected']]
    pending = []
    clocks = {r['clockRef'] for r in loaded['records'] if r['kind'] == 'ClockDomain'}
    for record in loaded['records']:
        rid = record['id']
        path = tuple(record['instancePath'])
        if instances is None:
            pending.append(dict(record=rid, field='instancePath'))
        elif path not in instances:
            problems.append(dict(code='INSTANCE_UNRESOLVED', record=rid, path=path))
        refs = record.get('anchors', record.get('sourceAnchors', []))
        if not refs or anchors is None:
            pending.append(dict(record=rid, field='anchors'))
        else:
            for ref in refs:
                if ref['anchorId'] not in anchors:
                    problems.append(dict(code='ANCHOR_UNRESOLVED', record=rid, ref=ref['anchorId']))
        if record['kind'] == 'ResetDomain':
            for ref in record['targetClockRefs']:
                if ref not in clocks:
                    pending.append(dict(record=rid, field='targetClockRefs', ref=ref))
        if record['kind'] == 'ClockRelation':
            for field in ('a', 'b'):
                if record[field] not in clocks:
                    pending.append(dict(record=rid, field=field))
        if record['kind'] == 'CrossingIntent':
            for field in ('sourceEndpoint', 'destinationEndpoint'):
                ref = record[field]
                if not isinstance(ref, str) or ref == 'unknown' or endpoints is None:
                    pending.append(dict(record=rid, field=field))
                elif ref not in endpoints:
                    problems.append(dict(code='ENDPOINT_UNRESOLVED', record=rid, ref=ref))
    return dict(status='unknown' if problems or pending else 'validated', diagnostics=problems,
                unresolved=pending, records=loaded['records'], safety='unknown', approved=False)
