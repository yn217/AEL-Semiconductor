"""Bridge candidate clock/reset records to the existing §8.2 analysis rules.

RTL observations are supplied separately and must carry the same scope.
Structural comparisons and tool evidence never establish CDC safety.
"""
import hashlib
from collections import Counter

from . import clock_reset_model, clock_reset_domain
from .clock_reset_references import check_references

_CROSSING_FACTS = ("rtlStages", "structure", "width", "synchronizers", "reconvergence")
_RESET_FACTS = ("targetClockRunning", "targetClockStates", "targetEdge")


def analyze_clock_reset_records(records, *, snapshot, profile, mode, rtl_facts=None,
                                rtl_sources=None, reset_rtl_sources=None, reconvergence_rtl_sources=None,
                                gating=(), gating_rtl_sources=None, evidence=(), pulse_observations=None):
    """Analyze scoped records and optional RTL source candidates.

    Each rtl_sources entry is keyed by crossing ID and supplies text,
    contentHash, sourceRef, snapshot, profile, mode, sourceEndpoint,
    destinationEndpoint, module, sourceSignal, destinationSignal and clockSignal.
    Source text must match the supplied artifact hash. Stage spans are returned
    in rtlStructureEvidence as original UTF-8 byte offsets.
    reset_rtl_sources maps reset IDs to lists of scoped source entries with
    resetRef, targetClockRef, module, clockSignal, resetSignal and stageSignal.
    gating_rtl_sources maps mux/ICG IDs to scoped, hash-bound source entries
    with outputRef, module and outputSignal. ICG entries also supply instance,
    cellType and a clock/enable/testEnable/output port map. Cell semantics
    and glitch freedom are never inferred from connections.
    reconvergence_rtl_sources maps crossing IDs to scoped sources with endpoint
    bindings, module, clockSignal, paths and sinkSignal. Paths are bound to the
    source domain by the caller and checked for independent register chains.
    pulse_observations maps crossing IDs to scoped digital observations with
    sourceRef, endpoint bindings, observation and optional anchored limits.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile, mode)):
        return dict(status="unknown", reason="snapshot, profile and mode required")
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot, profile)
    rtl_facts = dict(rtl_facts or {})
    diagnostics = []
    for record in loaded['records']:
        if record['reviewState'] == 'rejected':
            loaded['rejected'].append(dict(id=record['id'], errors=['review rejected']))
    loaded['records'] = [r for r in loaded['records'] if r['reviewState'] != 'rejected']
    references = check_references(loaded['records'], mode)
    structural_evidence = {}
    reset_evidence = {}
    reconvergence_evidence = {}
    # Explicit source text is analyzed independently of declared transfer kind.
    # Never combine competing observations for the same crossing silently.
    from sael.analysis.clock_reset_rtl_structure import synchronizer_stages
    crossing_records = {r['id']: r for r in loaded['records'] if r['kind'] == 'CrossingIntent'}
    from sael.analysis.pulse_sampling_evidence import evaluate_pulse_sampling
    pulse_evidence = {}
    for rid, source in (pulse_observations or {}).items():
        record = crossing_records.get(rid)
        if (not record or record.get('transferKind') != 'pulse' or not isinstance(source, dict)
                or (source.get('snapshot'), source.get('profile'), source.get('mode')) != (snapshot, profile, mode)
                or (source.get('sourceEndpoint'), source.get('destinationEndpoint')) !=
                   (record['sourceEndpoint'], record['destinationEndpoint'])
                or not isinstance(source.get('sourceRef'), str) or not source['sourceRef'].strip()):
            diagnostics.append(dict(code='pulse_observation_scope_or_conflict', id=rid))
            continue
        try:
            observation = evaluate_pulse_sampling(source.get('observation'), source.get('limits'))
        except ValueError as exc:
            diagnostics.append(dict(code='pulse_observation_invalid', id=rid, reason=str(exc)))
            continue
        pulse_evidence[rid] = dict(observation, sourceRef=source['sourceRef'])
    for rid, source in (rtl_sources or {}).items():
        record = crossing_records.get(rid)
        if (record is None or rid in rtl_facts or not isinstance(source, dict)
                or (source.get('snapshot'), source.get('profile'), source.get('mode')) != (snapshot, profile, mode)
                or (source.get('sourceEndpoint'), source.get('destinationEndpoint')) !=
                   (record['sourceEndpoint'], record['destinationEndpoint'])
                or not isinstance(source.get('sourceRef'), str) or not source['sourceRef'].strip()):
            diagnostics.append(dict(code='rtl_source_scope_or_conflict', id=rid))
            continue
        if (not isinstance(source.get('text'), str) or len(source['text']) > 1024 * 1024 or
                hashlib.sha256(source['text'].encode('utf8')).hexdigest() != source.get('contentHash')):
            diagnostics.append(dict(code='rtl_source_hash_mismatch', id=rid))
            continue
        result = synchronizer_stages(source.get('text'), module=source.get('module'),
            source_signal=source.get('sourceSignal'), destination_signal=source.get('destinationSignal'),
            clock_signal=source.get('clockSignal'))
        structural_evidence[rid] = dict(result, sourceRef=source['sourceRef'])
        if result['status'] == 'candidate':
            rtl_facts[rid] = dict(snapshot=snapshot, profile=profile, mode=mode,
                                  sourceRef=source['sourceRef'], rtlStages=result['rtlStages'])

    from sael.analysis.reconvergence_structure import reconvergence_structure
    for rid, source in (reconvergence_rtl_sources or {}).items():
        record = crossing_records.get(rid)
        fact = rtl_facts.get(rid)
        if (record is None or not isinstance(source, dict)
                or (source.get('snapshot'), source.get('profile'), source.get('mode')) != (snapshot, profile, mode)
                or (source.get('sourceEndpoint'), source.get('destinationEndpoint')) !=
                   (record['sourceEndpoint'], record['destinationEndpoint'])
                or not isinstance(source.get('sourceRef'), str) or not source['sourceRef'].strip()
                or (fact is not None and (not isinstance(fact, dict) or 'synchronizers' in fact
                    or (fact.get('snapshot'), fact.get('profile'), fact.get('mode')) != (snapshot, profile, mode)
                    or not isinstance(fact.get('sourceRef'), str) or not fact['sourceRef'].strip()))):
            diagnostics.append(dict(code='reconvergence_source_scope_or_conflict', id=rid))
            continue
        if (not isinstance(source.get('text'), str) or len(source['text']) > 1024 * 1024 or
                hashlib.sha256(source['text'].encode('utf8')).hexdigest() != source.get('contentHash')):
            diagnostics.append(dict(code='reconvergence_source_hash_mismatch', id=rid))
            continue
        observation = reconvergence_structure(source['text'], module=source.get('module'),
            clock_signal=source.get('clockSignal'), paths=source.get('paths'), sink_signal=source.get('sinkSignal'))
        reconvergence_evidence[rid] = dict(observation, sourceRef=source['sourceRef'])
        if observation['status'] == 'candidate':
            fact = dict(fact or dict(snapshot=snapshot, profile=profile, mode=mode, sourceRef=source['sourceRef']))
            fact['synchronizers'] = [dict(id=p['id'], sinks=[observation['sinkSignal']]) for p in observation['paths']]
            rtl_facts[rid] = fact

    from sael.analysis.reset_release_structure import reset_release_structure
    reset_records = {r['id']: r for r in loaded['records'] if r['kind'] == 'ResetDomain'}
    for rid, sources in (reset_rtl_sources or {}).items():
        record = reset_records.get(rid)
        if record is None or not isinstance(sources, list):
            diagnostics.append(dict(code='reset_source_scope_or_conflict', id=rid))
            continue
        target_counts = Counter(s.get('targetClockRef') for s in sources
                                if isinstance(s, dict) and isinstance(s.get('targetClockRef'), str))
        for source in sources:
            target = source.get('targetClockRef') if isinstance(source, dict) else None
            if (not isinstance(source, dict) or not isinstance(target, str) or target not in record['targetClockRefs']
                    or target_counts[target] != 1
                    or source.get('resetRef') != record['signalRef']
                    or (source.get('snapshot'), source.get('profile'), source.get('mode')) != (snapshot, profile, mode)
                    or not isinstance(source.get('sourceRef'), str) or not source['sourceRef'].strip()):
                diagnostics.append(dict(code='reset_source_scope_or_conflict', id=rid))
                continue
            if (not isinstance(source.get('text'), str) or len(source['text']) > 1024 * 1024 or
                    hashlib.sha256(source['text'].encode('utf8')).hexdigest() != source.get('contentHash')):
                diagnostics.append(dict(code='reset_source_hash_mismatch', id=rid, targetClockRef=target))
                continue
            observation = reset_release_structure(source['text'], module=source.get('module'),
                clock_signal=source.get('clockSignal'), reset_signal=source.get('resetSignal'),
                stage_signal=source.get('stageSignal'))
            comparison = 'unknown'
            mismatches = []
            if observation['status'] == 'candidate':
                fields = [('syncStages', 'rtlStages'), ('polarity', 'polarity'),
                          ('assertion', 'assertion'), ('deassertion', 'deassertion')]
                mismatches = [a for a, b in fields if record[a] != 'unknown' and record[a] != observation[b]]
                comparison = ('mismatch' if mismatches else 'unknown' if any(record[a] == 'unknown' for a, _ in fields)
                              else 'match')
            reset_evidence.setdefault(rid, []).append(dict(observation, sourceRef=source['sourceRef'],
                targetClockRef=target, structureMatch=comparison, mismatchedFields=mismatches))

    def facts(record, allowed):
        fact = rtl_facts.get(record["id"])
        if fact is None:
            return {}
        if not isinstance(fact, dict) or (fact.get("snapshot"), fact.get("profile"), fact.get("mode")) != (
                snapshot, profile, mode):
            diagnostics.append(dict(code="rtl_fact_scope_mismatch", id=record["id"]))
            return {}
        if not isinstance(fact.get("sourceRef"), str) or not fact["sourceRef"].strip():
            diagnostics.append(dict(code="rtl_fact_source_missing", id=record["id"]))
            return {}
        return {k: fact[k] for k in allowed if k in fact}

    clocks, relations, crossings, resets = [], [], [], []
    for record in loaded["records"]:
        kind = record["kind"]
        if kind == "ClockDomain":
            if (isinstance(record.get("modeRefs"), list) and mode in record["modeRefs"]
                    and record['clockRef'] != 'unknown' and record['clockRef'] not in references['ambiguousClocks']):
                clocks.append(dict(clockRef=record["clockRef"], modeRefs=[mode]))
        elif (kind == "ClockRelation" and record.get("mode") == mode
              and record['id'] not in references['invalidRelations']):
            relations.append({k: record[k] for k in ("a", "b", "relation", "mode")})
        elif kind == "CrossingIntent":
            crossings.append(dict(id=record["id"], transferKind=record["transferKind"],
                                  specStages=record["stages"],
                                  snapshot=snapshot, profile=profile, mode=mode,
                                  **facts(record, _CROSSING_FACTS)))
        elif kind == "ResetDomain":
            reset_facts = facts(record, _RESET_FACTS)
            if record['id'] in references['invalidResets']:
                # A supplied edge count cannot resolve an absent or ambiguous domain.
                reset_facts = dict(targetClockStates={})
            resets.append(dict(signalRef=record["signalRef"], syncStages=record["syncStages"],
                               targetClockRefs=record["targetClockRefs"], deassertion=record["deassertion"],
                               **reset_facts))
    from sael.analysis.clock_mux_structure import clock_mux_structure
    from sael.analysis.icg_structure import icg_connections
    mux_sources = gating_rtl_sources or {}
    mux_evidence = {}
    gating = list(gating)
    gate_counts = Counter(g.get('id') for g in gating if isinstance(g, dict) and isinstance(g.get('id'), str))
    for gid in mux_sources:
        if not gate_counts[gid]:
            diagnostics.append(dict(code='gating_source_scope_or_conflict', id=gid))
    scoped_gating = []
    for item in gating:
        if (isinstance(item, dict) and (item.get("snapshot"), item.get("profile"), item.get("mode"))
                == (snapshot, profile, mode) and isinstance(item.get("sourceRef"), str)
                and item["sourceRef"].strip()):
            item = dict(item)
            gid = item.get('id')
            if isinstance(gid, str) and gid in mux_sources:
                source = mux_sources[gid]
                if (gate_counts[gid] != 1 or item.get('kind') not in ('clock_mux', 'icg') or not isinstance(source, dict)
                        or (source.get('snapshot'), source.get('profile'), source.get('mode')) != (snapshot, profile, mode)
                        or not item.get('outputRef') or source.get('outputRef') != item['outputRef']
                        or not isinstance(source.get('sourceRef'), str) or not source['sourceRef'].strip()
                        or any(k in item for k in ('rtlSelect', 'rtlGlitchFreeStructure', 'rtlEnable', 'rtlTestEnable'))):
                    diagnostics.append(dict(code='gating_source_scope_or_conflict', id=gid))
                    item.pop('rtlSelect', None)
                    item.pop('rtlGlitchFreeStructure', None)
                    item.pop('rtlEnable', None)
                    item.pop('rtlTestEnable', None)
                elif (not isinstance(source.get('text'), str) or len(source['text']) > 1024 * 1024
                      or hashlib.sha256(source['text'].encode('utf8')).hexdigest() != source.get('contentHash')):
                    diagnostics.append(dict(code='gating_source_hash_mismatch', id=gid))
                elif item['kind'] == 'clock_mux':
                    observation = clock_mux_structure(source['text'], module=source.get('module'),
                                                      output_signal=source.get('outputSignal'))
                    inputs = item.get('clockInputs')
                    input_match = ('unknown' if inputs is None or observation['status'] != 'candidate' else
                                   'match' if inputs == observation['inputSignals'] else 'mismatch')
                    mux_evidence[gid] = dict(observation, sourceRef=source['sourceRef'], inputMatch=input_match)
                    if input_match == 'mismatch':
                        diagnostics.append(dict(code='gating_clock_inputs_mismatch', id=gid))
                    if observation['status'] == 'candidate':
                        item['rtlSelect'] = observation['select']
                else:
                    observation = icg_connections(source['text'], module=source.get('module'),
                        instance=source.get('instance'), cell_type=source.get('cellType'),
                        ports=source.get('ports'), output_signal=source.get('outputSignal'))
                    clock_match = ('unknown' if 'clockInput' not in item or observation['status'] != 'candidate' else
                                   'match' if item['clockInput'] == observation['signals']['clock'] else 'mismatch')
                    mux_evidence[gid] = dict(observation, sourceRef=source['sourceRef'], clockInputMatch=clock_match)
                    if clock_match == 'mismatch':
                        diagnostics.append(dict(code='gating_clock_input_mismatch', id=gid))
                    if observation['status'] == 'candidate':
                        item['rtlEnable'] = observation['signals']['enable']
                        item['rtlTestEnable'] = observation['signals']['testEnable']
            scoped_gating.append(item)
        else:
            diagnostics.append(dict(code="gating_scope_or_source_unknown",
                                    id=item.get("id") if isinstance(item, dict) else None))
    # Evidence is reconciled by the existing rule against each crossing's scope.
    result = clock_reset_domain.analyze(dict(clocks=clocks, relations=relations, crossings=crossings,
                                             resets=resets, gating=scoped_gating, evidence=list(evidence)))
    for gate in result['gating']:
        observation = mux_evidence.get(gate['id']) if isinstance(gate['id'], str) else None
        if not observation:
            continue
        if observation.get('inputMatch') == 'mismatch' or observation.get('clockInputMatch') == 'mismatch':
            gate['status'] = 'unknown'
            gate['diagnostics'].append(dict(code='clock_input_mismatch', message='RTL clock input differs from specification'))
        if observation.get('cellSemantics') == 'caller_supplied':
            gate['status'] = 'unknown'
            gate['diagnostics'].append(dict(code='cell_semantics_unverified',
                                            message='ICG port roles require cell-library verification'))
    diagnostics.extend(references['findings'])
    return dict(result, status="candidate", snapshot=snapshot, profile=profile, mode=mode,
                rtlStructureEvidence=structural_evidence, resetStructureEvidence=reset_evidence,
                pulseSamplingEvidence=pulse_evidence,
                gatingStructureEvidence=mux_evidence, reconvergenceStructureEvidence=reconvergence_evidence,
                rejected=loaded["rejected"], diagnostics=diagnostics, safety="not_proven", approved=False)
