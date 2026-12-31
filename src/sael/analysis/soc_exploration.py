"""docs/54 9.3: cross-IP combination candidates for SoC consistency (proposed, not approved).

Candidates are generated one per cross-IP combination and registered as 33-35 exploration targets, mapped to
09 obligation refs supplied by the caller. Nothing is inferred: missing data yields `unknown`, an exclusion
needs an explicit reason, and unexplored is never the same as not_applicable.
"""
import hashlib
import json
from itertools import combinations

from exploration_status import completion

CATEGORIES = ("concurrent_operation", "shared_resource", "reset_power_boundary", "address_overlap",
              "backpressure_propagation", "irq_conflict", "configuration_difference")
RESULT_STATUSES = ("proposed", "needs_review", "reviewed", "blocked", "failed", "unknown")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def _text(value, name):
    if not isinstance(value, str) or not value:
        raise ValueError(name + " must be a non-empty string")
    return value


def _list(contract, key):
    value = contract.get(key, [])
    if not isinstance(value, list):
        raise ValueError(key + " must be a list")
    return value


def _unique_ids(items, key):
    ids = [_text(item.get("id"), key + ".id") for item in items]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate id in " + key)


def _make(category, ips, evidence, contract, unknown=()):
    ips = sorted(set(ips))
    if len(ips) < 2:
        raise ValueError("A cross-IP candidate needs at least two distinct IP instances")
    body = dict(category=category, ipRefs=ips, evidence=evidence)
    versions = sorted((b["instanceRef"], b.get("versionDigest")) for b in contract["ipBindings"]
                      if b["instanceRef"] in ips)
    return dict(id="SOCX-" + category + "-" + _digest(body)[:10], category=category, ipRefs=ips,
                evidence=evidence, unknownReasons=sorted(unknown),
                profileRef=contract["profileRef"], snapshotRef=contract["snapshotRef"],
                digest=_digest([body, contract["profileRef"], contract["snapshotRef"], versions]))


def _range(region):
    base, size = region.get("base"), region.get("size")
    if type(base) is int and type(size) is int and base >= 0 and size > 0:
        return base, base + size
    return None


def generate_candidates(contract):
    """Return candidates for every cross-IP combination described by the contract."""
    for key in ("profileRef", "snapshotRef"):
        _text(contract.get(key), key)
    bindings = _list(contract, "ipBindings")
    for b in bindings:
        _text(b.get("instanceRef"), "instanceRef")
    known = {b["instanceRef"] for b in bindings}
    if len(known) != len(bindings):
        raise ValueError("Duplicate IP instance")

    def refs(ids, where):
        for ref in ids:
            if ref not in known:
                raise ValueError("Unknown IP instance in %s: %r" % (where, ref))
        return ids

    out = []
    ops = {}
    for item in _list(contract, "operations"):
        inst = refs([item["instanceRef"]], "operations")[0]
        ops.setdefault(inst, []).append(_text(item["operationRef"], "operationRef"))
    for a, b in combinations(sorted(ops), 2):
        for oa in sorted(ops[a]):
            for ob in sorted(ops[b]):
                out.append(_make("concurrent_operation", [a, b], dict(operations=[[a, oa], [b, ob]]), contract))

    resources = _list(contract, "sharedResources")
    _unique_ids(resources, "sharedResources")
    for res in resources:
        users = sorted(set(refs(res.get("users", []), "sharedResources")))
        for a, b in combinations(users, 2):
            out.append(_make("shared_resource", [a, b], dict(resourceRef=res["id"]), contract))

    for bound in _list(contract, "boundaries"):
        pair = refs([bound["fromRef"], bound["toRef"]], "boundaries")
        if pair[0] == pair[1]:
            raise ValueError("Boundary ends must be different IP instances")
        unknown = [] if bound.get("kind") in ("reset", "power") else ["boundary kind is not reset or power"]
        out.append(_make("reset_power_boundary", pair,
                         dict(boundaryRef=_text(bound.get("id"), "boundary id"), kind=bound.get("kind")),
                         contract, unknown))

    regions = _list(contract, "addressRegions")
    _unique_ids(regions, "addressRegions")
    for ra, rb in combinations(regions, 2):
        a = refs([ra["instanceRef"]], "addressRegions")[0]
        b = refs([rb["instanceRef"]], "addressRegions")[0]
        if a == b:
            continue
        unknown, relation = [], "unknown"
        x, y = _range(ra), _range(rb)
        if x is None or y is None:
            unknown.append("address range is undefined or invalid")
        else:
            relation = "overlap" if x[0] < y[1] and y[0] < x[1] else "disjoint"
        out.append(_make("address_overlap", [a, b],
                         dict(regionRefs=sorted((ra["id"], rb["id"])), rangeRelation=relation), contract, unknown))

    links = _list(contract, "backpressureLinks")
    _unique_ids(links, "backpressureLinks")
    for link in links:
        pair = refs([link["producerRef"], link["consumerRef"]], "backpressureLinks")
        if pair[0] == pair[1]:
            raise ValueError("Backpressure link ends must be different IP instances")
        out.append(_make("backpressure_propagation", pair,
                         dict(linkRef=link["id"], producerRef=link["producerRef"],
                              consumerRef=link["consumerRef"]), contract))

    lines = {}
    for route in _list(contract, "interruptRoutes"):
        src = refs([route["sourceRef"]], "interruptRoutes")[0]
        # A line number is local to its interrupt controller.
        target = route.get("target", route.get("targetRef"))
        lines.setdefault((target, _text(route.get("line"), "line")), set()).add(src)
    for (target, line), sources in sorted(lines.items(), key=lambda item: repr(item[0])):
        for a, b in combinations(sorted(sources), 2):
            unknown = [] if target else ["interrupt target is not declared"]
            out.append(_make("irq_conflict", [a, b], dict(line=line, target=target), contract, unknown))

    for cfg in _list(contract, "configurations"):
        ip = refs([cfg["instanceRef"]], "configurations")[0]
        peer = refs([cfg["peerRef"]], "configurations")[0]
        variants = sorted(set(map(str, cfg.get("variants", []))))
        unknown = [] if len(variants) >= 2 else ["fewer than two configuration variants declared"]
        out.append(_make("configuration_difference", [ip, peer], dict(instanceRef=ip, variants=variants),
                         contract, unknown))

    ids = [c["id"] for c in out]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate candidate")
    return sorted(out, key=lambda c: c["id"])


def evaluate(contract, candidates=None, results=None, exclusions=None):
    """Classify each candidate and map it to 09 obligations.

    results: {candidateId: {status, digest, profileRef}}; exclusions: {candidateId: reason}.
    States: unexplored | not_applicable | unknown | stale | proposed/needs_review/reviewed/blocked/failed.
    """
    current = {c['id']: c for c in generate_candidates(contract)}
    candidates = list(current.values()) if candidates is None else candidates
    if len({c['id'] for c in candidates}) != len(candidates):
        raise ValueError('Duplicate candidate id')
    results, exclusions = results or {}, exclusions or {}
    ids = {c["id"] for c in candidates}
    for key in list(results) + list(exclusions):
        if key not in ids:
            raise ValueError("Unknown candidate id: %r" % (key,))
    for key, reason in exclusions.items():
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Exclusion of %s needs an explicit reason" % key)
        if key in results:
            raise ValueError("Candidate %s is both excluded and explored" % key)
    obligation_map = contract.get("obligationRefs", {})
    rows = []
    for c in candidates:
        obligation = obligation_map.get(c["category"])
        if c['id'] not in current or c.get('digest') != current[c['id']]['digest']:
            state, note = 'stale', 'candidate belongs to another contract revision'
        elif c["id"] in exclusions:
            state, note = "not_applicable", exclusions[c["id"]]
        elif c["id"] in results:
            r = results[c["id"]]
            if r.get("status") not in RESULT_STATUSES:
                raise ValueError("Unknown result status for " + c["id"])
            stale = r.get("digest") != c["digest"] or r.get("profileRef") != contract["profileRef"]
            state, note = ("stale", "input changed") if stale else (r["status"], None)
        elif c["unknownReasons"]:
            state, note = "unknown", "; ".join(c["unknownReasons"])
        else:
            state, note = "unexplored", None
        if obligation is None and state != "not_applicable":
            note = (note + "; " if note else "") + "no 09 obligation mapped"
            if state == "unexplored":
                state = "unknown"
        rows.append(dict(candidateId=c["id"], category=c["category"], ipRefs=c["ipRefs"], state=state,
                         obligationRef=obligation, note=note, registeredIn="33-35"))
    active = [r for r in rows if r["state"] != "not_applicable"]
    statuses = {r["candidateId"]: r["state"] for r in active if r["state"] != "unexplored"}
    for r in active:
        if r["state"] == "unexplored":
            statuses.pop(r["candidateId"], None)
    missing = set(current) - {c['id'] for c in candidates}
    comp = completion(len(active) + len(missing), len(active), not missing, statuses)
    counts = {}
    for r in rows:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    drafts = [dict(id="SOC-OBD-" + _digest([c["id"], c["digest"]]), candidateId=c["id"],
                   candidateDigest=c["digest"], category=c["category"], ipRefs=c["ipRefs"],
                   profileRef=c["profileRef"], snapshotRef=c["snapshotRef"],
                   existingObligationRef=obligation_map.get(c["category"]),
                   reviewState="draft", expected="unknown")
              for c in candidates if c["id"] not in exclusions]
    return dict(rows=rows, counts=counts, completion=comp, obligationDrafts=drafts,
                behaviorVerified=False, socPass=False)


def plan_targets(candidates):
    """33-35 registration: targetId -> digest, usable with exploration_status.reevaluation_diff."""
    return {c["id"]: c["digest"] for c in candidates}


def obligation_groups(rows):
    """09 mapping: obligationRef -> candidate ids (one individual obligation per cross-IP candidate)."""
    groups = {}
    for r in rows:
        if r["obligationRef"] is not None:
            groups.setdefault(r["obligationRef"], []).append(r["candidateId"])
    return groups
