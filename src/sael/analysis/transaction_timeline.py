"""Transaction timeline time model (docs/74 §6.1, TIME-D02/D03). CANDIDATE contract: no schema/API/DB/GUI link.

Nothing is inferred: localEdge values of different domains are never compared, absolute times with a different unit or
base are never ordered, and no ordering rule between events is assumed. Undecidable comparisons return 'unknown'.
"""

EVENT_KINDS = ("request", "accept", "start", "complete", "response", "stall", "retry", "abort", "reset")
from collections import Counter
from bisect import bisect_left, bisect_right
import re
ORIGINS = ("expected", "observed", "solver_candidate")
REQUIRED = ("id", "transactionRef", "instanceRef", "domainRef", "eventKind", "origin")
OPTIONAL = ("localEdge", "phase", "absoluteTime", "artifactRef")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _int(value):
    return type(value) is int


def check_absolute_time(value):
    if not isinstance(value, dict):
        return ["absolute_time_not_object"]
    codes = []
    if not _int(value.get("tick")) or value["tick"] < 0:
        codes.append("tick_not_nonnegative_integer")
    for key in ("unit", "base"):
        if not _text(value.get(key)):
            codes.append(f"{key}_missing")
    return codes


def check_event(event):
    """Finding codes for one TimelineEvent; empty when it satisfies docs/74 §6.1."""
    if not isinstance(event, dict):
        return ["event_not_object"]
    codes = [f"{k}_missing" for k in REQUIRED if not _text(event.get(k))]
    if _text(event.get("eventKind")) and event["eventKind"] not in EVENT_KINDS:
        codes.append("event_kind_unknown")
    if _text(event.get("origin")) and event["origin"] not in ORIGINS:
        codes.append("origin_unknown")
    if "localEdge" in event and (not _int(event["localEdge"]) or event["localEdge"] < 0):
        codes.append("local_edge_not_nonnegative_integer")
    for key in ("phase", "artifactRef"):
        if key in event and not _text(event[key]):
            codes.append(f"{key}_empty")
    if "absoluteTime" in event:
        codes += [f"absolute_time:{c}" for c in check_absolute_time(event["absoluteTime"])]
    codes += [f"field_unknown:{k}" for k in event if k not in REQUIRED + OPTIONAL]
    return codes


def compare_local_edge(a, b):
    """Order of two events by localEdge. Different domains, or a missing/invalid edge, are 'unknown' (TIME-D02)."""
    if check_event(a) or check_event(b):
        return dict(order="unknown", basis="invalid_event")
    if a["domainRef"] != b["domainRef"]:
        return dict(order="unknown", basis="different_domain")
    if a["instanceRef"] != b["instanceRef"]:
        return dict(order="unknown", basis="different_instance")
    if "localEdge" not in a or "localEdge" not in b:
        return dict(order="unknown", basis="local_edge_missing")
    x, y = a["localEdge"], b["localEdge"]
    return dict(order="before" if x < y else "after" if x > y else "same", basis="same_domain_local_edge")


EVENT_PHASES = ("pre_sample", "sampled", "post_update")


def compare_event_refs(a, b, *, basis="local_edges", tick_context=None):
    """Compare EXT-111 event coordinates without inferring cross-domain order.

    absoluteTick is a canonical decimal string in the shared manifest context.
    Simultaneous edges in different domains have no ordering within the tick.
    """
    def valid(ref):
        return (isinstance(ref, dict) and _text(ref.get("domainRef"))
                and _int(ref.get("localEdge")) and ref["localEdge"] >= 0
                and ref.get("phase") in EVENT_PHASES
                and ("absoluteTick" not in ref or isinstance(ref["absoluteTick"], str)
                     and re.fullmatch(r"0|[1-9][0-9]*", ref["absoluteTick"]) is not None))

    def order(x, y):
        return "before" if x < y else "after" if x > y else "same"

    if not valid(a) or not valid(b):
        return dict(order="unknown", basis="invalid_event_ref")
    same_domain = a["domainRef"] == b["domainRef"]
    if basis == "local_edges":
        if not same_domain:
            return dict(order="unknown", basis="different_domain")
        x = (a["localEdge"], EVENT_PHASES.index(a["phase"]))
        y = (b["localEdge"], EVENT_PHASES.index(b["phase"]))
        return dict(order=order(x, y), basis="local_edge_and_phase")
    if basis != "absolute_ticks":
        return dict(order="unknown", basis="unsupported_basis")
    if not isinstance(tick_context, dict) or not all(_text(tick_context.get(k)) for k in ("unit", "base")):
        return dict(order="unknown", basis="tick_context_missing")
    if "absoluteTick" not in a or "absoluteTick" not in b:
        return dict(order="unknown", basis="tick_missing")
    x, y = ((len(ref["absoluteTick"]), ref["absoluteTick"]) for ref in (a, b))
    if x != y:
        return dict(order=order(x, y), basis="absolute_tick")
    if same_domain and a["localEdge"] == b["localEdge"]:
        return dict(order=order(EVENT_PHASES.index(a["phase"]), EVENT_PHASES.index(b["phase"])),
                    basis="same_edge_phase")
    return dict(order="same_tick", basis="simultaneous_edges")


def compare_absolute_time(a, b):
    """Order of two events by absoluteTime. A different unit or base, or a missing time, is 'unknown' (no conversion)."""
    if check_event(a) or check_event(b):
        return dict(order="unknown", basis="invalid_event")
    if "absoluteTime" not in a or "absoluteTime" not in b:
        return dict(order="unknown", basis="absolute_time_missing")
    x, y = a["absoluteTime"], b["absoluteTime"]
    if (x["unit"], x["base"]) != (y["unit"], y["base"]):
        return dict(order="unknown", basis="unit_or_base_differs")
    return dict(order="before" if x["tick"] < y["tick"] else "after" if x["tick"] > y["tick"] else "same",
                basis="same_unit_and_base")


KINDS = ("TimelineEvent", "TimelineGap", "TimelineCoverage")
VIEW_ANNOTATIONS = ("channelRef", "links")
LINK_KINDS = ("spec", "rtl", "pattern", "wave")


def _stale(rec, snapshot, profile):
    return rec.get("snapshot") != snapshot or rec.get("profile") != profile


def _split_record(rec):
    """Event fields for check_event plus the view-only annotations (channel lane, navigation refs)."""
    event = {k: v for k, v in rec.items() if k not in ("kind", "snapshot", "profile") + VIEW_ANNOTATIONS}
    codes = check_event(event)
    notes = {}
    if "channelRef" in rec:
        if _text(rec["channelRef"]):
            notes["channelRef"] = rec["channelRef"]
        else:
            codes.append("channelRef_empty")
    if "links" in rec:
        links = rec["links"]
        if (isinstance(links, dict) and all(k in LINK_KINDS and _text(v) for k, v in links.items())):
            notes["links"] = links
        else:
            codes.append("links_invalid")
    return event, notes, codes


def _position(event, axis):
    if axis == "cycle":
        return event.get("localEdge")
    absolute = event.get("absoluteTime")
    return absolute["tick"] if absolute else None


def _display_order(event, axis):
    phase = event.get("phase")
    return (_position(event, axis), event["domainRef"], event.get("localEdge", -1),
            EVENT_PHASES.index(phase) if phase in EVENT_PHASES else len(EVENT_PHASES), event["id"])


def _interval_records(records, kind, axis, snapshot, profile):
    out = []
    for r in records:
        if (r.get("kind") == kind and r.get("axis") == axis and not _stale(r, snapshot, profile)
                and _int(r.get("start")) and _int(r.get("end")) and 0 <= r["start"] <= r["end"]):
            out.append(dict(id=r.get("id"), start=r["start"], end=r["end"]))
    return out


def _valid_events(records, snapshot_id, profile_id):
    valid, excluded = [], []
    id_counts = Counter(r.get("id") for r in records if r["kind"] == "TimelineEvent"
                        and not _stale(r, snapshot_id, profile_id) and _text(r.get("id")))
    for rec in (r for r in records if r["kind"] == "TimelineEvent"):
        if _stale(rec, snapshot_id, profile_id):
            excluded.append(dict(id=rec.get("id"), reasons=["stale_snapshot_or_profile"]))
            continue
        if _text(rec.get("id")) and id_counts.get(rec["id"], 0) > 1:
            excluded.append(dict(id=rec.get("id"), reasons=["duplicate_event_id"]))
            continue
        event, notes, codes = _split_record(rec)
        if codes:
            excluded.append(dict(id=rec.get("id"), reasons=codes))
        else:
            valid.append(dict(event, **notes))
    return valid, excluded


class TimelineIndex:
    """Snapshot-local immutable read index, reused across pan and search requests."""

    def __init__(self, snapshot_id, profile_id, records, axis):
        if axis not in ("time", "cycle"):
            raise ValueError("Invalid axis")
        self.snapshot_id, self.profile_id, self.axis = snapshot_id, profile_id, axis
        records = [r for r in records if isinstance(r, dict) and r.get("kind") in KINDS]
        self.present = any(r["kind"] == "TimelineEvent" for r in records)
        valid, self.excluded = _valid_events(records, snapshot_id, profile_id)
        self.reason = None
        if axis == "cycle" and len({e["domainRef"] for e in valid}) > 1:
            self.reason = "multi_domain_cycle_refused"
        elif axis == "cycle" and len({(e["instanceRef"], e["domainRef"]) for e in valid}) > 1:
            self.reason = "multi_instance_cycle_refused"
        bases = {(e["absoluteTime"]["unit"], e["absoluteTime"]["base"]) for e in valid if "absoluteTime" in e}
        if axis == "time" and len(bases) > 1:
            self.reason = "mixed_time_base"
        self.time_base = dict(unit=next(iter(bases))[0], base=next(iter(bases))[1]) if axis == "time" and len(bases) == 1 else None
        self.unplaced, self.groups, self.by_query = [], [], {}
        grouped = {}
        for e in valid:
            pos = _position(e, axis)
            if pos is None:
                self.unplaced.append(e["id"])
            else:
                key = (e["instanceRef"], e.get("channelRef"), e["transactionRef"], e["origin"], e["domainRef"])
                grouped.setdefault(key, []).append(e)
            for key in {e["id"], e["transactionRef"]}:
                self.by_query.setdefault(key, []).append(e)
        for group in grouped.values():
            group.sort(key=lambda e: _display_order(e, axis))
            positions = [_position(e, axis) for e in group]
            active_before, active = [], None
            for i, e in enumerate(group):
                active_before.append(active)
                if e["eventKind"] in ("accept", "start"):
                    active = i
                elif e["eventKind"] in ("complete", "response", "abort", "reset"):
                    active = None
            active_before.append(active)
            self.groups.append((group, positions, active_before))
        for matches in self.by_query.values():
            matches.sort(key=lambda e: (_position(e, axis) is None, _position(e, axis) or 0, e["id"]))
        self.extent = [min(g[1][0] for g in self.groups), max(g[1][-1] for g in self.groups)] if self.groups else None
        self.gaps = sorted(_interval_records(records, "TimelineGap", axis, snapshot_id, profile_id), key=lambda r: r["start"])
        self.coverage = sorted(_interval_records(records, "TimelineCoverage", axis, snapshot_id, profile_id), key=lambda r: r["start"])
        self.interval_starts = [[r["start"] for r in rows] for rows in (self.gaps, self.coverage)]

    def window(self, start, end):
        shown = []
        for group, positions, active_before in self.groups:
            if positions[-1] < start or positions[0] > end:
                continue
            left, right = bisect_left(positions, start), bisect_right(positions, end)
            context = []
            if left:
                active = active_before[left]
                if active is not None and active != left - 1:
                    context.append(group[active])
                context.append(group[left - 1])
            shown.extend(context)
            shown.extend(group[left:right])
            shown.extend(group[right:right + 1])
        shown.sort(key=lambda e: _display_order(e, self.axis))
        intervals = []
        for rows, starts in zip((self.gaps, self.coverage), self.interval_starts):
            intervals.append([r for r in rows[:bisect_right(starts, end)] if r["end"] >= start])
        return shown, intervals[0], intervals[1]


def read_view(snapshot_id, profile_id, records, axis, start, end, *, index=None):
    """Version-pinned window of the timeline (CANDIDATE API, docs/74 6.2)."""
    if axis not in ("time", "cycle"):
        raise ValueError("Invalid axis")
    if not (_int(start) and _int(end)) or not 0 <= start <= end:
        raise ValueError("Invalid range")
    index = index or TimelineIndex(snapshot_id, profile_id, records or [], axis)
    if (index.snapshot_id, index.profile_id, index.axis) != (snapshot_id, profile_id, axis):
        raise ValueError("Timeline index mismatch")
    base = dict(snapshotId=snapshot_id, profileId=profile_id, axis=axis, range=[start, end], extent=None,
                events=[], gaps=[], coverage=[], unplaced=[], excluded=[], verdicts={},
                verdictNote="order verdict source is not specified; shown as unknown")
    if not index.present:
        return dict(base, status="unknown", reason="timeline records are not stated")
    base.update(excluded=index.excluded)
    if index.reason:
        return dict(base, status="unknown", reason=index.reason)
    shown, gaps, coverage = index.window(start, end)
    return dict(base, status="ok", reason=None, events=shown, extent=index.extent, timeBase=index.time_base,
                unplaced=index.unplaced, gaps=gaps, coverage=coverage)


def search_view(snapshot_id, profile_id, records, axis, query, offset=0, limit=100, *, index=None):
    """Find exact event/transaction IDs without downloading the whole timeline."""
    if axis not in ("time", "cycle") or not _text(query) or len(query) > 128:
        raise ValueError("Invalid timeline search")
    if not _int(offset) or offset < 0 or not _int(limit) or not 1 <= limit <= 100:
        raise ValueError("Invalid search page")
    index = index or TimelineIndex(snapshot_id, profile_id, records or [], axis)
    if (index.snapshot_id, index.profile_id, index.axis) != (snapshot_id, profile_id, axis):
        raise ValueError("Timeline index mismatch")
    base = dict(snapshotId=snapshot_id, profileId=profile_id, axis=axis, items=[], total=0, offset=offset)
    if not index.present:
        return dict(base, status="unknown", reason="timeline records are not stated")
    if index.reason:
        return dict(base, status="unknown", reason=index.reason)
    matches = index.by_query.get(query, [])
    items = [dict(id=e["id"], transactionRef=e["transactionRef"], origin=e["origin"], position=_position(e, axis))
             for e in matches[offset:offset + limit]]
    return dict(base, status="ok", reason=None, items=items, total=len(matches))


def make_interval(events, start_ref, end_ref=None):
    """Interval by start/end event references. end_ref None is an explicit open_end (still running); an end_ref that
    names no event is 'missing_end_event' (an observation gap), kept apart from open_end (TIME-D03)."""
    by_id = {}
    duplicates = set()
    for e in events:
        if isinstance(e, dict) and _text(e.get("id")):
            if e["id"] in by_id:
                duplicates.add(e["id"])
            by_id[e["id"]] = e
    if not _text(start_ref) or (end_ref is not None and not _text(end_ref)):
        return dict(state="invalid", basis="invalid_event_ref", startRef=start_ref, endRef=end_ref)
    if start_ref in duplicates or end_ref in duplicates:
        return dict(state="invalid", basis="duplicate_event_id", startRef=start_ref, endRef=end_ref)
    if start_ref not in by_id:
        return dict(state="invalid", basis="missing_start_event", startRef=start_ref)
    if check_event(by_id[start_ref]):
        return dict(state="invalid", basis="invalid_event", startRef=start_ref, endRef=end_ref)
    if end_ref is None:
        return dict(state="open_end", startRef=start_ref, endRef=None)
    if end_ref not in by_id:
        return dict(state="invalid", basis="missing_end_event", startRef=start_ref, endRef=end_ref)
    start, end = by_id[start_ref], by_id[end_ref]
    if check_event(start) or check_event(end):
        return dict(state="invalid", basis="invalid_event", startRef=start_ref, endRef=end_ref)
    if start.get("transactionRef") != end.get("transactionRef") or start.get("instanceRef") != end.get("instanceRef"):
        return dict(state="invalid", basis="different_transaction_or_instance", startRef=start_ref, endRef=end_ref)
    if start["origin"] != end["origin"]:
        return dict(state="invalid", basis="different_origin", startRef=start_ref, endRef=end_ref)
    order = compare_absolute_time(start, end)
    if order["order"] == "unknown":
        order = compare_local_edge(start, end)
    if order["order"] == "unknown":
        basis = "incomparable_domains" if start["domainRef"] != end["domainRef"] else order["basis"]
        return dict(state="unknown", basis=basis, startRef=start_ref, endRef=end_ref)
    if order["order"] == "after":
        return dict(state="invalid", basis="end_before_start", startRef=start_ref, endRef=end_ref)
    return dict(state="closed", startRef=start_ref, endRef=end_ref)
