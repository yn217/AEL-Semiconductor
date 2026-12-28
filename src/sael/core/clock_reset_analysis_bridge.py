"""Bridge candidate clock/reset records to the existing §8.2 analysis rules.

RTL observations are supplied separately and must carry the same scope.
Structural comparisons and tool evidence never establish CDC safety.
"""
import hashlib
from collections import Counter

from . import clock_reset_model, clock_reset_domain

_CROSSING_FACTS = ("rtlStages", "structure", "width", "synchronizers", "reconvergence")
_RESET_FACTS = ("targetClockRunning", "targetClockStates", "targetEdge")


def analyze_clock_reset_records(records, *, snapshot, profile, mode, rtl_facts=None,
                                rtl_sources=None, reset_rtl_sources=None, gating=(), evidence=()):
    """Analyze scoped records and optional RTL source candidates.

    Each rtl_sources entry is keyed by crossing ID and supplies text,
    contentHash, sourceRef, snapshot, profile, mode, sourceEndpoint,
    destinationEndpoint, module, sourceSignal, destinationSignal and clockSignal.
    Source text must match the supplied artifact hash. Stage spans are returned
    in rtlStructureEvidence as original UTF-8 byte offsets.
    reset_rtl_sources maps reset IDs to lists of scoped source entries with
    resetRef, targetClockRef, module, clockSignal, resetSignal and stageSignal.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile, mode)):
        return dict(status="unknown", reason="snapshot, profile and mode required")
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot, profile)
    rtl_facts = dict(rtl_facts or {})
    diagnostics = []
    structural_evidence = {}
    reset_evidence = {}
    # Explicit source text is analyzed independently of declared transfer kind.
    # Never combine competing observations for the same crossing silently.
    from sael.analysis.clock_reset_rtl_structure import synchronizer_stages
    crossing_records = {r['id']: r for r in loaded['records'] if r['kind'] == 'CrossingIntent'}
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
            if isinstance(record.get("modeRefs"), list) and mode in record["modeRefs"]:
                clocks.append(dict(clockRef=record["clockRef"], modeRefs=[mode]))
        elif kind == "ClockRelation" and record.get("mode") == mode:
            relations.append({k: record[k] for k in ("a", "b", "relation", "mode")})
        elif kind == "CrossingIntent":
            crossings.append(dict(id=record["id"], transferKind=record["transferKind"],
                                  specStages=record["stages"],
                                  snapshot=snapshot, profile=profile, mode=mode,
                                  **facts(record, _CROSSING_FACTS)))
        elif kind == "ResetDomain":
            resets.append(dict(signalRef=record["signalRef"], syncStages=record["syncStages"],
                               targetClockRefs=record["targetClockRefs"], deassertion=record["deassertion"],
                               **facts(record, _RESET_FACTS)))
    scoped_gating = []
    for item in gating:
        if (isinstance(item, dict) and (item.get("snapshot"), item.get("profile"), item.get("mode"))
                == (snapshot, profile, mode) and isinstance(item.get("sourceRef"), str)
                and item["sourceRef"].strip()):
            scoped_gating.append(item)
        else:
            diagnostics.append(dict(code="gating_scope_or_source_unknown",
                                    id=item.get("id") if isinstance(item, dict) else None))
    # Evidence is reconciled by the existing rule against each crossing's scope.
    result = clock_reset_domain.analyze(dict(clocks=clocks, relations=relations, crossings=crossings,
                                             resets=resets, gating=scoped_gating, evidence=list(evidence)))
    return dict(result, status="candidate", snapshot=snapshot, profile=profile, mode=mode,
                rtlStructureEvidence=structural_evidence, resetStructureEvidence=reset_evidence,
                rejected=loaded["rejected"], diagnostics=diagnostics, safety="not_proven", approved=False)
