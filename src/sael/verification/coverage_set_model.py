"""Set-based coverage metric aggregation (GUI-017 section 3).

E=expected, V=valid(processed), A=approved, X=approved exclusions. All values
are stable-ID collections; hierarchy aggregation unions ID sets, never averages
rates. The original denominator E is never shrunk by exclusions.
"""
from collections import Counter

DENOMINATOR_STATES = {"FIXED", "PROVISIONAL", "UNKNOWN", "SUPERSEDED"}
METRIC_IDS = (
    "Document", "PhysicalUnit", "Source", "Perspective", "Extraction", "SourceMapping",
    "Evidence", "NegativeDecision", "IndependentPass", "DifferenceReview", "OmissionReview",
    "Reference", "SemanticGraph", "Condition", "Combination", "Boundary", "Sequence",
    "StateTransition", "FormalCheck", "FindingResolution", "RTLMapping", "Verification",
    "Checker", "Execution",
)


def _ratio(num, den, state):
    if state not in ("FIXED", "PROVISIONAL") or not den:
        return None
    return num / den


def metric(metric_id, definition_version, snapshot, profile, scope, expected, valid,
           approved, excluded=(), denominator_state="FIXED", basis=None, as_of=None):
    if metric_id not in METRIC_IDS:
        raise ValueError("unknown metricId: %r" % (metric_id,))
    if denominator_state not in DENOMINATOR_STATES:
        raise ValueError("invalid denominatorState: %r" % (denominator_state,))
    counts = [Counter(c) for c in (expected, valid, approved, excluded)]
    E, V, A, X = (set(c) for c in counts)
    dup = sorted({k for c in counts for k, n in c.items() if n > 1})
    return dict(
        metricId=metric_id, definitionVersion=definition_version, snapshot=snapshot,
        profile=profile, scope=scope, denominatorState=denominator_state,
        basis=basis, asOf=as_of, expected=len(E), valid=len(E & V), approved=len(E & A),
        excluded=len(E & X), duplicateIds=dup,
        unprocessed=sorted(E - V), remaining=sorted(E - (A | X)),
        unexpected=sorted(V - E),
        processedRate=_ratio(len(E & V), len(E), denominator_state),
        approvedRate=_ratio(len(E & A), len(E), denominator_state),
        approvedOfProcessedRate=_ratio(len(E & V & A), len(E & V), denominator_state),
        sets=dict(E=sorted(E), V=sorted(V), A=sorted(A), X=sorted(X)),
    )


def combine(metrics):
    """Union ID sets of metrics sharing metric, definition, snapshot and profile."""
    metrics = list(metrics)
    if not metrics:
        raise ValueError("nothing to combine")
    keys = {(m["metricId"], m["definitionVersion"], m["snapshot"], m["profile"]) for m in metrics}
    if len(keys) != 1:
        raise ValueError("refusing to combine different metric, version, snapshot or profile")
    states = {m["denominatorState"] for m in metrics}
    if len(states) == 1:
        state = states.pop()
    elif "UNKNOWN" in states:
        state = "UNKNOWN"
    else:
        state = "PROVISIONAL"
    mid, version, snapshot, profile = keys.pop()
    u = {k: set().union(*(m["sets"][k] for m in metrics)) for k in "EVAX"}
    return metric(mid, version, snapshot, profile, [m["scope"] for m in metrics],
                  u["E"], u["V"], u["A"], u["X"], state)


def filtered(m, predicate):
    """Filtered view reported alongside (never replacing) the whole metric."""
    s = m["sets"]

    def keep(ids):
        return [i for i in ids if predicate(i)]

    sub = metric(m["metricId"], m["definitionVersion"], m["snapshot"], m["profile"],
                 m["scope"], keep(s["E"]), keep(s["V"]), keep(s["A"]), keep(s["X"]),
                 m["denominatorState"])
    return dict(whole=m, filtered=sub)
