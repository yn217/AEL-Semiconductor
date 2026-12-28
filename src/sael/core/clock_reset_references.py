"""Mode-scoped clock reference checks for candidate CDC/RDC records.

References are explicit clockRef values. Signal names and frequency are never
used to infer a domain. Duplicate clock references remain ambiguous.
"""
from collections import defaultdict


def check_references(records, mode):
    active = defaultdict(list)
    findings, invalid_relations, invalid_resets, ambiguous = [], set(), set(), set()
    for record in records:
        if record['kind'] == 'ClockDomain' and mode in record['modeRefs'] and record['clockRef'] != 'unknown':
            active[record['clockRef']].append(record['id'])
    for ref, ids in active.items():
        if len(ids) > 1:
            ambiguous.add(ref)
            findings.append(dict(code='clock_reference_ambiguous', clockRef=ref, recordIds=sorted(ids), mode=mode))

    def inspect(record, ref, field):
        if not isinstance(ref, str) or not ref.strip() or ref == 'unknown':
            code = 'clock_reference_unknown'
        elif ref in ambiguous:
            code = 'clock_reference_ambiguous'
        elif ref not in active:
            code = 'clock_reference_missing_in_mode'
        else:
            return True
        findings.append(dict(code=code, id=record['id'], field=field, clockRef=ref, mode=mode))
        return False

    for record in records:
        kind = record['kind']
        if kind == 'ClockRelation' and record.get('mode') == mode:
            valid = [inspect(record, record.get(key), key) for key in ('a', 'b')]
            if not all(valid):
                invalid_relations.add(record['id'])
        elif kind == 'ResetDomain':
            targets = record.get('targetClockRefs') or []
            valid = [inspect(record, ref, 'targetClockRefs') for ref in targets]
            if not valid or not all(valid):
                invalid_resets.add(record['id'])
        elif kind == 'CrossingIntent':
            for key in ('sourceEndpoint', 'destinationEndpoint'):
                endpoint = record.get(key)
                # Legacy endpoint strings identify signals, not clocks.
                inspect(record, endpoint.get('clockRef') if isinstance(endpoint, dict) else None, key + '.clockRef')
    return dict(findings=findings, ambiguousClocks=ambiguous,
                invalidRelations=invalid_relations, invalidResets=invalid_resets)
