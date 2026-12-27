"""Read projections of registered GapRecords, keeping their declared kinds intact."""

GROUPS = {
    'spec_missing': 'spec_missing',
    'missing_expected': 'undefined',
    'evidence_unconfirmed': 'basis_unconfirmed',
    'incomplete_search': 'basis_unconfirmed',
    'conflict': 'conflict',
    'conflicting_rules': 'conflict',
}


def registered_gaps(model):
    rows = []
    for record in getattr(model, 'by_kind', {}).get('GapRecord', ()):
        if record['profileId'] != model.profile or record['lifecycle'] == 'deprecated':
            continue
        kind = record['gapKind']
        group = GROUPS.get(kind, 'other')
        scope = record['searchScope']
        incomplete = kind == 'spec_missing' and (
            bool(scope['missingUnitRefs']) or not scope['inspectedUnitRefs'])
        if incomplete:
            group = 'basis_unconfirmed'
        targets = record['targets']
        cases = sorted({t['caseRef'] for t in targets if t['kind'] == 'interaction_expectation'})
        expectations = sorted({t['expectationId'] for t in targets if t['kind'] == 'interaction_expectation'})
        anchors = {}
        for key in record['sourceAnchorRefs']:
            if (key in model.resolved and key in model.anchor_spans
                    and model.records.get(key, {}).get('kind') == 'Anchor'):
                anchors[key] = dict(artifact=model.records[key]['artifact'], span=model.anchor_spans[key])
        rows.append(dict(id=record['id'], formal=True, group=group, gapKind=kind,
                         gapClass=group, caseRefs=cases, expectationRefs=expectations,
                         sourceAnchorRefs=record['sourceAnchorRefs'], expectations=[],
                         snapshotId=model.snapshot_id, profileId=model.profile,
                         lifecycle=record['lifecycle'], scopeIncomplete=incomplete,
                         reason=record['reason'], searchScope=scope, targets=targets, anchors=anchors))
    return sorted(rows, key=lambda row: row['id'])
