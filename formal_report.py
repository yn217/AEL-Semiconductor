"""Read-only normalizer for a fixed formal-verification report (L07 / REM-038, docs/60 §9).

The input is a neutral, already-written JSON report (candidate shape, not a tool-specific parser and
not an adopted schema). Nothing is executed. The raw tool status is always kept next to the normalized
one. A bounded result is never reported as proven, a contradictory or vacuous proof is blocked, a
counterexample is labelled as formal (never simulation evidence), and a report for another
snapshot/profile or of another kind (e.g. coverage) is refused instead of being merged in.
"""
KIND = 'formal'
STATUS_MAP = {
    'proven': 'proven', 'proved': 'proven', 'pass': 'proven',
    'bounded_pass': 'bounded_no_cex', 'no_cex': 'bounded_no_cex', 'bounded': 'bounded_no_cex',
    'falsified': 'falsified', 'fail': 'falsified', 'cex': 'falsified',
    'timeout': 'timeout', 'error': 'error', 'canceled': 'canceled', 'cancelled': 'canceled',
}
UNCOUNTED_PROVENANCE = ('demo', 'synthetic', 'not_run')


def _normalize(entry):
    raw = entry.get('toolStatus')
    status = STATUS_MAP.get(str(raw).lower(), 'unknown') if isinstance(raw, str) else 'unknown'
    diagnostics = []
    depth = entry.get('depth')
    if depth is not None and (type(depth) is not int or depth < 0):
        raise ValueError('Invalid depth')
    if status == 'proven' and depth is not None:
        status = 'bounded_no_cex'  # a depth-limited pass is a bounded result, never an unbounded proof (FORM-D01)
        diagnostics.append('bounded_result_not_proof')
    if status == 'bounded_no_cex' and depth is None:
        diagnostics.append('bound_missing')
    scope = 'unbounded' if status == 'proven' else 'bounded' if status == 'bounded_no_cex' else 'none'
    assumptions = entry.get('assumptions')
    blocking, incomplete = [], []
    if status in ('proven', 'bounded_no_cex'):
        if not assumptions:
            incomplete.append('assumptions_not_listed')
        for assumption in assumptions or []:
            if assumption.get('satisfiable') is False:
                blocking.append('contradictory_assumption:' + str(assumption.get('id')))  # FORM-D02
            elif assumption.get('satisfiable') is None:
                incomplete.append('assumption_unchecked:' + str(assumption.get('id')))
        if entry.get('vacuous') is True:
            blocking.append('vacuous_proof')
        elif entry.get('vacuous') is None:
            incomplete.append('vacuity_unchecked')
        if entry.get('coverReached') is False:
            incomplete.append('antecedent_cover_unreached')  # FORM-D03: shown beside, never merged into the proof
        elif entry.get('coverReached') is None:
            incomplete.append('cover_unchecked')
    if status in ('timeout', 'error', 'canceled', 'unknown'):
        incomplete.append('undecided')  # FORM-D05
    acceptance = 'blocked' if blocking else 'incomplete' if incomplete else 'reviewable'
    if status == 'falsified':
        acceptance = 'falsified'
    result = dict(taskRef=entry.get('taskRef'), propertyRef=entry.get('propertyRef'), toolStatus=raw,
                  normalizedStatus=status, proofScope=scope, depth=depth, acceptance=acceptance,
                  blocking=blocking, incomplete=incomplete, diagnostics=diagnostics,
                  blackboxes=list(entry.get('blackboxes') or []),   # FORM-D04: limits of the guarantee stay visible
                  coverReached=entry.get('coverReached'), vacuous=entry.get('vacuous'),
                  tool=entry.get('tool'), toolVersion=entry.get('toolVersion'),
                  countable=entry.get('provenance') not in UNCOUNTED_PROVENANCE and entry.get('provenance') is not None,
                  provenance=KIND, sourceProvenance=entry.get('provenance'))
    if entry.get('counterexample') is not None:
        result['counterexample'] = dict(entry['counterexample'], origin='formal')  # FORM-D06
    return result


def normalize_report(report, snapshot_id, profile_id):
    if not isinstance(report, dict) or report.get('kind') != KIND:
        raise ValueError('Not a formal report')
    if (report.get('snapshotId'), report.get('profileId')) != (snapshot_id, profile_id):
        raise ValueError('Report belongs to another snapshot or profile')  # V60-AT-04
    results, rejected = [], []
    for index, entry in enumerate(report.get('results') or []):
        if (entry.get('snapshotId', snapshot_id), entry.get('profileId', profile_id)) != (snapshot_id, profile_id):
            rejected.append(dict(index=index, taskRef=entry.get('taskRef'), reason='snapshot_or_profile_mismatch'))
            continue
        try:
            results.append(_normalize(entry))
        except ValueError as error:
            rejected.append(dict(index=index, taskRef=entry.get('taskRef'), reason=str(error)))
    counted = [r for r in results if r['countable']]
    summary = {}
    for result in counted:
        summary[result['normalizedStatus']] = summary.get(result['normalizedStatus'], 0) + 1
    return dict(kind=KIND, snapshotId=snapshot_id, profileId=profile_id, tool=report.get('tool'),
                results=results, rejected=rejected, counts=summary, notCounted=len(results) - len(counted),
                verified=False)  # a report is a tool claim, not independently checked proof
