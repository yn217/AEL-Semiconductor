"""EXT-111 candidate event references, isolated from the product contract."""
from collections import Counter
import re

from interaction_cases import event_order, expectation_events

PHASES = {"pre_sample": "pre", "sampled": "sample", "post_update": "post",
          "pre": "pre", "sample": "sample", "post": "post"}
CANONICAL = {"pre": "pre_sample", "sample": "sampled", "post": "post_update"}


def record_events(steps, expectations):
    """Record only explicit domain, local edge and phase. Missing data stays unknown."""
    step_counts = Counter(s["id"] for s in steps if isinstance(s.get("id"), str) and s["id"])
    event_counts = Counter(e["id"] for e in expectations if isinstance(e.get("id"), str) and e["id"])
    by_step = {s["id"]: s for s in steps if isinstance(s.get("id"), str) and s["id"]}
    records = []
    for item in expectations:
        eid, ref, phase = item.get("id"), item.get("stepRef"), item.get("phase")
        refs = item.get("sourceAnchorRefs", [])
        refs_valid = isinstance(refs, list) and all(isinstance(ref, str) and ref for ref in refs)
        record = dict(id=eid, event=None, status="unknown", reason=None,
                      sourceAnchorRefs=list(refs) if refs_valid else [])
        records.append(record)
        if not refs_valid:
            record["reason"] = "source_refs_invalid"
            continue
        if not isinstance(eid, str) or not eid or event_counts[eid] != 1:
            record["reason"] = "event_id_missing_or_ambiguous"
            continue
        if not isinstance(ref, str) or step_counts[ref] != 1:
            record["reason"] = "step_missing_or_ambiguous"
            continue
        step = by_step[ref]
        if (not isinstance(step.get("domainRef"), str) or not step["domainRef"]
                or type(step.get("edge")) is not int or step["edge"] < 0):
            record["reason"] = "domain_or_edge_unknown"
            continue
        if not isinstance(phase, str) or phase not in PHASES:
            record["reason"] = "phase_unknown"
            continue
        # A step's edge does not establish an absolute time for each phase.
        tick = item.get("absoluteTick")
        if "absoluteTick" in item and (not isinstance(tick, str) or not re.fullmatch(r"0|[1-9][0-9]*", tick)):
            record["reason"] = "absolute_tick_invalid"
            continue
        normalized = PHASES[phase]
        event = expectation_events([step], [dict(id=eid, stepRef=ref, phase=normalized)])[eid]
        record.update(status="recorded", reason=None,
                      event=dict(domainRef=event["domainRef"], localEdge=event["edge"], phase=CANONICAL[normalized]))
        if tick is not None:
            record["event"]["absoluteTick"] = tick
    return records


def compare_records(left, right):
    """Compare only recorded local coordinates. No cross-domain tick mapping is assumed."""
    if not left or not right or left.get("status") != "recorded" or right.get("status") != "recorded":
        return dict(order="unknown", reason="event_unrecorded")

    def coordinate(record):
        event = record["event"]
        return dict(domainRef=event["domainRef"], edge=event["localEdge"], phase=PHASES[event["phase"]])

    return event_order(coordinate(left), coordinate(right))
