"""Extraction completeness and evidence origin for operation candidates (D18, EXP-AT-07/09, docs/35).

 - extraction_status: "all extracted" is claimed only when every specification SourceUnit was fetched and processed.
   Unfetched units, unprocessed units and pending-confirmation units are listed and keep the status incomplete.
 - approval_basis: a candidate may be approved against the specification only if at least one of its evidence
   references is a fetched specification unit. RTL-derived evidence is shown, tagged `implementation`, and never
   counts as a specification basis.
Pure functions; nothing is read from RTL here and no state is changed.
"""
PROCESSED = ('extracted', 'info_only', 'out_of_scope')          # 候補抽出済 / 情報のみ / 対象外候補
OPEN = ('unprocessed', 'needs_confirmation')                      # 未処理 / 要確認
ORIGINS = ('spec', 'rtl')


def _units(units):
    if not isinstance(units, list):
        raise ValueError('units must be a list')
    seen = set()
    for unit in units:
        if not isinstance(unit, dict) or not isinstance(unit.get('id'), str) or unit['id'] in seen:
            raise ValueError('Each unit needs a unique string id')
        seen.add(unit['id'])
        if unit.get('origin') not in ORIGINS or type(unit.get('fetched')) is not bool \
                or unit.get('status') not in PROCESSED + OPEN:
            raise ValueError('Invalid unit: ' + unit['id'])
    return {u['id']: u for u in units}


def extraction_status(units):
    by_id = _units(units)
    spec = [u for u in by_id.values() if u['origin'] == 'spec']
    unfetched = sorted(u['id'] for u in spec if not u['fetched'])
    open_units = sorted(u['id'] for u in spec if u['fetched'] and u['status'] in OPEN)
    done = sorted(u['id'] for u in spec if u['fetched'] and u['status'] in PROCESSED)
    complete = bool(spec) and not unfetched and not open_units
    return dict(complete=complete, status='complete' if complete else 'incomplete', unfetched=unfetched,
                open=open_units, processed=done, specUnits=len(spec),
                rtlUnits=sorted(u['id'] for u in by_id.values() if u['origin'] == 'rtl'),
                reason=None if complete else 'no_specification_units' if not spec else 'unfetched_or_open_units')


def approval_basis(candidate, units):
    by_id = _units(units)
    if not isinstance(candidate, dict) or not isinstance(candidate.get('evidenceRefs'), list) \
            or not all(isinstance(r, str) for r in candidate['evidenceRefs']):
        raise ValueError('Candidate needs evidenceRefs')
    spec, rtl, missing, unfetched = [], [], [], []
    for ref in candidate['evidenceRefs']:
        unit = by_id.get(ref)
        if unit is None:
            missing.append(ref)
        elif unit['origin'] == 'rtl':
            rtl.append(ref)
        elif not unit['fetched']:
            unfetched.append(ref)
        else:
            spec.append(ref)
    approvable = bool(spec)
    reason = None if approvable else 'rtl_only' if rtl and not (missing or unfetched) else \
        'specification_unit_not_fetched' if unfetched else 'unknown_evidence' if missing else 'no_evidence'
    return dict(approvable=approvable, reason=reason, specEvidence=sorted(spec), implementationEvidence=sorted(rtl),
                unfetchedEvidence=sorted(unfetched), unknownEvidence=sorted(missing),
                provenance='implementation' if rtl and not spec else 'specification' if spec and not rtl else
                'mixed' if spec and rtl else 'none')
