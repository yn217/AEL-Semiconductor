"""Bridge candidate clock/reset records to the existing §8.2 analysis rules.

RTL observations are supplied separately and must carry the same scope.
Structural comparisons and tool evidence never establish CDC safety.
"""
from . import clock_reset_model, clock_reset_domain

_CROSSING_FACTS = ("rtlStages", "structure", "width", "synchronizers", "reconvergence")
_RESET_FACTS = ("targetClockRunning", "targetClockStates", "targetEdge")


def analyze_clock_reset_records(records, *, snapshot, profile, mode, rtl_facts=None,
                                gating=(), evidence=()):
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile, mode)):
        return dict(status="unknown", reason="snapshot, profile and mode required")
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot, profile)
    rtl_facts = rtl_facts or {}
    diagnostics = []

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
                rejected=loaded["rejected"], diagnostics=diagnostics, safety="not_proven", approved=False)
