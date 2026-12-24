"""Information-architecture view models (GUI-003 candidate: IA-T27/T30/T32/T34).

Pure functions. Nothing is inferred: an unfinished search never reports
"absent", hidden relations are counted, and independent states stay separate.
"""

SEARCH_SCOPES = ("all", "current-ip", "current-document", "current-work")
SEARCH_KINDS = ("id", "text", "signal", "path", "status")
STATE_AXES = ("spec", "rtl", "semantic", "pattern", "checker", "run", "result",
              "freshness", "approval")
STATE_VALUES = ("undefined", "unprocessed", "not-run", "not-applicable",
                "undecidable", "conflict", "fail", "pass", "ok")
_SYMBOL = {"undefined": "?", "unprocessed": "-", "not-run": "o", "not-applicable": "/",
           "undecidable": "~", "conflict": "!", "fail": "x", "pass": "+", "ok": "+"}


def search_summary(scope, kind, hits, complete, limit=None, unindexed=0, total_hits=None):
    """Result header. zeroHitsMeansAbsent is true only for a complete, bounded-free search."""
    if scope not in SEARCH_SCOPES or kind not in SEARCH_KINDS:
        raise ValueError("unknown search scope or kind")
    shown = len(hits)
    truncated = (limit is not None and shown >= limit
                 and (total_hits is None or total_hits > shown))
    if total_hits is not None and total_hits < shown:
        raise ValueError("totalHits smaller than shown hits")
    caveats = []
    if not complete:
        caveats.append("incomplete")
    if truncated:
        caveats.append("limit-reached")
    if unindexed:
        caveats.append("unindexed-range")
    return dict(scope=scope, kind=kind, shown=shown, totalHits=total_hits,
                unindexedCount=unindexed, caveats=caveats,
                zeroHitsMeansAbsent=shown == 0 and not caveats)


def relation_view(selected_id, relations, max_visible):
    """Center on the selection; report hidden relations. Candidates stay candidates."""
    if max_visible < 0:
        raise ValueError("maxVisible must be >= 0")
    mine = [r for r in relations if selected_id in (r.get("from"), r.get("to"))]
    mine.sort(key=lambda r: (r.get("approval") != "approved", r["id"]))
    visible = mine[:max_visible]
    return dict(selected=selected_id, visible=[dict(r) for r in visible],
                hiddenCount=len(mine) - len(visible),
                candidateCount=sum(1 for r in mine if r.get("approval") != "approved"))


def state_board(states):
    """states: {axis: value}. Each axis is kept apart; there is no overall PASS."""
    out = []
    for axis in STATE_AXES:
        value = states.get(axis, "undefined")
        if value not in STATE_VALUES:
            raise ValueError("unknown state %r for %s" % (value, axis))
        out.append(dict(axis=axis, value=value, symbol=_SYMBOL[value]))
    extra = set(states) - set(STATE_AXES)
    if extra:
        raise ValueError("unknown axes: %s" % sorted(extra))
    return out


def filtered_coverage(numerator, denominator, filtered_numerator, filtered_denominator,
                      provisional=False):
    """Whole and filtered denominators are reported separately (IA-T33/T34)."""
    for n, d in ((numerator, denominator), (filtered_numerator, filtered_denominator)):
        if n < 0 or d < 0 or n > d:
            raise ValueError("invalid numerator/denominator")
    if filtered_denominator > denominator:
        raise ValueError("filtered denominator exceeds whole denominator")
    return dict(whole=dict(numerator=numerator, denominator=denominator),
                filtered=dict(numerator=filtered_numerator, denominator=filtered_denominator),
                provisional=bool(provisional), remaining=denominator - numerator)
