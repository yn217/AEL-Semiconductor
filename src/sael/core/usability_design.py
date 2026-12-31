"""Descriptive study-design checks for GUI-028 paired observations."""
from collections import Counter, defaultdict


def analyze_design(design, assigned, attempts, evaluation):
    """Check declared counterbalancing and fixture equivalence without exposing IDs."""
    import re
    ident = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")

    def identifier(value):
        return isinstance(value, str) and bool(ident.fullmatch(value))

    if not isinstance(design, dict) or set(design) != {"baseline", "candidate", "participants", "sessions", "equivalenceReview"}:
        raise ValueError("Invalid study design")
    a, b = design["baseline"], design["candidate"]
    if not identifier(a) or not identifier(b) or a == b or not identifier(design["equivalenceReview"]):
        raise ValueError("Study conditions and equivalence review required")
    if not isinstance(design["participants"], list) or not isinstance(design["sessions"], list):
        raise ValueError("Study design lists required")
    participants = {}
    for p in design["participants"]:
        if not isinstance(p, dict) or set(p) != {"participantId", "experience", "input", "layout", "assistance"}:
            raise ValueError("Invalid participant strata")
        pid = p["participantId"]
        if not isinstance(pid, str) or not re.fullmatch(r"P[0-9]{2,12}", pid) or pid in participants:
            raise ValueError("Invalid or duplicate study pseudonym")
        if not all(identifier(p[k]) for k in ("experience", "input", "layout", "assistance")):
            raise ValueError("Invalid study strata")
        participants[pid] = p
    sessions = {}
    positions = set()
    for row in design["sessions"]:
        if not isinstance(row, dict) or set(row) != {"participantId", "taskId", "condition", "position", "fixtureId", "equivalenceGroup"}:
            raise ValueError("Invalid study session")
        key = tuple(row[k] for k in ("participantId", "taskId", "condition"))
        pos = row["position"]
        if (not all(isinstance(k, str) for k in key) or key not in assigned or key in sessions or
            key[0] not in participants or key[2] not in (a, b) or type(pos) is not int or pos < 1 or
            (key[0], pos) in positions or not identifier(row["fixtureId"]) or not identifier(row["equivalenceGroup"])):
            raise ValueError("Invalid, duplicate or unassigned study session")
        positions.add((key[0], pos))
        sessions[key] = row
    pairs = defaultdict(dict)
    for key in assigned:
        if key[2] in (a, b):
            pairs[key[:2]][key[2]] = sessions.get(key)
    orders = Counter()
    problems = Counter()
    strata = defaultdict(list)
    for (pid, tid), pair in pairs.items():
        if a not in pair or b not in pair or not pair[a] or not pair[b]:
            problems["missingSession"] += 1
            continue
        left, right = pair[a], pair[b]
        if left["equivalenceGroup"] != right["equivalenceGroup"] or left["fixtureId"] == right["fixtureId"]:
            problems["fixtureEquivalenceUnconfirmed"] += 1
            continue
        order = "AB" if left["position"] < right["position"] else "BA"
        orders[order] += 1
        for dimension in ("experience", "input", "layout", "assistance"):
            strata[dimension, participants[pid][dimension]].append((pid, tid))
        strata["order", order].append((pid, tid))
    reports = []
    for (dimension, value), keys in sorted(strata.items()):
        records = []
        for pid, tid in keys:
            for condition in (a, b):
                attempt = attempts.get((pid, tid, condition), {})
                if attempt.get("status") == "COMPLETED" and "time" in attempt:
                    records.append(dict(participantId=pid, taskId=tid, condition=condition, value=attempt["time"]["total"]))
        comparison = evaluation.paired_comparison(records, a, b)
        reports.append(dict(dimension=dimension, value=value, assignedPairs=len(keys), comparison=comparison))
    return dict(orderCounts=dict(orders), problems=dict(problems), strata=reports,
                equivalenceReview=design["equivalenceReview"],
                interpretation="Declared fixture equivalence and order only; counterbalancing is not independently verified.")
