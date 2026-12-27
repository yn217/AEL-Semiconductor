"""docs/47 §9.2 order checks over an observed/declared event list. Only orderings passed in are checked; nothing is
filled from a general power-control sequence, and missing grounds are reported as unknown rather than as a verdict."""
from power_contract import IN_FLIGHT, find_cycles
from collections import Counter


def check_sequence(events, rules):
    """Findings (each with a basis naming the stated rule) for events that violate a stated `before` pair."""
    ids = [e.get("id") for e in events]
    edges = [dict(before=first, after=then) for first, then in rules.get("before", [])]
    cycles = find_cycles(edges)
    findings = [dict(code="ORDER_CYCLE", cycle=cycle) for cycle in cycles]
    cyclic = {node for cycle in cycles for node in cycle}
    counts = Counter(ids)
    for first, then in rules.get("before", []):
        basis = dict(before=first, after=then)
        if first in cyclic or then in cyclic:
            continue
        if then not in ids:
            continue
        if counts[first] > 1 or counts[then] > 1:
            findings.append(dict(code="EVENT_OCCURRENCE_UNKNOWN", basis=basis))
            continue
        if first not in ids:
            findings.append(dict(code="MISSING_BEFORE", basis=basis))
        elif ids.index(then) < ids.index(first):
            findings.append(dict(code="ORDER_VIOLATION", basis=basis))
    return dict(findings=findings)


def check_isolation_before_off(events):
    return check_sequence(events, dict(before=[("isolate", "power_off")]))


def check_accept_after_restore(events):
    return check_sequence(events, dict(before=[("restore", "accept")]))


def split_retention(records, retained, non_retained):
    """Keep retained and non-retained targets apart; contradictions and ungrounded claims are findings."""
    declared = {r.get("targetRef") for r in records if r.get("kind") == "Retention"}
    findings = [dict(code="RETENTION_CONFLICT", target=t) for t in retained if t in non_retained]
    findings += [dict(code="RETAINED_NOT_DECLARED", target=t) for t in retained if t not in declared]
    findings += [dict(code="NON_RETAINED_HAS_RETENTION", target=t) for t in non_retained if t in declared]
    return dict(retained=list(retained), non_retained=list(non_retained), findings=findings)


def in_flight_expectation(spec):
    """drain/abort/hold are judged individually; an absent value is unknown and never defaulted."""
    per = {name: ("specified" if spec.get(name) else "unknown") for name in ("drain", "abort", "hold")}
    return dict(status="specified" if "specified" in per.values() else "unknown", items=per)
