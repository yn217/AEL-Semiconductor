"""M3 high-order / resource / clock-domain exploration skeletons (REM-035; docs/condition-partition-exploration-contract.md §4-6).

Kept apart from the M2 manual enumeration in exploration_plan.py: arity 1..3 belongs to M2 and is rejected here.
Pure functions. Skeletons are listed, never evaluated, reviewed or approved. Counts are exact Python integers.
"""
from math import comb

from exploration_plan import PAGE_MAX, _multiset, mixed_radix, product_count
from integer_partitions import digest

ENGINE_VERSION = "m3-high-order-0.1"
M2_MAX_ARITY = 3
KINDS = ("simultaneous_k", "ordered_k")
REPRO = "python high_order_exploration.py"
EVIDENCE_CLASS = dict(
    designProposal=True,
    referenceImplementation=True,
    product=False,
    independentAcceptance=False,
    basis="docs/condition-partition-exploration-contract.md section 9: reference calculation is not product Core, solver, DB persistence, or independent acceptance",
)


def _arity(kind, n, k, max_arity):
    if type(n) is not int or n < 0 or type(k) is not int or type(max_arity) is not int:
        raise ValueError("Invalid operation count or arity")
    if k <= M2_MAX_ARITY and not (kind == "ordered_k" and k == M2_MAX_ARITY):
        raise ValueError("Arity up to 3 is the M2 manual enumeration; ordered triples are M3")
    if k > max_arity:
        raise ValueError("Arity exceeds maxArity")


def skeleton_count(kind, n, k, max_arity):
    _arity(kind, n, k, max_arity)
    if kind not in KINDS:
        raise ValueError("Unknown skeleton kind")
    if n == 0:
        return 0
    return comb(n + k - 1, k) if kind == "simultaneous_k" else n ** k


def skeleton_at(kind, operations, k, ordinal, max_arity):
    # Catalog order is stable by ID, independent of the caller's input order.
    operations = sorted(operations)
    if len(set(operations)) != len(operations):
        raise ValueError("Operations must be distinct")
    n = len(operations)
    if type(ordinal) is not int or not 0 <= ordinal < skeleton_count(kind, n, k, max_arity):
        raise ValueError("Ordinal out of range")
    if kind == "simultaneous_k":
        return tuple(operations[i] for i in _multiset(n, k, ordinal))
    indexes = []
    for _ in range(k):
        ordinal, index = divmod(ordinal, n)
        indexes.append(index)
    return tuple(operations[i] for i in reversed(indexes))


def _bell(k):
    row = [1]
    for _ in range(k):
        nxt = [row[-1]]
        for value in row:
            nxt.append(nxt[-1] + value)
        row = nxt
    return row[0]


def transaction_identity_count(k):
    if type(k) is not int or k < 1:
        raise ValueError("Invalid occurrence count")
    return _bell(k)


def transaction_identities(k, start=0, size=100):
    """Page restricted-growth strings by ordinal without enumerating earlier identities.

    For k > 10, labels are comma-separated to keep multi-digit labels unambiguous.
    """
    if type(size) is not int or not 1 <= size <= PAGE_MAX or type(start) is not int or start < 0:
        raise ValueError("Invalid page")
    if type(k) is not int or not 1 <= k <= 256:
        raise ValueError("Identity paging supports 1..256 occurrences")
    total = transaction_identity_count(k)
    if start >= total:
        return []
    # completions[remaining][used] counts suffixes with `used` existing labels.
    completions = [[1] * (k + 1)]
    for remaining in range(1, k):
        prior = completions[-1]
        completions.append([used * prior[used] + prior[used + 1]
                            for used in range(k - remaining + 1)])

    def at(ordinal):
        labels, used = [0], 1
        for remaining in range(k - 1, 0, -1):
            block = completions[remaining - 1][used]
            existing = block * used
            if ordinal < existing:
                label, ordinal = divmod(ordinal, block)
            else:
                ordinal -= existing
                label = used
                used += 1
            labels.append(label)
        return (',' if k > 10 else '').join(map(str, labels))

    return [at(i) for i in range(start, min(total, start + size))]


def resource_assignments(axes):
    """axes: {occurrence: [registered finite values]}. Unregistered/empty axes make the product unknown."""
    if not isinstance(axes, dict) or not axes:
        raise ValueError("Resource axes are required")
    names = sorted(axes)
    sizes = []
    for name in names:
        values = axes[name]
        if not isinstance(values, list) or not values or len(set(values)) != len(values):
            raise ValueError("Resource values must be a non-empty distinct list: " + str(name))
        sizes.append(len(values))
    return dict(names=names, total=product_count(sizes),
                at=lambda i: dict(zip(names, (axes[n][j] for n, j in zip(names, mixed_radix(i, sizes))))))


def resource_case_at(axes, ordinal):
    """Expand registered resource IDs and derive their pairwise identity relations.

    Each axis names an occurrence and its values are IDs in the same resource
    namespace. Labels for occurrences themselves carry no identity information.
    """
    if not isinstance(axes, dict) or any(not isinstance(n, str) or not n for n in axes):
        raise ValueError("Invalid resource occurrence IDs")
    if any(not isinstance(values, list) or any(type(v) not in (str, int) or v == "" for v in values)
           for values in axes.values()):
        raise ValueError("Resource IDs must be non-empty strings or integers")
    space = resource_assignments(axes)
    assignment = space["at"](ordinal)
    names = space["names"]
    relations = [dict(left=left, right=right,
                      kind="same" if assignment[left] == assignment[right] else "distinct")
                 for i, left in enumerate(names) for right in names[i + 1:]]
    return dict(assignment=assignment, relations=relations, evaluated=False)


def classify_time(domains, approved_schedule=False):
    """Same-edge/before expansion only for one domain; several domains need an approved common schedule."""
    if not isinstance(domains, list) or not domains or any(not isinstance(d, str) or not d for d in domains):
        raise ValueError("Clock domains are required")
    if len(set(domains)) == 1:
        return dict(status="expandable", relations=["same_edge", "before"], reason=None)
    if isinstance(approved_schedule, dict) and approved_schedule.get("state") == "approved" and isinstance(
            approved_schedule.get("reviewRef"), str) and approved_schedule["reviewRef"].strip():
        ticks = approved_schedule.get("tickByDomain")
        counts = {}
        for domain in sorted(set(domains)):
            edges = ticks.get(domain) if isinstance(ticks, dict) else None
            if not isinstance(edges, dict) or not 1 <= len(edges) <= 10000:
                break
            normalized = {}
            for edge, tick in edges.items():
                if type(edge) is int and edge >= 0:
                    index = edge
                elif isinstance(edge, str) and len(edge) <= 18 and edge.isascii() and edge.isdecimal() and str(int(edge)) == edge:
                    index = int(edge)
                else:
                    break
                if index in normalized or type(tick) is not int or tick < 0:
                    break
                normalized[index] = tick
            else:
                ordered = [tick for _, tick in sorted(normalized.items())]
                if all(a < b for a, b in zip(ordered, ordered[1:])):
                    counts[domain] = len(ordered)
                    continue
            break
        if len(counts) == len(set(domains)):
            return dict(status="expandable", relations=["same_tick", "before"], reason="approved_common_schedule",
                        scope="listed_edges_only", edgeCounts=counts, reviewRef=approved_schedule["reviewRef"])
    return dict(status="unknown", relations=[], reason="cross_domain_time_model_undefined")


def temporal_relation(left, right, approved_schedule=False):
    """Compare explicit (domain, edge) points only within an approved time model."""
    for point in (left, right):
        if (not isinstance(point, dict) or not isinstance(point.get('domain'), str) or not point['domain']
                or type(point.get('edge')) is not int or point['edge'] < 0):
            raise ValueError('A domain and non-negative edge are required')
    a, b = left['domain'], right['domain']
    if a == b:
        x, y = left['edge'], right['edge']
        relation = 'same_edge' if x == y else 'before' if x < y else 'after'
        return dict(status='known', relation=relation, basis='domain_edges')
    timing = classify_time([a, b], approved_schedule)
    if timing['status'] != 'expandable':
        return dict(status='unknown', relation=None, basis=timing['reason'])
    ticks = approved_schedule['tickByDomain']
    def tick(domain, edge):
        return ticks[domain].get(edge, ticks[domain].get(str(edge)))
    x, y = tick(a, left['edge']), tick(b, right['edge'])
    if x is None or y is None:
        return dict(status='unknown', relation=None, basis='edge_not_in_approved_schedule')
    return dict(status='known', relation='same_tick' if x == y else 'before' if x < y else 'after',
                basis='approved_common_schedule', reviewRef=timing['reviewRef'])


def _limit(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("Limit must be a non-negative integer or None")
    return value


def build_record(snapshot_id, operations, kind, k, max_arity, resources=None, domains=("clk",),
                 approved_schedule=False, max_edges=None, max_in_flight=None):
    ops = sorted(operations)
    if len(set(ops)) != len(ops):
        raise ValueError("Operations must be distinct")
    total = skeleton_count(kind, len(ops), k, max_arity)
    max_edges, max_in_flight = _limit(max_edges), _limit(max_in_flight)
    inputs = dict(snapshotId=snapshot_id, operations=ops, kind=kind, arity=k, maxArity=max_arity,
                  resources=resources, domains=list(domains), approvedSchedule=approved_schedule)
    if max_edges is not None:
        inputs["maxEdges"] = max_edges
    if max_in_flight is not None:
        inputs["maxInFlight"] = max_in_flight
    time = classify_time(list(domains), approved_schedule)
    resource_total = resource_assignments(resources)["total"] if resources else None
    out_of_scope = [dict(kind=kind, arity=max_arity + 1, count=None, reason="arity_above_maxArity")]
    if max_edges is not None:
        out_of_scope.append(dict(kind="edges_above_maxEdges", bound=max_edges, count=None,
                                 reason="edges_above_maxEdges"))
    if max_in_flight is not None:
        out_of_scope.append(dict(kind="in_flight_above_maxInFlight", bound=max_in_flight, count=None,
                                 reason="in_flight_above_maxInFlight"))
    return dict(
        engineVersion=ENGINE_VERSION, stage="M3", separateFromM2=True, inputDigest=digest(inputs), inputs=inputs,
        skeletonTotal=str(total), transactionIdentities=str(transaction_identity_count(k)),
        resourceAssignments=None if resource_total is None else str(resource_total), time=time,
        outOfScope=out_of_scope,
        unsupported=["solver_pruning", "partial_order_and_overlap_families", "semantic_equivalence_of_skeletons",
                     "rtl_evaluation", "independent_acceptance"],
        evidenceClass=EVIDENCE_CLASS,
        reproCommand=REPRO, evaluated=False, approved=False,
        note="skeleton counts only; product of the three counts is not claimed as executable cases")


def sample_record():
    return build_record("snap", ["b", "a", "c"], "simultaneous_k", 4, 6, {"o1": [0, 1]}, ["wclk", "rclk"])


if __name__ == "__main__":
    import json
    print(json.dumps(sample_record(), indent=2, sort_keys=True))
