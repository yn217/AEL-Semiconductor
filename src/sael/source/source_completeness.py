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
ORIGINS = ('spec', 'rtl', 'other')


def _done(unit):
    """A unit counts as processed only when fetched, free of diagnostics, and (for exclusions) reviewed."""
    if not unit['fetched'] or unit['diagnostics'] or unit['status'] not in PROCESSED:
        return False
    return unit['status'] != 'out_of_scope' or unit['reviewed']      # 対象外候補 stays a candidate until confirmed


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
        if unit.get('sourceRef') is not None and not (isinstance(unit['sourceRef'], str) and unit['sourceRef']):
            raise ValueError('Invalid sourceRef: ' + unit['id'])
        diagnostics = unit.get('diagnostics', [])   # unresolved reference / unanalysed image / ambiguous pronoun / merged cell
        if not isinstance(diagnostics, list) or not all(isinstance(d, str) and d for d in diagnostics) \
                or type(unit.get('reviewed', False)) is not bool:
            raise ValueError('Invalid diagnostics or reviewed flag: ' + unit['id'])
    return {u['id']: dict(u, diagnostics=list(u.get('diagnostics', [])), reviewed=u.get('reviewed', False)) for u in units}


def extraction_status(units, expected_spec_ids=None):
    by_id = _units(units)
    spec = [u for u in by_id.values() if u['origin'] == 'spec']
    if expected_spec_ids is not None and (not isinstance(expected_spec_ids, (list, tuple, set, frozenset))
            or not all(isinstance(i, str) and i for i in expected_spec_ids)):
        raise ValueError('Expected specification inventory IDs')
    expected = set(expected_spec_ids or ())
    missing_inventory = sorted(expected - {u['id'] for u in spec})
    unfetched = sorted(u['id'] for u in spec if not u['fetched'])
    open_units = sorted(u['id'] for u in spec if u['fetched'] and not _done(u))
    done = sorted(u['id'] for u in spec if _done(u))
    # A list of fetched units alone cannot prove that no document was omitted.
    inventory_known = expected_spec_ids is not None
    complete = inventory_known and bool(expected) and bool(spec) and not unfetched and not open_units and not missing_inventory
    diagnosed = {u['id']: u['diagnostics'] for u in spec if u['diagnostics']}
    return dict(complete=complete, diagnostics=diagnosed, status='complete' if complete else 'incomplete', unfetched=unfetched,
                open=open_units, processed=done, specUnits=len(spec), missingInventory=missing_inventory,
                inventoryKnown=inventory_known,
                rtlUnits=sorted(u['id'] for u in by_id.values() if u['origin'] == 'rtl'),
                reason=None if complete else 'no_specification_units' if not spec else
                'inventory_unknown' if not inventory_known else 'unfetched_or_open_units')


def anchor_units(model, anchor_refs):
    """Classify anchors by their actual artifact kind and resolution status."""
    rows = []
    for ref in sorted(set(anchor_refs)):
        record = model.records.get(ref) or {}
        artifact_id = record.get('artifact')
        artifact = model.records.get(artifact_id) or {}
        span = getattr(model, 'anchor_spans', {}).get(ref)
        coordinates = ('startLine', 'startColumn', 'endLine', 'endColumn')
        valid_span = (isinstance(span, dict) and all(type(span.get(k)) is int and span[k] > 0 for k in coordinates)
                      and (span['startLine'], span['startColumn']) < (span['endLine'], span['endColumn']))
        resolved = ref in model.resolved and record.get('kind') == 'Anchor' and valid_span
        profiles = artifact.get('profiles')
        kind = artifact.get('artifactKind') if artifact.get('kind') == 'Artifact' else None
        origin = kind if kind in ('spec', 'rtl') else 'other'
        fetched = resolved and kind is not None and (
            profiles is None or getattr(model, 'profile', None) in profiles)
        rows.append(dict(id=ref, origin=origin, fetched=fetched, status='extracted' if fetched else 'unprocessed',
                         sourceRef=artifact_id if isinstance(artifact_id, str) and artifact_id else None,
                         sourceSpan=span if fetched else None))
    return rows


def anchor_basis(model, anchor_refs):
    """approval_basis for a gap's anchors. A gap with no anchors states a missing specification and has no RTL basis."""
    refs = sorted(set(anchor_refs))
    return approval_basis(dict(evidenceRefs=refs), anchor_units(model, refs))


def approval_basis(candidate, units):
    by_id = _units(units)
    if not isinstance(candidate, dict) or not isinstance(candidate.get('evidenceRefs'), list) \
            or not all(isinstance(r, str) for r in candidate['evidenceRefs']):
        raise ValueError('Candidate needs evidenceRefs')
    spec, rtl, missing, unfetched, pending, unfetched_rtl = (set() for _ in range(6))
    for ref in sorted(set(candidate['evidenceRefs'])):
        unit = by_id.get(ref)
        if unit is None:
            missing.add(ref)
        elif unit['origin'] == 'other':
            missing.add(ref)
        elif unit['origin'] == 'rtl':
            (rtl if unit['fetched'] else unfetched_rtl).add(ref)
        elif not unit['fetched']:
            unfetched.add(ref)
        elif not unit.get('sourceRef') or unit['status'] != 'extracted' or unit['diagnostics']:
            pending.add(ref)        # fetched but unprocessed / needs confirmation / diagnosed / excluded: not a firm basis
        else:
            spec.add(ref)
    approvable = bool(spec)
    reason = None if approvable else 'rtl_only' if rtl and not (missing or unfetched or unfetched_rtl) else \
        'specification_unit_not_fetched' if unfetched else 'specification_unit_not_confirmed' if pending else \
        'implementation_unit_not_fetched' if unfetched_rtl else 'unknown_evidence' if missing else 'no_evidence'
    return dict(approvable=approvable, reason=reason, specEvidence=sorted(spec), implementationEvidence=sorted(rtl),
                unfetchedImplementationEvidence=sorted(unfetched_rtl),
                unfetchedEvidence=sorted(unfetched), unconfirmedEvidence=sorted(pending), unknownEvidence=sorted(missing),
                sourceRefs={r: by_id[r].get('sourceRef') for r in sorted(spec | rtl | unfetched | pending | unfetched_rtl | (missing & by_id.keys()))},
                sourceSpans={r: by_id[r]['sourceSpan'] for r in sorted(spec | rtl) if by_id[r].get('sourceSpan')},
                provenance='implementation' if (rtl or unfetched_rtl) and not spec else 'specification' if spec and not (rtl or unfetched_rtl) else
                'mixed' if spec and (rtl or unfetched_rtl) else 'none')
