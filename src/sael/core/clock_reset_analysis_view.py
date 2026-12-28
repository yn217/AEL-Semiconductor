"""Snapshot-bound, specification-only clock/reset analysis for the viewer."""
from . import clock_reset_analysis_bridge, clock_reset_model


def declared_modes(snapshot, profile, records):
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot, profile)
    modes = set()
    for r in loaded['records']:
        if r['reviewState'] == 'rejected':
            continue
        values = r.get('modeRefs', []) if r['kind'] == 'ClockDomain' else [r.get('mode')] if r['kind'] == 'ClockRelation' else []
        modes.update(v for v in values if isinstance(v, str) and v.strip() and v != 'unknown' and len(v) <= 128)
    return sorted(modes)


def read_analysis(snapshot, profile, records, mode):
    if mode not in declared_modes(snapshot, profile, records):
        return dict(snapshotId=snapshot, profileId=profile, status='unknown', reason='mode_not_declared')
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot, profile)
    records = [r for r in loaded['records'] if r['reviewState'] != 'rejected']
    result = clock_reset_analysis_bridge.analyze_clock_reset_records(records, snapshot=snapshot, profile=profile, mode=mode)
    return dict(result, snapshotId=snapshot, profileId=profile, declaredModes=declared_modes(snapshot, profile, records),
                inputLayer='specification_candidates', rtlEvidenceSupplied=False)
