"""SEC-025 common coverage metric contract (candidate, docs not changed).

Counts are always recomputed from ID sets; input ratios are never trusted and
unlike axes are never averaged. Candidate contract: see issue #622.
"""
import hashlib
import json
from fractions import Fraction

FAMILIES = {"COV-%03d" % i for i in range(1, 25)}
DENOMINATOR_STATES = ("FIXED", "PROVISIONAL", "UNKNOWN", "SUPERSEDED")
VALID_PROCESS_STATES = {"COMPLETE"}
FORBIDDEN_EXCLUSION_REASONS = {"unparsed", "timeout", "ai_undecidable", "budget", "low_severity"}
FORMAL_OUTCOMES = {"SAT", "UNSAT", "UNKNOWN", "TIMEOUT", "NOT_RUN"}
_STATE_RANK = {"FIXED": 0, "PROVISIONAL": 1, "UNKNOWN": 2}
_DEF_KEYS = ("family", "metricId", "scopeId", "policyRevision", "expectedSetRef", "aggregationRevision")


def set_digest(ids):
    raw = json.dumps(sorted(set(ids)), separators=(",", ":"), ensure_ascii=False)
    return "sha256-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def duplicates(ids):
    seen, dup = set(), set()
    for i in ids:
        (dup if i in seen else seen).add(i)
    return sorted(dup)


def valid_result_ids(results, current_revision):
    """Only COMPLETE results of the current revision count; PARTIAL/FAILED/STALE/old do not."""
    return [r["id"] for r in results
            if r.get("processState") in VALID_PROCESS_STATES and r.get("revision") == current_revision]


def ratio_of(numerator, denominator, denominator_state):
    if denominator_state in ("UNKNOWN", "SUPERSEDED") or not denominator:
        return None
    return float(Fraction(numerator, denominator))


def display_percent(numerator, denominator):
    """Rounded to 2 decimals, but capped below 100% while items remain."""
    if not denominator:
        return None
    hundredths = (numerator * 20000 + denominator) // (2 * denominator)
    if numerator < denominator:
        hundredths = min(hundredths, 9999)
    return "%d.%02d%%" % (hundredths // 100, hundredths % 100)


def check_exclusions(exclusions, expected):
    ids, expected = set(), set(expected)
    for x in exclusions:
        if not all(x.get(k) for k in ("id", "reason", "sourceRef", "rule", "revision", "approver")):
            raise ValueError("exclusion needs reason, source, rule, revision, approver: %r" % (x,))
        if x["reason"] in FORBIDDEN_EXCLUSION_REASONS:
            raise ValueError("reason %r cannot justify exclusion" % x["reason"])
        if x["id"] not in expected or x["id"] in ids:
            raise ValueError("unknown or duplicate exclusion: %r" % x["id"])
        ids.add(x["id"])
    return ids


def metric_snapshot(definition, expected, valid, approved=(), exclusions=(),
                    denominator_state="FIXED", upstream_blockers=(), empty_justification=None):
    if definition.get("family") not in FAMILIES:
        raise ValueError("unknown metric family %r" % definition.get("family"))
    if denominator_state not in DENOMINATOR_STATES:
        raise ValueError("unknown denominator state %r" % denominator_state)
    for key in _DEF_KEYS:
        if not definition.get(key):
            raise ValueError("%s is required" % key)
    expected, valid, approved = list(expected), list(valid), list(approved)
    upstream_blockers = tuple(upstream_blockers)
    E, V, A = set(expected), set(valid), set(approved)
    excluded = check_exclusions(exclusions, E)
    if not E and denominator_state == "FIXED" and not empty_justification:
        raise ValueError("empty FIXED expected set needs justification and approval")
    den = None if denominator_state == "UNKNOWN" else len(E)
    done = E & V
    snap = dict(
        definition, expectedSetDigest=set_digest(E), denominatorState=denominator_state,
        denominator=den, numerator=len(done) if den is not None else None,
        remaining=len(E - V) if den is not None else None,
        completionRemaining=len(E - (A | excluded)) if den is not None else None,
        excludedApproved=len(excluded), originalDenominator=den,
        approved=len(E & A), approvedOfProcessed=len(E & A & V),
        unprocessedIds=sorted(E - V), unexpectedIds=sorted(V - E),
        unprocessedApprovedIds=sorted((E & A) - V), unexpectedApprovedIds=sorted(A - E),
        duplicateExpected=duplicates(expected), duplicateResults=duplicates(valid),
        upstreamBlockers=sorted(upstream_blockers),
        referenceOnly=denominator_state == "PROVISIONAL",
        complete=denominator_state == "FIXED" and not (E - V) and not upstream_blockers
                 and not (V - E) and not (A - V) and not (A - E)
                 and not duplicates(expected) and not duplicates(valid),
    )
    snap["ratio"] = ratio_of(len(done), len(E), denominator_state)
    snap["display"] = display_percent(len(done), len(E)) if snap["ratio"] is not None else None
    snap["approvedRatio"] = ratio_of(len(E & A), len(E), denominator_state)
    snap["approvedOfProcessedRatio"] = ratio_of(len(E & A & V), len(done), denominator_state)
    applicable = E - excluded
    snap["applicableRatio"] = (ratio_of(len(applicable & V), len(applicable), denominator_state)
                               if excluded else None)
    return snap


def verify_snapshot(snap, expected, valid, approved=(), *, exclusions=(), upstream_blockers=()):
    """Full recomputation; returns names of fields that disagree with the stored snapshot."""
    fresh = metric_snapshot({k: snap[k] for k in _DEF_KEYS}, expected, valid, approved,
                            denominator_state=snap["denominatorState"], exclusions=exclusions,
                            upstream_blockers=upstream_blockers, empty_justification="recheck")
    return [k for k in ("expectedSetDigest", "denominator", "numerator", "remaining", "completionRemaining", "ratio",
                        "display", "approved", "approvedOfProcessed", "approvedRatio",
                        "approvedOfProcessedRatio", "excludedApproved", "applicableRatio",
                        "unprocessedIds", "unexpectedIds", "unprocessedApprovedIds", "unexpectedApprovedIds",
                        "duplicateExpected", "duplicateResults",
                        "upstreamBlockers", "referenceOnly", "complete")
            if fresh[k] != snap.get(k)]


def rollup(groups, definition):
    """groups: {id: {scope, policyRevision, expected, valid, state, blockers}}.
    A shared obligation is counted once (ID-set union); ratios are never averaged."""
    scopes = {(g["scope"], g["policyRevision"]) for g in groups.values()}
    if len(scopes) > 1:
        raise ValueError("incompatible scope/policy in rollup: %r" % sorted(scopes))
    E, V, A, unexpected, blockers, state = set(), set(), set(), set(), set(), "FIXED"
    for g in groups.values():
        if g.get("state", "FIXED") not in _STATE_RANK:
            raise ValueError("superseded or unknown group cannot be rolled up")
        local_expected = set(g["expected"])
        local_valid = set(g["valid"])
        E |= local_expected
        V |= local_valid & local_expected
        A |= set(g.get("approved", ())) & local_expected
        unexpected |= local_valid - local_expected
        blockers |= set(g.get("blockers", ()))
        if _STATE_RANK[g.get("state", "FIXED")] > _STATE_RANK[state]:
            state = g["state"]
    result = metric_snapshot(definition, E, V, A, denominator_state=state,
                             upstream_blockers=blockers, empty_justification="rollup")
    result["unexpectedGroupResults"] = sorted(unexpected)
    if unexpected:
        result["complete"] = False
    return result


def filtered_view(overall, subset_ids, valid):
    """Filtering reports its own counts; the overall denominator stays untouched."""
    subset, valid = set(subset_ids), set(valid)
    return dict(overall=dict(numerator=overall["numerator"], denominator=overall["denominator"]),
                filtered=dict(numerator=len(subset & valid), denominator=len(subset),
                              remainingIds=sorted(subset - valid)))


def compare_versions(old, new):
    oe, ne = set(old["expected"]), set(new["expected"])
    return dict(added=sorted(ne - oe), removed=sorted(oe - ne), denominatorDelta=len(ne) - len(oe),
                inheritedApprovals=[], note="approvals and PASS are not inherited")


def formal_summary(outcomes):
    """SAT/UNSAT mean different things per query kind: report 'decided', not 'proved'."""
    bad = set(outcomes.values()) - FORMAL_OUTCOMES
    if bad:
        raise ValueError("unknown outcomes %r" % sorted(bad))
    n = len(outcomes)
    counts = {k: sum(1 for v in outcomes.values() if v == k) for k in sorted(FORMAL_OUTCOMES)}
    executed = n - counts["NOT_RUN"]
    decided = counts["SAT"] + counts["UNSAT"]
    return dict(total=n, counts=counts, executed=executed, decided=decided,
                executedRatio=ratio_of(executed, n, "FIXED"), decidedRatio=ratio_of(decided, n, "FIXED"))


def combination_obligations(case_ids, outputs):
    return ["%s|%s" % (c, o) for c in case_ids for o in outputs]
