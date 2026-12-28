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
UNCOUNTED_PROVENANCE = ('demo', 'synthetic', 'not_run', 'not_implemented')


def _countable_provenance(value):
    return (isinstance(value, str) and bool(value.strip())
            and value.strip().lower() not in UNCOUNTED_PROVENANCE)


def _flag(entry, name):
    value = entry.get(name)
    if value is not None and type(value) is not bool:
        raise ValueError(f'{name} must be true, false or null')
    return value


def _ref(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def navigation_links(results):
    """Two-way links spec anchor <-> code <-> evidence (V60-AT-03) from refs the entries carry (candidate shape: anchorRef, codeRef, taskRef).

    A missing end is listed as unresolved and never guessed; a link existing does not mean verified.
    """
    links, unresolved = [], []
    for result in results:
        ends = [(kind, result.get(key)) for kind, key in (('spec', 'anchorRef'), ('code', 'codeRef'), ('evidence', 'taskRef'))]
        missing = [kind for kind, ref in ends if not ref]
        if missing:
            unresolved.append(dict(taskRef=result.get('taskRef'), missing=missing))
        present = [dict(kind=kind, ref=ref) for kind, ref in ends if ref]
        for a in present:
            for b in present:
                if a is not b:
                    links.append(dict(**{'from': a, 'to': b}))
    return dict(links=links, unresolved=unresolved)


def _counterexample(raw, entry):
    """Keep step/domain/symbol/value, initial state, assumptions and violated property; absent parts are unknown, never guessed."""
    steps, bad, issues = [], 0, []
    seen_steps = set()
    for item in raw.get('steps') if isinstance(raw.get('steps'), list) else []:
        signals = item.get('signals') if isinstance(item, dict) else None
        if not isinstance(signals, list) or type(item.get('step')) is not int or item['step'] < 0:
            bad += 1
            continue
        key = (item['step'], str(item.get('domain')))
        if key in seen_steps:
            issues.append('duplicate_step_domain')
        seen_steps.add(key)
        symbols, values = set(), []
        for signal in signals:
            if not isinstance(signal, dict) or not isinstance(signal.get('symbol'), str) or not signal['symbol'].strip():
                issues.append('invalid_signal')
                continue
            symbol = signal['symbol']
            if symbol in symbols:
                issues.append('duplicate_signal')
            symbols.add(symbol)
            values.append(dict(symbol=symbol, value=signal.get('value')))
        steps.append(dict(step=item['step'], domain=item.get('domain'), signals=values))
    violated = raw.get('violatedProperty', entry.get('propertyRef'))
    if violated is not None and entry.get('propertyRef') is not None and violated != entry['propertyRef']:
        issues.append('violated_property_mismatch')
    refs = raw.get('assumptionRefs')
    if refs is None:
        refs = [a.get('id') for a in entry.get('assumptions') or []] or None
    unknown = [name for name, value in (('steps', steps or None), ('initialState', raw.get('initialState')),
                                        ('assumptionRefs', refs), ('violatedProperty', violated)) if value is None]
    return dict(raw, origin='formal', steps=steps, initialState=raw.get('initialState'), assumptionRefs=refs,
                violatedProperty=violated, unknown=unknown, rejectedSteps=bad,
                integrityIssues=sorted(set(issues)),
                domains=sorted({s['domain'] for s in steps if isinstance(s['domain'], str)}),
                domainMissing=any(not isinstance(s['domain'], str) for s in steps))


def out_of_scope(result):
    """Conditions the result does not cover, listed from the data only (no inferred conditions)."""
    items = [dict(kind='blackbox', ref=str(b)) for b in result['blackboxes']]
    if result['proofScope'] == 'bounded':
        items.append(dict(kind='beyond_depth', ref='depth>%s' % result['depth'] if result['depth'] is not None else 'depth unknown'))
    if result['proofScope'] == 'none':
        items.append(dict(kind='undecided', ref=result['normalizedStatus']))
    if result['coverReached'] is False:
        items.append(dict(kind='antecedent_not_reached', ref=str(result['propertyRef'])))
    return items


def _normalize(entry):
    if not isinstance(entry, dict):
        raise ValueError('Result entry must be an object')
    assumptions = entry.get('assumptions')
    if assumptions is not None and (not isinstance(assumptions, list) or not all(isinstance(a, dict) for a in assumptions)):
        raise ValueError('assumptions must be a list of objects')
    if not isinstance(entry.get('blackboxes') or [], list):
        raise ValueError('blackboxes must be a list')
    if entry.get('counterexample') is not None and not isinstance(entry['counterexample'], dict):
        raise ValueError('counterexample must be an object')
    for assumption in assumptions or []:
        _flag(assumption, 'satisfiable')
    vacuous, cover = _flag(entry, 'vacuous'), _flag(entry, 'coverReached')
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
    zero_bound = status == 'bounded_no_cex' and depth == 0  # a zero-step bound says nothing
    scope = 'unbounded' if status == 'proven' else 'bounded' if status == 'bounded_no_cex' else 'none'
    blocking, incomplete = [], []
    if status == 'bounded_no_cex' and depth is None:
        incomplete.append('bound_missing')
    if zero_bound:
        incomplete.append('zero_depth_bound')
    if status in ('proven', 'bounded_no_cex'):
        for field in ('taskRef', 'propertyRef'):
            if not _ref(entry.get(field)):
                incomplete.append(field + '_missing')
        if not assumptions:
            incomplete.append('assumptions_not_listed')
        for assumption in assumptions or []:
            if assumption.get('satisfiable') is False:
                blocking.append('contradictory_assumption:' + str(assumption.get('id')))  # FORM-D02
            elif assumption.get('satisfiable') is None:
                incomplete.append('assumption_unchecked:' + str(assumption.get('id')))
        if vacuous is True:
            blocking.append('vacuous_proof')
        elif vacuous is None:
            incomplete.append('vacuity_unchecked')
        if cover is False:
            incomplete.append('antecedent_cover_unreached')  # FORM-D03: shown beside, never merged into the proof
        elif cover is None:
            incomplete.append('cover_unchecked')
    if status in ('timeout', 'error', 'canceled', 'unknown'):
        incomplete.append('undecided')  # FORM-D05
    acceptance = 'blocked' if blocking else 'incomplete' if incomplete else 'reviewable'
    if status == 'falsified':
        acceptance = 'falsified'
    provenance = entry.get('provenance')
    result = dict(taskRef=entry.get('taskRef'), propertyRef=entry.get('propertyRef'), toolStatus=raw,
                  normalizedStatus=status, method=_ref(entry.get('method')), proofScope=scope, depth=depth,
                  acceptance=acceptance,
                  blocking=blocking, incomplete=incomplete, diagnostics=diagnostics,
                  blackboxes=list(entry.get('blackboxes') or []),   # FORM-D04: limits of the guarantee stay visible
                  coverReached=cover, vacuous=vacuous,
                  tool=entry.get('tool'), toolVersion=entry.get('toolVersion'),
                  assumptions=list(assumptions or []),
                  assumptionRefs=[a['id'] for a in assumptions or [] if _ref(a.get('id'))],
                  sourceText=entry.get('sourceText'), initialStateRef=_ref(entry.get('initialStateRef')),
                  countable=_countable_provenance(provenance),
                  provenance=KIND, sourceProvenance=entry.get('provenance'),
                  anchorRef=_ref(entry.get('anchorRef')), codeRef=_ref(entry.get('codeRef')))
    if entry.get('counterexample') is not None:
        result['counterexample'] = _counterexample(entry['counterexample'], entry)  # FORM-D06: origin stays 'formal'
        cx = result['counterexample']
        if status in ('proven', 'bounded_no_cex'):
            # A claimed proof/no-counterexample result carrying a
            # counterexample cannot be used as a consistent result.
            result['countable'] = False
            result['acceptance'] = 'blocked'
            result['blocking'].append('proof_counterexample_conflict')
        if cx['integrityIssues'] or cx['rejectedSteps']:
            result['countable'] = False
            result['diagnostics'].append('counterexample_integrity_unconfirmed')
    result['outOfScope'] = out_of_scope(result)
    return result


def gate(result, required_scope):
    """'incomplete' unless the result's proofScope equals the required one; otherwise the result's own acceptance."""
    if not isinstance(result, dict) or required_scope not in ('unbounded', 'bounded'):
        return 'incomplete'
    if result.get('proofScope') != required_scope:
        return 'incomplete'
    if result.get('countable') is not True:
        return 'incomplete'
    return result.get('acceptance', 'incomplete')


def _check_duplicate_results(results):
    """Keep all claims visible while counting each unambiguous result once."""
    groups = {}
    for index, result in enumerate(results):
        task, prop = _ref(result.get('taskRef')), _ref(result.get('propertyRef'))
        if not task or not prop:
            continue
        key = (task, prop, result['method'], result['depth'],
               _ref(result.get('tool')), _ref(result.get('toolVersion')))
        groups.setdefault(key, []).append(index)
    for indices in groups.values():
        if len(indices) < 2:
            continue
        first = results[indices[0]]
        identical = all(results[i] == first for i in indices[1:])
        for index in indices[1:] if identical else indices:
            result = results[index]
            result['countable'] = False
            result['diagnostics'].append('duplicate_result' if identical else 'conflicting_result')


def normalize_report(report, snapshot_id, profile_id):
    if not isinstance(report, dict) or report.get('kind') != KIND:
        raise ValueError('Not a formal report')
    if (report.get('snapshotId'), report.get('profileId')) != (snapshot_id, profile_id):
        raise ValueError('Report belongs to another snapshot or profile')  # V60-AT-04
    if not isinstance(report.get('results', []), list):
        raise ValueError('results must be a list')
    results, rejected = [], []
    for index, entry in enumerate(report.get('results') or []):
        if not isinstance(entry, dict):
            rejected.append(dict(index=index, taskRef=None, reason='entry_not_an_object'))
            continue
        if (entry.get('snapshotId', snapshot_id), entry.get('profileId', profile_id)) != (snapshot_id, profile_id):
            rejected.append(dict(index=index, taskRef=entry.get('taskRef'), reason='snapshot_or_profile_mismatch'))
            continue
        if any(entry.get(key) is not None and report.get(key) is not None and entry[key] != report[key]
               for key in ('tool', 'toolVersion')):
            rejected.append(dict(index=index, taskRef=entry.get('taskRef'), reason='tool_mismatch'))
            continue
        try:
            scoped = dict(entry)
            for key in ('tool', 'toolVersion'):
                if scoped.get(key) is None and report.get(key) is not None:
                    scoped[key] = report[key]
            # A report explicitly marked synthetic or unknown cannot be
            # promoted by a per-result claim. An omitted entry provenance
            # may inherit the report's provenance.
            if 'provenance' in report:
                if 'provenance' not in scoped or not _countable_provenance(report['provenance']):
                    scoped['provenance'] = report['provenance']
            normalized = _normalize(scoped)
            normalized['reportProvenance'] = report.get('provenance')
            normalized['sourceProvenance'] = entry.get('provenance', scoped.get('provenance'))
            normalized['effectiveProvenance'] = scoped.get('provenance')
            results.append(normalized)
        except ValueError as error:
            rejected.append(dict(index=index, taskRef=entry.get('taskRef'), reason=str(error)))
    _check_duplicate_results(results)
    counted = [r for r in results if r['countable']]
    summary, by_method = {}, {}
    for result in counted:
        summary[result['normalizedStatus']] = summary.get(result['normalizedStatus'], 0) + 1
        method = result['method'] or 'unspecified'
        by_method.setdefault(method, {})
        by_method[method][result['normalizedStatus']] = by_method[method].get(result['normalizedStatus'], 0) + 1
    return dict(kind=KIND, snapshotId=snapshot_id, profileId=profile_id, tool=report.get('tool'),
                results=results, rejected=rejected, counts=summary, countsByMethod=by_method,
                notCounted=len(results) - len(counted),
                verified=False)  # a report is a tool claim, not independently checked proof
