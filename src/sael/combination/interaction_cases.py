"""Structural checks for the proposed M2 interaction contract.

Checks do not establish behavioral correctness or approve a scenario.
"""
from decision_table import _unique
import json
import re


SAMPLING_PHASES = ("pre", "sample", "post")


def occurrence_labels(occurrence):
    """Canonical occurrences may bind several resources."""
    labels = list(occurrence.get("resourceLabels", ()))
    if occurrence.get("resourceLabel") is not None:
        labels.append(occurrence["resourceLabel"])
    return tuple(dict.fromkeys(labels))


def resource_pair_state(left, right, root, distinct):
    detail = resource_pair_details(left, right, root, distinct)
    if detail['unbound']:
        return "unbound"
    states = ({'same'} if detail['shared'] else set()) | ({'distinct'} if detail['distinct'] else set())
    if detail['unknown']:
        states.add('unknown')
    return next(iter(states)) if len(states) == 1 else "unknown"


def resource_pair_details(left, right, root, distinct):
    """Retain shared resources even when other bindings make the aggregate unknown."""
    a, b = {root(x) for x in left}, {root(x) for x in right}
    shared = a & b
    total = len(a) * len(b) - len(shared)
    if total <= len(distinct):
        known = sum(frozenset((x, y)) in distinct for x in a for y in b if x != y)
    else:
        known = 0
        for pair in distinct:
            x, y = tuple(pair)
            known += int(x in a and y in b) + int(y in a and x in b)
    return dict(shared=sorted(shared), distinct=known > 0, unknown=known < total,
                unbound=not a or not b)


def _ref(value, label):
    if not isinstance(value, str) or not value:
        raise ValueError(f"Invalid {label} reference type")
    return value


def resolve_resource_relations(case):
    occurrences = _unique(case["occurrences"], "occurrence")
    bindings = case.get("resourceBindings", [])
    labels = {_ref(binding["label"], "resource label") for binding in bindings}
    if len(labels) != len(bindings):
        raise ValueError("Duplicate resource label")
    if any(label not in labels for o in occurrences.values()
           for label in (o.get("resourceLabels", []) + ([o["resourceLabel"]] if o.get("resourceLabel") else []))):
        raise ValueError("Unknown resource label")
    parent = {label: label for label in labels}
    rank = dict.fromkeys(labels, 0)
    def root(label):
        if label not in parent:
            raise ValueError("Unknown resource label")
        while parent[label] != label:
            parent[label] = parent[parent[label]]
            label = parent[label]
        return label
    # A complete explicit coordinate identifies the same resource instance.
    # Missing coordinates remain unknown; resource names alone do not identify an instance.
    by_coordinate = {}
    binding_by_label = {b["label"]: b for b in bindings}
    for binding in bindings:
        ref, coords = binding.get("resourceRef"), binding.get("coordinates")
        if not ref or not isinstance(coords, dict) or not coords:
            continue
        identity = (ref, tuple(sorted(coords.items())))
        label = binding["label"]
        if identity in by_coordinate:
            parent[root(label)] = root(by_coordinate[identity])
        else:
            by_coordinate[identity] = label
    for relation in case.get("resourceRelations", []):
        if relation["kind"] not in ("same", "distinct", "unknown"):
            raise ValueError("Unsupported resource relation")
        a, b = root(relation["leftLabel"]), root(relation["rightLabel"])
        if relation["kind"] == "same" and a != b:
            if rank[a] < rank[b]:
                a, b = b, a
            parent[b] = a
            if rank[a] == rank[b]:
                rank[a] += 1
    for relation in case.get("resourceRelations", []):
        if relation["kind"] == "distinct" and root(relation["leftLabel"]) == root(relation["rightLabel"]):
            raise ValueError("Conflicting resource relations")
    known = {}
    for label, binding in binding_by_label.items():
        ref, coords = binding.get("resourceRef"), binding.get("coordinates")
        if not ref or not isinstance(coords, dict) or not coords:
            continue
        key = (root(label), ref)
        value = tuple(sorted(coords.items()))
        if key in known and known[key] != value:
            raise ValueError("Same resource has conflicting coordinates")
        known[key] = value
    distinct = {frozenset((root(r["leftLabel"]), root(r["rightLabel"])))
                for r in case.get("resourceRelations", []) if r["kind"] == "distinct"}
    return root, distinct


def validate_interaction(case, operations):
    steps = _unique(case["steps"], "step")
    occurrences = _unique(case["occurrences"], "occurrence")
    if len(occurrences) < 2:
        raise ValueError("At least two occurrences required")
    phases = {key: _unique(op["phases"], "phase") for key, op in operations.items()}
    edges = set()
    for step in steps.values():
        edge = step["edge"]
        if type(edge) is not int or edge < 0:
            raise ValueError("Invalid edge")
        if "domainRef" in case and step["domainRef"] != case["domainRef"]:
            raise ValueError("Step domain differs from case domain")
        identity = step["domainRef"], edge
        if identity in edges:
            raise ValueError("Duplicate domain edge")
        edges.add(identity)
    if "domainRef" in case and any(c["domainRef"] != case["domainRef"] for c in case.get("initialConditions", [])):
        raise ValueError("Initial condition domain differs from case domain")
    for occurrence in occurrences.values():
        for field in ("transactionRef", "transactionLabel"):
            ref = occurrence.get(field)
            if ref is not None and (not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", ref)):
                raise ValueError("Invalid transaction reference")
        labels = occurrence.get("resourceLabels", [])
        if not isinstance(labels, list) or any(not isinstance(label, str) or not label for label in labels):
            raise ValueError("Invalid resource label reference")
        if occurrence.get("resourceLabel") is not None:
            _ref(occurrence["resourceLabel"], "resource label")
        op = _ref(occurrence["operationId"], "operation")
        phase = _ref(occurrence["phaseId"], "phase")
        step = _ref(occurrence["stepRef"], "step")
        if op not in phases or phase not in phases[op] or step not in steps:
            raise ValueError("Unknown occurrence reference")
        if phases[op][phase]["domainRef"] != steps[step]["domainRef"]:
            raise ValueError("Phase and step domains differ")
        if "domainRef" in case and case["domainRef"] != steps[step]["domainRef"]:
            raise ValueError("Step domain differs from case domain")
        sampling = phases[op][phase].get("samplingPhase")
        if sampling is not None and sampling not in SAMPLING_PHASES:
            raise ValueError("Invalid sampling phase")
    for relation in case["relations"]:
        a, b = _ref(relation["from"], "occurrence"), _ref(relation["to"], "occurrence")
        if a == b or a not in occurrences or b not in occurrences:
            raise ValueError("Invalid temporal reference")
        left, right = (steps[occurrences[key]["stepRef"]] for key in (a, b))
        if left["domainRef"] != right["domainRef"] or left["domainRef"] != relation["domainRef"]:
            raise ValueError("Temporal relation requires a shared domain")
        kind = relation["kind"]
        delta = right["edge"] - left["edge"]
        if kind in ("same_edge", "before") and any(
                type(relation.get(field)) is not int for field in ("minOffset", "maxOffset")):
            raise ValueError("Invalid temporal offset type")
        if kind == "same_edge":
            if delta != 0 or relation["minOffset"] != 0 or relation["maxOffset"] != 0:
                raise ValueError("Invalid same-edge relation")
        elif kind == "before":
            low, high = relation["minOffset"], relation["maxOffset"]
            if not 1 <= low <= delta <= high:
                raise ValueError("Invalid before offset")
        elif kind in ("during", "overlap", "interrupted_by"):
            ends = []
            for field, begin in (("fromEnd", left), ("toEnd", right)):
                end = occurrences.get(relation.get(field))
                if not end:
                    raise ValueError("Missing interval end occurrence")
                begin_occurrence = occurrences[a if field == "fromEnd" else b]
                if (end["operationId"] != begin_occurrence["operationId"]
                        or transaction_label(end) != transaction_label(begin_occurrence)):
                    raise ValueError("Interval endpoints belong to different operations or transactions")
                end_step = steps[end["stepRef"]]
                if end_step["domainRef"] != begin["domainRef"] or end_step["edge"] < begin["edge"]:
                    raise ValueError("Invalid interval end")
                ends.append(end_step["edge"])
            # Check interval geometry only. Whether these phases actually
            # represent a running or interrupted operation remains a review.
            if kind in ("during", "interrupted_by") and not left["edge"] <= right["edge"] <= ends[0]:
                raise ValueError("Second occurrence is outside the first interval")
            if kind == "overlap" and max(left["edge"], right["edge"]) > min(ends):
                raise ValueError("Intervals do not overlap")
        else:
            raise ValueError("Unsupported temporal relation")
    resolve_resource_relations(case)
    for expectation in _unique(case["expectations"], "expectation").values():
        if not isinstance(expectation["stepRef"], str) or expectation["stepRef"] not in steps:
            raise ValueError("Unknown expectation step")
        if "phase" in expectation and expectation["phase"] not in SAMPLING_PHASES:
            raise ValueError("Invalid expectation phase")
    return {"status": "structurally_valid", "behaviorVerified": False}


def classify_interaction_pairs(case, operations, *, start=0, size=100):
    """Classify occurrence pairs by time domain and resource relation, separately.

    Pairs in different domains are never ordered or merged by edge number; they
    stay unexpanded until an approved shared clock schedule exists. Resource
    relations come only from explicit declarations (unknown otherwise).
    """
    if type(start) is not int or start < 0 or type(size) is not int or not 1 <= size <= 100:
        raise ValueError('Invalid interaction pair page')
    validate_interaction(case, operations)
    steps = {step["id"]: step for step in case["steps"]}
    occurrences = sorted(case["occurrences"], key=lambda o: o["id"])
    root, distinct = resolve_resource_relations(case)
    pairs = []
    total = len(occurrences) * (len(occurrences) - 1) // 2
    if start > total:
        raise ValueError('Interaction pair start exceeds total')
    # Skip complete triangular rows without constructing the preceding pairs.
    offset = start
    for i, a in enumerate(occurrences):
        width = len(occurrences) - i - 1
        if offset >= width:
            offset -= width
            continue
        for b in occurrences[i + 1 + offset:i + 1 + offset + size - len(pairs)]:
            left, right = steps[a['stepRef']], steps[b['stepRef']]
            same_domain = left['domainRef'] == right['domainRef']
            edge_relation = ('unknown' if not same_domain else 'same_edge' if left['edge'] == right['edge']
                             else 'before' if left['edge'] < right['edge'] else 'after')
            ta, tb = (transaction_label(o) for o in (a, b))
            transaction = 'unknown' if ta is None or tb is None else 'same' if ta == tb else 'distinct'
            details = resource_pair_details(occurrence_labels(a), occurrence_labels(b), root, distinct)
            states = ({'same'} if details['shared'] else set()) | ({'distinct'} if details['distinct'] else set())
            if details['unknown']:
                states.add('unknown')
            resource = 'unbound' if details['unbound'] else next(iter(states)) if len(states) == 1 else 'unknown'
            phases = [next((p.get('samplingPhase') for p in operations[o['operationId']]['phases']
                            if p['id'] == o['phaseId']), None) for o in (a, b)]
            if not same_domain:
                sample_order = dict(order='unknown', reason='different_domains')
            elif all(p in SAMPLING_PHASES for p in phases):
                sample_order = event_order(dict(domainRef=left['domainRef'], edge=left['edge'], phase=phases[0]),
                                           dict(domainRef=right['domainRef'], edge=right['edge'], phase=phases[1]))
            elif left['edge'] != right['edge']:
                sample_order = dict(order=edge_relation, edgeDelta=right['edge'] - left['edge'], sameEdge=False)
            else:
                sample_order = dict(order='unknown', reason='sampling_phase_unrecorded')
            pairs.append(dict(occurrences=[a["id"], b["id"]],
                              timing="same_domain" if same_domain else "cross_domain_unexpanded",
                              edgeRelation=edge_relation, sampleOrder=sample_order,
                              transaction=transaction, resource=resource,
                              resourceDetails=details))
        offset = 0
        if len(pairs) == size:
            break
    return dict(pairs=pairs,
                totalPairs=total, next=start + len(pairs) if start + len(pairs) < total else None,
                expansion="three_or_more_unexpanded" if len(occurrences) > 2 else "pair",
                behaviorVerified=False)


def evaluate_sync_fifo_pair(case, operations, *, operation_kinds, initial_occupancies, depth):
    """Candidate expectations for the sync FIFO contract (REQ-FIFO-004/007).

    The caller explicitly binds operation IDs to read/write requests and supplies
    initial occupancy per resource. No other traffic or reset is assumed between
    adjacent edges. Unknown resource identity or clock order prevents evaluation.
    Transaction identity is reported independently of physical FIFO identity.
    """
    validate_interaction(case, operations)
    if type(depth) is not int or depth < 1 or len(case['occurrences']) != 2:
        raise ValueError('A positive depth and exactly two occurrences are required')
    root, distinct = resolve_resource_relations(case)
    steps = {s['id']: s for s in case['steps']}
    events = sorted(case['occurrences'], key=lambda o: (steps[o['stepRef']]['edge'], o['id']))
    kinds = [operation_kinds.get(o['operationId']) for o in events]
    if sorted(k for k in kinds if k is not None) != ['read_request', 'write_request']:
        raise ValueError('Explicit read_request and write_request bindings are required')
    for occurrence in events:
        phase = next(p for p in operations[occurrence['operationId']]['phases'] if p['id'] == occurrence['phaseId'])
        if phase.get('kind') != 'request':
            raise ValueError('FIFO pair evaluation requires request phases')
    labels = [occurrence_labels(o) for o in events]
    transaction = [transaction_label(o) for o in events]
    tx_relation = ('unknown' if None in transaction else 'same' if transaction[0] == transaction[1] else 'distinct')
    if any(len(label) != 1 for label in labels):
        return dict(status='unknown', reason='resource_binding', transaction=tx_relation, behaviorVerified=False)
    resource = resource_pair_state(labels[0], labels[1], root, distinct)
    timing = [steps[o['stepRef']] for o in events]
    if resource == 'unknown' or timing[0]['domainRef'] != timing[1]['domainRef']:
        return dict(status='unknown', reason='resource_or_clock_relation', transaction=tx_relation, behaviorVerified=False)
    if timing[1]['edge'] - timing[0]['edge'] > 1:
        return dict(status='unknown', reason='intervening_edges', transaction=tx_relation, behaviorVerified=False)
    state = {}
    for label, occupancy in initial_occupancies.items():
        if type(occupancy) is not int or not 0 <= occupancy <= depth:
            raise ValueError('Invalid initial FIFO occupancy')
        key = root(label)
        if key in state and state[key] != occupancy:
            raise ValueError('Conflicting initial FIFO occupancy')
        state[key] = occupancy
    keys = [root(label[0]) for label in labels]
    if any(key not in state for key in keys):
        return dict(status='unknown', reason='initial_occupancy', transaction=tx_relation, behaviorVerified=False)
    from sael.verification.verification_pattern_detail import sync_fifo_expected_accept
    rows = []
    for edge in sorted({s['edge'] for s in timing}):
        for key in sorted(set(keys)):
            active = [i for i in range(2) if keys[i] == key and timing[i]['edge'] == edge]
            if not active:
                continue
            pre = state[key]
            accepts = sync_fifo_expected_accept(pre, depth, any(kinds[i] == 'write_request' for i in active),
                                                any(kinds[i] == 'read_request' for i in active))
            post = pre + int(accepts['wr']) - int(accepts['rd'])
            state[key] = post
            rows.append(dict(edge=edge, resource=key, pre=pre, post=post,
                             writeAccept=accepts['wr'], readAccept=accepts['rd'],
                             occurrenceIds=[events[i]['id'] for i in active]))
    return dict(status='candidate', resource=resource, transaction=tx_relation, rows=rows,
                requirementRefs=['REQ-FIFO-004', 'REQ-FIFO-007'], behaviorVerified=False)


def register_numeric_candidates(candidates, profile_id, spec_version=None):
    """Register doc 38 s8.3 numeric candidates as 33-35 combination candidates for one profile/spec version.

    Candidates from another profile or version are not registered as current; they come back as `rejected`
    with a reason. Registration never marks anything explored, approved or verified.
    """
    registered, rejected, seen = [], [], set()
    for c in candidates:
        if c["id"] in seen:
            raise ValueError("Duplicate candidate id")
        seen.add(c["id"])
        reason = None
        if c.get("profileId") != profile_id:
            reason = "profile_mismatch"
        elif spec_version is not None and c.get("specVersion") != spec_version:
            reason = "version_mismatch"
        elif c.get("profileUnknownReason"):
            reason = "profile_unknown"
        if reason:
            rejected.append(dict(id=c["id"], reason=reason))
            continue
        registered.append(dict(
            id=c["id"], source="datapath_numeric", kind=c["kind"], profileId=profile_id,
            operands=list(c["combination"]["operands"]), arity=len(c["combination"]["operands"]),
            explorationState=c["explorationState"], reason=c.get("reason"), reviewState="candidate",
            obligationRefs=list(c["obligationRefs"]),
            unknownChannels=sorted(k for k, v in c["expectations"].items() if v["state"] == "unknown")))
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=sorted(rejected, key=lambda r: r["id"]),
                behaviorVerified=False)


def numeric_interaction_candidates(table_id, candidates, profile_id, spec_version=None):
    """Register doc 38 s8.3 numeric candidates as 33-35 decision-table rows (unverified, unexplored only).

    Returns (rows, registrations); rejected and out_of_scope candidates are not turned into rows."""
    from decision_table import numeric_candidate_rows
    registered = register_numeric_candidates(candidates, profile_id, spec_version)["registered"]
    return numeric_candidate_rows(table_id, profile_id, registered)


def register_fsm_candidates(targets, profile_id, snapshot_id=None, guard_payloads=None):
    """Register doc 41 s9.3 FSM exploration targets as 33-35 combination candidates for one profile/snapshot.

    Targets bound to another profile/snapshot come back as `rejected` with a reason. Targets without a 09
    obligation stay registered with empty obligationRefs and their gap; unknown aspects are kept as unknown.
    Registration never marks anything explored, approved or verified.
    """
    registered, rejected, seen = [], [], set()
    for t in targets:
        if t["id"] in seen:
            raise ValueError("Duplicate candidate id")
        seen.add(t["id"])
        reason = None
        if t.get("profileId") != profile_id:
            reason = "profile_mismatch"
        elif snapshot_id is not None and t.get("snapshotId") != snapshot_id:
            reason = "version_mismatch"
        if reason:
            rejected.append(dict(id=t["id"], reason=reason))
            continue
        registered.append(dict(
            id=t["id"], source="fsm_contract", kind=t["kind"], profileId=profile_id, scope=t["scope"],
            axisValues=dict(t["axisValues"]), explorationState=t["status"], reason=t.get("gap"),
            exclusion=t.get("exclusion"), reviewState="candidate", obligationRefs=list(t["obligationRefs"]),
            gapRefs=list(t["gapRefs"]), sourceAnchors=list(t["sourceAnchors"]), instanceScope=t["instanceScope"],
            specDigest=t["specDigest"],
            unknownChannels=sorted(k for k, v in t["aspects"].items() if v["expected"] == "unknown"),
            checkUnits=[dict(u) for u in t["checkUnits"]],
            guardPayloads=None if guard_payloads is None else guard_payloads.get(t["scope"]["state"], [])))
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=sorted(rejected, key=lambda r: r["id"]),
                behaviorVerified=False)


def mark_fsm_stale(registered, current_digest):
    """Registrations whose spec digest differs from the current spec become stale; they are not passes."""
    return [dict(r, explorationState="stale") if r["specDigest"] != current_digest else r for r in registered]


def fsm_candidate_queue(plan, cursor, registered, size=100):
    """35 exploration queue: unexplored and stale FSM candidates in id order, paged by an explicit cursor."""
    from exploration_plan import page
    queue = sorted(r["id"] for r in registered if r["explorationState"] in ("unexplored", "stale"))
    return page(plan, cursor, len(queue), lambda ordinal: queue[ordinal], size)


def register_memory_candidates(cells, profile_id, snapshot_id=None):
    """Register docs 42 s9.3 memory exploration cells as 33-35 combination candidates.

    Only unexplored and stale cells are registered. Cells bound to another profile, or to another
    snapshot when snapshot_id is given, come back as `rejected`. Registration never marks anything
    explored, approved or verified.
    """
    registered, rejected, seen = [], [], set()
    for c in cells:
        if c["id"] in seen:
            raise ValueError("Duplicate candidate id")
        seen.add(c["id"])
        if c["status"] not in ("unexplored", "stale"):
            continue
        reason = None
        if c["profile"] != profile_id:
            reason = "profile_mismatch"
        elif snapshot_id is not None and c["snapshot"] != snapshot_id:
            reason = "version_mismatch"
        if reason:
            rejected.append(dict(id=c["id"], reason=reason))
            continue
        registered.append(dict(
            id=c["id"], source="memory_contract", kind=c["category"], profileId=profile_id, snapshot=c["snapshot"],
            instanceScope=c["instanceScope"], explorationState=c["status"], reason=c["reason"] or None,
            sourceAnchors=list(c["sourceAnchorRefs"]), reviewState=c["reviewState"],
            obligationRefs=list(c["obligationRefs"]), obligationState=c["obligationState"],
            division=c["division"]))
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=sorted(rejected, key=lambda r: r["id"]),
                behaviorVerified=False)


def register_configuration_candidates(candidates, profile_id, snapshot_id=None):
    """Register doc 44 s9.3 configuration_exploration.explore candidates as 33-35 combination candidates.

    Candidates bound to another profile/snapshot come back as `rejected` with a reason. Candidates without a
    09 obligation stay registered with empty obligationRefs. legalStatus and explorationState are carried
    unchanged (unknown stays unknown, not_applicable keeps its reason). Registration never marks anything
    explored, approved or verified.
    """
    registered, rejected, seen = [], [], set()
    for c in candidates:
        if c["id"] in seen:
            raise ValueError("Duplicate candidate id")
        seen.add(c["id"])
        reason = None
        if c.get("profileId") != profile_id:
            reason = "profile_mismatch"
        elif snapshot_id is not None and c.get("snapshotId") != snapshot_id:
            reason = "version_mismatch"
        if reason:
            rejected.append(dict(id=c["id"], reason=reason))
            continue
        registered.append(dict(
            id=c["id"], source="configuration_contract", kind=c["kind"], profileId=profile_id,
            snapshotId=c.get("snapshotId"), subjectRef=c["subjectRef"], bindings=dict(c["bindings"]),
            legalStatus=c["legalStatus"], explorationState=c["explorationStatus"],
            reason=c.get("notApplicableReason") or c.get("undeterminedReason"), reviewState="candidate",
            approvalState=c.get("approvalState"), instanceScope=c.get("instanceScope"),
            sourceAnchor=c.get("sourceAnchor"), obligationRefs=list(c.get("obligationRefs", [])),
            applicabilityStatus=c["applicabilityStatus"], reachabilityStatus=c["reachabilityStatus"],
            expectationStatus=c["expectationStatus"], evidenceStatus=c["evidenceStatus"],
            parameterStatus=c.get("parameterStatus", "unknown")))
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=sorted(rejected, key=lambda r: r["id"]),
                behaviorVerified=False)


def plan_configuration_candidates(table_id, profile_id, snapshot_id, explored, page_size=100):
    """Place explore() candidates on the 33 table and the 35 exploration queue, one page at a time."""
    from exploration_plan import new_cursor, page
    from decision_table import configuration_candidate_rows
    registration = register_configuration_candidates(explored["candidates"], profile_id, snapshot_id)
    rows, registrations = configuration_candidate_rows(table_id, profile_id, registration["registered"])
    plan = dict(id="configuration-" + table_id, revision=snapshot_id)
    queue, cursor = page(plan, new_cursor(plan["id"], plan["revision"]), len(rows), lambda i: rows[i], size=page_size)
    return dict(rows=rows, registrations=registrations, rejected=registration["rejected"],
                queue=queue, cursor=cursor, behaviorVerified=False)


def plan_ordering_candidates(table_id, contract_id, profile_id, snapshot, candidates, cursor=None, page_size=100):
    """Place transaction_ordering.register_candidates() rows on the 33 table, the 34 interaction list and the 35 queue."""
    from exploration_plan import new_cursor, page
    from decision_table import ordering_candidate_rows
    rows, registrations = ordering_candidate_rows(table_id, profile_id, snapshot, candidates)
    plan = dict(id="ordering-" + table_id + "-" + contract_id, revision=snapshot)
    queue, next_cursor = page(plan, cursor or new_cursor(plan["id"], plan["revision"]), len(rows),
                              lambda i: rows[i], size=page_size)
    interactions = [dict(id=r["id"], candidateId=r["candidateId"], category=r["selections"]["orderingCategory"],
                         case=r["selections"]["orderingCase"], timing="unknown", resource="unknown",
                         behaviorVerified=False) for r in rows]
    return dict(rows=rows, registrations=registrations, interactions=interactions, queue=queue,
                cursor=next_cursor, behaviorVerified=False)


def register_ras_candidates(candidates, mapping, profile_id, spec_version=None):
    """Register docs/46 s9.3 RAS candidates (ras_exploration.bind_scope + map_to_obligations) as 33-35 candidates.

    Candidates from another profile/spec version come back as `rejected` with a reason. `unknown` stays unknown,
    `not_applicable` keeps reason and anchorRef, a candidate no obligation covers stays `not_explored`.
    Registration never marks anything approved or verified.
    """
    states = {}
    for item in mapping:
        if item["candidateRef"] in states:
            raise ValueError("Duplicate mapping entry")
        states[item["candidateRef"]] = item
    registered, rejected, seen = [], [], set()
    for c in candidates:
        if c["id"] in seen:
            raise ValueError("Duplicate candidate id")
        seen.add(c["id"])
        if c["id"] not in states:
            raise ValueError(f"No mapping entry for candidate: {c['id']}")
        reason = None
        if c.get("profileId") != profile_id:
            reason = "profile_mismatch"
        elif spec_version is not None and c.get("specVersion") != spec_version:
            reason = "version_mismatch"
        if reason:
            rejected.append(dict(id=c["id"], reason=reason))
            continue
        m = states[c["id"]]
        registered.append(dict(
            id=c["id"], source="ras_contract", kind=c["axis"], profileId=profile_id, specVersion=c.get("specVersion"),
            definition=c["definition"], explorationState=m["state"], reason=m.get("reason"),
            anchorRef=m.get("anchorRef"), reviewState="candidate", obligationRefs=list(m.get("obligationRefs", [])),
            unknownChannels=["expected"] if c["definition"] == "unknown" else [], axes=dict(m["axes"])))
    if set(states) - seen:
        raise ValueError("Mapping entry without candidate")
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=sorted(rejected, key=lambda r: r["id"]),
                behaviorVerified=False)


def plan_ras_candidates(table_id, profile_id, spec_version, candidates, mapping, cursor=None, page_size=100):
    """Place docs/46 s9.3 RAS candidates on the 33 table and the 35 exploration queue, one page at a time.

    Pass the returned cursor back to continue; a cursor from another spec version is rejected by exploration_plan.
    """
    from exploration_plan import new_cursor, page
    from decision_table import ras_candidate_rows
    registration = register_ras_candidates(candidates, mapping, profile_id, spec_version)
    rows, registrations = ras_candidate_rows(table_id, profile_id, registration["registered"])
    plan = dict(id="ras-" + table_id, revision=spec_version)
    queue, next_cursor = page(plan, cursor or new_cursor(plan["id"], plan["revision"]), len(rows),
                              lambda i: rows[i], size=page_size)
    return dict(rows=rows, registrations=registrations, rejected=registration["rejected"],
                queue=queue, cursor=next_cursor, behaviorVerified=False)


def register_address_space_candidates(result, obligations, profile_id, spec_version=None):
    """Register docs/50 s9.3 address_space_exploration.explore output as 33-35 combination candidates.

    `obligations` are explicit [{id, candidateRefs}] links to 09 obligations; nothing is inferred from kinds or
    names. A result bound to another profile/spec version (or with none) is returned as `rejected`. `unknown`
    stays unknown, notApplicable entries keep their reason apart from `unexplored`. Registration never marks
    anything explored, approved or verified.
    """
    if result.get("profileId") != profile_id:
        return dict(registered=[], rejected=[dict(id="*", reason="profile_mismatch")], behaviorVerified=False)
    if spec_version is not None and result.get("specVersion") != spec_version:
        return dict(registered=[], rejected=[dict(id="*", reason="version_mismatch")], behaviorVerified=False)
    entries = list(result["candidates"]) + list(result["notApplicable"])
    ids = [e["id"] for e in entries]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate candidate id")
    refs = {}
    for ob in obligations:
        for ref in ob["candidateRefs"]:
            if ref not in ids:
                raise ValueError(f"Obligation refers to unknown candidate: {ref}")
            refs.setdefault(ref, []).append(ob["id"])
    registered = []
    for e in entries:
        na = e["exploration"] == "notApplicable"
        state = "not_applicable" if na else "unknown" if e["status"] == "unknown" else e["exploration"]
        registered.append(dict(
            id=e["id"], source="address_space_contract", kind=e["kind"], profileId=profile_id,
            specVersion=result.get("specVersion"), scope=e["scope"], explorationState=state,
            reason=e.get("reason") if na else None, reviewState="candidate",
            obligationRefs=sorted(refs.get(e["id"], [])), unknownChannels=["expected"] if state == "unknown" else []))
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=[], behaviorVerified=False)


def register_coherency_candidates(result, profile_id, snapshot=None):
    """Register docs/52 s9.3 coherency_exploration.explore output as 33-35 combination candidates.

    obligationRefs are those the caller's explicit obligation match rules gave; none are inferred. A result for
    another profile/snapshot is returned as `rejected`. out_of_scope keeps its reason apart from `unexplored`;
    an unsourced expectation stays unknown. Registration never marks anything explored, approved or verified.
    """
    if result.get("profile") != profile_id:
        return dict(registered=[], rejected=[dict(id="*", reason="profile_mismatch")], behaviorVerified=False)
    if snapshot is not None and result.get("snapshot") != snapshot:
        return dict(registered=[], rejected=[dict(id="*", reason="snapshot_mismatch")], behaviorVerified=False)
    ids = [i["id"] for i in result["items"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate candidate id")
    registered = [dict(
        id=i["id"], source="coherency_contract", kind="coherency_combination", profileId=profile_id,
        snapshot=result.get("snapshot"), scope=dict(ops=i["ops"], relation=i["relation"], modifier=i["modifier"]),
        explorationState=i["status"], reason=i["reason"], sourceAnchorRefs=list(i["sourceAnchorRefs"]),
        reviewState="candidate", obligationRefs=list(i["obligationRefs"]),
        unknownChannels=["expected"] if i["expected"] == "unknown" else []) for i in result["items"]]
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=[], behaviorVerified=False)


def register_csr_candidates(result, profile_id, spec_version=None):
    """Register docs/37 s8.3 register_map_exploration.explore output as 33-35 combination candidates.

    Every axis is registered (explored cases one by one; unexplored/not_applicable axes as one entry) with the axis
    obligationRefs given by the caller; nothing is inferred. A result for another profile/spec version is returned
    as `rejected`. Expectations that stay unknown are listed in unknownChannels. Registration never marks anything
    approved or verified.
    """
    if result.get("profileId") != profile_id:
        return dict(registered=[], rejected=[dict(id="*", reason="profile_mismatch")], behaviorVerified=False)
    if spec_version is not None and result.get("specVersion") != spec_version:
        return dict(registered=[], rejected=[dict(id="*", reason="version_mismatch")], behaviorVerified=False)
    cases = {c["id"]: c for c in result["cases"]}
    registered = []
    for axis, info in result["axes"].items():
        common = dict(source="csr_contract", kind=axis, profileId=profile_id, specVersion=result.get("specVersion"),
                      reviewState="candidate", obligationRefs=list(info["obligationRefs"]))
        if info["status"] == "explored":
            for cid in info["caseIds"]:
                unknown = sorted(k for k, v in cases[cid]["expectations"].items() if v["value"] == "unknown")
                registered.append(dict(common, id=cid, explorationState="explored", reason=None,
                                       inputs=dict(cases[cid]["inputs"]), unknownChannels=unknown))
        else:
            registered.append(dict(common, id=f"CSR-{axis}", explorationState=info["status"],
                                   reason=info.get("reason"), unknownChannels=[]))
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=[], behaviorVerified=False)


def register_performance_candidates(result, profile_id, spec_version=None):
    """Register docs/48 s9.3 performance_exploration.explore_contract output as 33-35 combination candidates.

    Each axis becomes one entry (registered axes use their caseRef as id; others PERF-<axis>). Obligation refs are
    the caller's explicit ones only. A result for another profile/spec version is returned as `rejected`.
    Registration never marks anything approved or verified.
    """
    if result.get("profileId") != profile_id:
        return dict(registered=[], rejected=[dict(id="*", reason="profile_mismatch")], behaviorVerified=False)
    if spec_version is not None and result.get("specVersion") != spec_version:
        return dict(registered=[], rejected=[dict(id="*", reason="version_mismatch")], behaviorVerified=False)
    registered = []
    for a in result["axes"]:
        is_reg = a["status"] == "registered"
        registered.append(dict(
            id=a["caseRef"] if is_reg else f"PERF-{a['axis']}", source="performance_contract", kind=a["axis"],
            profileId=profile_id, specVersion=result.get("specVersion"), snapshot=result.get("snapshot"),
            instanceScope=result.get("instanceScope"), reviewState="candidate",
            explorationState=a["status"], reason=a.get("reason"), anchorRef=a.get("anchorRef"),
            caseRegistration=a.get("caseRegistration"), evaluation=a["evaluation"],
            obligationRefs=list(a.get("obligationRefs", []))))
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=[], behaviorVerified=False)


def register_performance_pairs(result, profile_id, snapshot, spec_version=None):
    """Register registered or unknown pairs of explore_pairs output as 33-35 candidates; unexplored pairs are not registered.

    A result for another profile/spec version is returned as `rejected`. Registration never marks anything approved
    or verified.
    """
    if result.get("profileId") != profile_id:
        return dict(registered=[], rejected=[dict(id="*", reason="profile_mismatch")], behaviorVerified=False)
    if spec_version is not None and result.get("specVersion") != spec_version:
        return dict(registered=[], rejected=[dict(id="*", reason="version_mismatch")], behaviorVerified=False)
    registered = []
    for item in result["items"]:
        v = item["value"]
        state = v["combinationState"]
        if state == "unexplored":
            continue
        a, b = v["axes"]
        registered.append(dict(
            id=v["caseRef"] if state == "registered" else f"PERF-PAIR-{a}+{b}", source="performance_contract",
            kind="simultaneous_pair", axes=list(v["axes"]), profileId=profile_id, specVersion=result.get("specVersion"),
            snapshot=snapshot, reviewState="candidate", explorationState=state, reason=v["reason"],
            anchorRef=v["anchorRef"], caseRegistration=v["caseRegistration"], evaluation=v["evaluation"],
            obligationRefs=list(v["obligationRefs"])))
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=[], behaviorVerified=False)


def mark_performance_stale(registered, spec_version, snapshot=None, obligation_ids=None, profile_id=None):
    """Flag performance candidates whose spec version, snapshot, profile or 09 obligations changed as stale.

    Stale candidates are kept, not deleted. A check is applied only when its comparison value is given.
    """
    def is_stale(c):
        if c["specVersion"] != spec_version:
            return True
        if snapshot is not None and c.get("snapshot") != snapshot:
            return True
        if profile_id is not None and c.get("profileId") != profile_id:
            return True
        return obligation_ids is not None and any(r not in obligation_ids for r in c.get("obligationRefs", []))
    return [dict(c, stale=is_stale(c)) for c in registered]


def plan_performance_candidates(table_id, result, profile_id, spec_version=None, pairs=None, cursor=None, page_size=50):
    """Register performance axes (and optional pairs) as 33-35 candidates and queue the rows that still need work."""
    from exploration_plan import new_cursor, page
    from decision_table import performance_candidate_rows
    registration = register_performance_candidates(result, profile_id, spec_version)
    registered, rejected = list(registration["registered"]), list(registration["rejected"])
    if pairs is not None and not rejected:
        pair_registration = register_performance_pairs(pairs, profile_id, result["snapshot"], spec_version)
        registered += pair_registration["registered"]
        rejected += pair_registration["rejected"]
    ids = [c["id"] for c in registered]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate candidate id")
    rows, registrations = performance_candidate_rows(table_id, profile_id, registered)
    plan = dict(id="perf-" + table_id, revision=spec_version)
    queue, next_cursor = page(plan, cursor or new_cursor(plan["id"], plan["revision"]), len(rows),
                              lambda i: rows[i], size=page_size)
    return dict(rows=rows, registrations=registrations, rejected=rejected, queue=queue, cursor=next_cursor,
                behaviorVerified=False)


def register_chiplet_candidates(report, profile_id, snapshot_id=None):
    """Register docs/53 s9.3 chiplet_exploration.explore output as 33-35 combination candidates.

    One entry per (link, axis); registered rows use their caseRefs (one entry per case), other states use
    CHIPLET-<link>/<axis>. Obligation refs are the caller's explicit ones only. A report for another
    profile/snapshot is returned as `rejected`. Registration never marks anything approved or verified.
    """
    if report.get("profileId") != profile_id:
        return dict(registered=[], rejected=[dict(id="*", reason="profile_mismatch")], behaviorVerified=False)
    if snapshot_id is not None and report.get("snapshotId") != snapshot_id:
        return dict(registered=[], rejected=[dict(id="*", reason="version_mismatch")], behaviorVerified=False)
    registered = []
    for row in report["rows"]:
        ids = row["caseRefs"] if row["state"] == "registered" else [f"CHIPLET-{row['key']}"]
        for cid in ids:
            registered.append(dict(
                id=cid, source="chiplet_contract", kind=row["axis"], linkId=row["linkId"], profileId=profile_id,
                snapshotId=report.get("snapshotId"), reviewState="candidate", explorationState=row["state"],
                reason="; ".join(row["reasons"]) or None, obligationRefs=list(row["obligationRefs"])))
    ids = [r["id"] for r in registered]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate candidate id")
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=[], behaviorVerified=False)


LIFECYCLE_MARKER_KINDS = ("request", "accept", "abort", "release")


def lifecycle_markers(events):
    """Show request/accept/abort/release as separate markers per transaction (EXT-113 candidate).

    Uses the ledger's structured key; histories of different keys are never merged.
    Other event kinds are listed by id only. Invalid events are reported, not shown.
    """
    from transaction_lifecycle import evaluate
    result = evaluate(events)
    by_id = {e["id"]: e for e in events if isinstance(e, dict) and isinstance(e.get("id"), str)}
    transactions = []
    for t in result["transactions"]:
        markers, others = [], []
        for event_id in t["events"]:
            e = by_id[event_id]
            if e["kind"] in LIFECYCLE_MARKER_KINDS:
                markers.append(dict(eventId=event_id, kind=e["kind"], origin=e["origin"],
                                    order=e.get("order"), orderKnown="order" in e))
            else:
                others.append(event_id)
        transactions.append(dict(transactionKey=t["transactionKey"], state=t["state"],
                                 markers=markers, otherEventIds=others, findings=t["findings"]))
    return dict(transactions=transactions, counts=result["counts"],
                invalidEvents=result["invalidEvents"], candidate=True, behaviorVerified=False)


def arbitration_interaction_candidates(table_id, profile_id, rows):
    """Register the interaction-kind arbitration_exploration.explore() rows (docs/43 9.3) for 34.

    Each candidate names the interacting dimensions only; timing and resource relations stay
    undeclared and behavior is never verified. Returns (candidates, registrations)."""
    from decision_table import arbitration_candidate_rows
    registered, registrations = arbitration_candidate_rows(table_id, profile_id, rows, kind="interaction")
    return ([dict(id=r["id"], candidateId=r["candidateId"], dimensions=r["dimensions"],
                  timing="unknown", resource="unknown", behaviorVerified=False) for r in registered],
            registrations)


def plan_arbitration_candidates(table_id, profile_id, snapshot, rows, cases=(), cursor=None, page_size=100):
    """Place arbitration_exploration rows on the 33 table, the 34 list and the 35 queue, one page at a time.

    cases: arbitration_exploration.expand_interactions() cases, queued after the candidates."""
    from exploration_plan import new_cursor, page
    from decision_table import arbitration_candidate_rows
    decision, decision_regs = arbitration_candidate_rows(table_id, profile_id, rows)
    interactions, interaction_regs = arbitration_interaction_candidates(table_id, profile_id, rows)
    items = decision + interactions + list(cases)
    plan = dict(id="arbitration-" + table_id, revision=snapshot)
    queue, next_cursor = page(plan, cursor or new_cursor(plan["id"], plan["revision"]), len(items),
                              lambda i: items[i], size=page_size)
    return dict(rows=decision, interactions=interactions, registrations={**decision_regs, **interaction_regs},
                queue=queue, cursor=next_cursor, behaviorVerified=False)


DFT_INTERACTION_FAMILIES = ("scan_enable_clock_reset", "mbist_start_functional", "done_repair", "fail_recovery")


def dft_interaction_candidates(table_id, profile_id, result):
    """Register the "x" families of dft_contract_exploration.explore() (docs/49 9.3) for 34.

    mode entry/exit is a single-mode pair and stays in 33 only. Timing and resource relations stay
    undeclared and behavior is never verified. Returns (candidates, registrations)."""
    from decision_table import dft_candidate_rows
    registered, registrations = dft_candidate_rows(table_id, profile_id, result, DFT_INTERACTION_FAMILIES)
    return ([dict(id=r["id"], candidateId=r["candidateId"], family=r["selections"]["dftFamily"], scope=r["scope"],
                  timing="unknown", resource="unknown", behaviorVerified=False) for r in registered],
            registrations)


POWER_INTERACTION_CATEGORIES = ("request_x_power_down", "wake_x_reset", "save_x_write", "restore_x_accept",
                                "isolation_x_boundary_output")


def power_interaction_candidates(table_id, profile_id, result):
    """Register the "x" categories of power_exploration.register() (docs/47 9.3) for 34.

    The per-state categories stay in 33 only. Timing and resource relations stay undeclared and
    behavior is never verified. Returns (candidates, registrations)."""
    from decision_table import power_candidate_rows
    selected = [c for c in result["candidates"] if c["category"] in POWER_INTERACTION_CATEGORIES]
    registered, registrations = power_candidate_rows(table_id, profile_id, selected)
    return ([dict(r, timing="unknown", resource="unknown", behaviorVerified=False) for r in registered],
            registrations)


def split_ref_pairs(split, ref_domains):
    """Pair the refs of a condition split by clock domain; refs in different (or undeclared)
    domains stay unexpanded and no timing relation is inferred between them."""
    refs = sorted(split.get("refs", []))
    pairs = []
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            da, db = ref_domains.get(a), ref_domains.get(b)
            timing = ("same_domain" if da is not None and da == db else
                      "cross_domain_unexpanded" if da is not None and db is not None else "domain_unknown")
            pairs.append(dict(refs=[a, b], timing=timing))
    return dict(pairs=pairs, behaviorVerified=False)


def register_clock_reset_candidates(result, obligations, profile_id, spec_version=None):
    """Register docs/40 s8.3 clock_reset_exploration.explore output as 33-35 combination candidates.

    `obligations` are explicit [{id, candidateRefs}] links to 09 obligations; nothing is inferred. A result for
    another profile/spec version is returned as `rejected`. unknown stays unknown, out_of_scope keeps its reason.
    Registration never marks anything explored, approved or verified.
    """
    if result.get("profileId") != profile_id:
        return dict(registered=[], rejected=[dict(id="*", reason="profile_mismatch")], behaviorVerified=False)
    if spec_version is not None and result.get("specVersion") != spec_version:
        return dict(registered=[], rejected=[dict(id="*", reason="version_mismatch")], behaviorVerified=False)
    ids = [c["id"] for c in result["candidates"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate candidate id")
    refs = {}
    for ob in obligations:
        for ref in ob["candidateRefs"]:
            if ref not in ids:
                raise ValueError(f"Obligation refers to unknown candidate: {ref}")
            refs.setdefault(ref, []).append(ob["id"])
    registered = [dict(
        id=c["id"], source="clock_reset_contract", kind=c["category"], profileId=profile_id,
        specVersion=result.get("specVersion"), operands=dict(c["operands"]), explorationState=c["explorationState"],
        reason=c.get("reason"), reviewState="candidate", obligationRefs=sorted(refs.get(c["id"], [])),
        unknownChannels=list(c["unknownChannels"])) for c in result["candidates"]]
    return dict(registered=sorted(registered, key=lambda r: r["id"]), rejected=[], behaviorVerified=False)


def interaction_diagnostics(expectations, resolved_anchors):
    """Report candidate gaps without deriving behavior from RTL or prose."""
    findings, literals = [], {}
    for expectation in expectations:
        key = expectation['id']
        value = expectation.get('value')
        if value is None or isinstance(value, str) and not value.strip():
            findings.append(dict(code='missing_value', expectationIds=[key]))
        refs = expectation.get('sourceAnchorRefs', [])
        if not refs:
            findings.append(dict(code='missing_basis', expectationIds=[key]))
        elif any(ref not in resolved_anchors for ref in refs):
            findings.append(dict(code='unresolved_basis', expectationIds=[key]))
        # Free text and expressions require human interpretation. Compare only
        # explicit integer literals at the same observation point.
        if isinstance(value, str) and re.fullmatch(r'[+-]?[0-9]{1,64}', value.strip()):
            point = (expectation['stepRef'], expectation['phase'], expectation['observable'])
            literals.setdefault(point, []).append((key, int(value)))
    for entries in literals.values():
        if len({value for _, value in entries}) > 1:
            findings.append(dict(code='conflicting_literals', expectationIds=[key for key, _ in entries]))
    return findings


def transaction_label(occurrence):
    return occurrence.get("transactionLabel") or occurrence.get("transactionRef")


OPC_NOT_DERIVED = ("OPC-02", "OPC-08", "OPC-10")
OPC_BOUNDARY_KINDS = ("complete", "abort")


def opc_diagnostics(case, operations):
    """Review candidates for OPC-01/03-07 from the registered structure only.

    OPC-02, OPC-08 and OPC-10 need specification rules that are not in the contract,
    so they are listed as not derived rather than inferred.
    """
    occurrences = {o["id"]: o for o in case["occurrences"]}
    stated = {e["stepRef"] for e in case["expectations"]}
    kinds = {(op, p["id"]): p.get("kind") for op, spec in operations.items() for p in spec["phases"]}
    findings = []

    def add(code, ids, step_ref):
        findings.append(dict(code=code, caseId=case["id"], reviewState="candidate",
                             occurrenceIds=list(ids), phaseIds=[occurrences[i]["phaseId"] for i in ids],
                             stepRef=step_ref))

    for occurrence in case["occurrences"]:
        if (kinds.get((occurrence["operationId"], occurrence["phaseId"])) in OPC_BOUNDARY_KINDS
                and occurrence["stepRef"] not in stated):
            add("OPC-04", [occurrence["id"]], occurrence["stepRef"])
    for relation in case["relations"]:
        left, right = occurrences[relation["from"]], occurrences[relation["to"]]
        ids, kind = (relation["from"], relation["to"]), relation["kind"]
        if right["stepRef"] not in stated:
            if kind == "same_edge":
                add("OPC-01", ids, right["stepRef"])
            elif kind in ("overlap", "during"):
                add("OPC-03", ids, right["stepRef"])
            elif kind == "interrupted_by":
                add("OPC-07", ids, right["stepRef"])
            lt, rt = transaction_label(left), transaction_label(right)
            if lt is not None and rt is not None and lt != rt:
                add("OPC-06", ids, right["stepRef"])
        if not occurrence_labels(left) or not occurrence_labels(right):
            add("OPC-05", ids, right["stepRef"])
    return findings


def event_order(left, right):
    """Order two {domainRef, edge, phase} events without inferring cross-domain timing.

    Only same-domain events are ordered, by (edge, phase). Post of edge N and
    pre of edge N+1 stay distinct events; no equality is assumed between them.
    """
    for event in (left, right):
        if (not isinstance(event.get('domainRef'), str) or not event['domainRef']
                or type(event.get('edge')) is not int or event['edge'] < 0
                or event.get('phase') not in SAMPLING_PHASES):
            raise ValueError('Invalid event reference')
    if left['domainRef'] != right['domainRef']:
        return dict(order='unknown', reason='different_domains')
    key = lambda e: (e['edge'], SAMPLING_PHASES.index(e['phase']))
    a, b = key(left), key(right)
    order = 'same' if a == b else 'before' if a < b else 'after'
    return dict(order=order, edgeDelta=right['edge'] - left['edge'],
                sameEdge=left['edge'] == right['edge'])


def expectation_events(steps, expectations):
    """Attach {domainRef, edge, phase} to expectations; skip those without a phase."""
    by_step = {step['id']: step for step in steps}
    events = {}
    for item in expectations:
        step, phase = by_step.get(item['stepRef']), item.get('phase')
        if step is None:
            raise ValueError('Unknown expectation step')
        if phase is not None:
            events[item['id']] = dict(domainRef=step['domainRef'], edge=step['edge'], phase=phase)
    return events


def sequence_diagnostics(steps, expectations):
    """Find explicit integer discontinuities across adjacent same-domain edges.

    This is a review candidate. Inputs or asynchronous signals may change
    between edges, so the comparison does not establish a behavioral failure.
    """
    by_step = {step['id']: (step['domainRef'], step['edge']) for step in steps}
    samples = {}
    for item in expectations:
        value = item.get('value')
        if (item.get('phase') not in ('pre', 'post') or not isinstance(value, str)
                or not re.fullmatch(r'[+-]?[0-9]{1,64}', value.strip())):
            continue
        domain, edge = by_step[item['stepRef']]
        observable = item.get('observableRef', item['observable'])
        if isinstance(observable, dict):
            observable = ('location', json.dumps(observable, sort_keys=True))
        key = domain, edge, observable
        samples.setdefault(key, {}).setdefault(item['phase'], []).append((item['id'], int(value)))
    findings = []
    for (domain, edge, observable), phases in samples.items():
        post = phases.get('post', [])
        pre = samples.get((domain, edge + 1, observable), {}).get('pre', [])
        if post and pre and len({value for _, value in post + pre}) > 1:
            findings.append(dict(code='discontinuous_literals',
                                 expectationIds=sorted({key for key, _ in post + pre})))
    return findings
