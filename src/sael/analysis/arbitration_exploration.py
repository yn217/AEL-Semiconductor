"""Arbitration combination-exploration candidates (docs/43 §9.3).

Lists the nine spec-named dimensions as candidates for the 33-35 exploration
plan and maps them to 09 verification obligations. It never decides priority,
pointer-update or lock rules, and never reports PASS or coverage.
"""
import itertools
import re
import hashlib
import json

SOURCE = "docs/43-arbitration-contract.md#9.3"
STATES = ("unexplored", "explored", "not_applicable", "unknown", "stale")
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")

CANDIDATES = (
    ("request_bitmask", "decision", ("request_bitmask",)),
    ("pointer", "decision", ("pointer",)),
    ("lock", "decision", ("lock",)),
    ("ready", "decision", ("ready",)),
    ("withdraw", "interaction", ("request", "withdraw")),
    ("reset", "interaction", ("reset",)),
    ("grant_present_x_stall", "interaction", ("grant_present", "stall")),
    ("last_beat_accept_x_new_request", "interaction", ("last_beat_accept", "new_request")),
    ("lock_x_error", "interaction", ("lock", "error")),
)
IDS = tuple(c[0] for c in CANDIDATES)


def _refs(value, what):
    if not isinstance(value, (list, tuple)) or any(not isinstance(v, str) or not _ID.fullmatch(v) for v in value):
        raise ValueError(f"Invalid {what}")
    return list(value)


def explore(snapshot_id, profile, entries=None, obligations=None, instance_scope="unknown"):
    """Return one record per spec-named candidate.

    entries: {candidateId: {state, basis, snapshotId, profileId}}.
      Missing entry -> unexplored. not_applicable/explored need a non-empty
      basis, otherwise the record is unknown. A different snapshot/profile
      makes the entry stale, not current.
    obligations: {candidateId: [obligation IDs]} from 09. Unmapped candidates
      are reported with obligationRefs=[] and obligationStatus="unmapped".
    axes: applicability, reachability, expected definition, obligation and
      execution evidence are judged separately; only applicability can be
      derived from the exploration state, the rest stay unknown or absent.
    """
    if not isinstance(snapshot_id, str) or not snapshot_id.strip() or not isinstance(profile, str) or not profile.strip():
        raise ValueError("Snapshot and profile are required")
    if not isinstance(instance_scope, str) or not instance_scope.strip():
        raise ValueError("Instance scope must be a non-empty string")
    entries, obligations = entries or {}, obligations or {}
    for table in (entries, obligations):
        if set(table) - set(IDS):
            raise ValueError("Unknown candidate ID")
    rows = []
    for cid, kind, dims in CANDIDATES:
        entry = entries.get(cid)
        state, basis = "unexplored", None
        if entry is not None:
            state, basis = entry.get("state"), entry.get("basis")
            if state not in STATES:
                raise ValueError("Invalid exploration state")
            if state in ("explored", "not_applicable") and not (isinstance(basis, str) and basis.strip()):
                state = "unknown"
            elif (entry.get("snapshotId"), entry.get("profileId")) != (snapshot_id, profile):
                state = "stale"
        refs = _refs(obligations.get(cid, []), "obligation ID")
        rows.append(dict(id=cid, kind=kind, dimensions=list(dims), sourceRef=SOURCE,
                         sourceAnchors=[SOURCE], snapshotId=snapshot_id, profileId=profile,
                         instanceScope=instance_scope, approvalState="candidate",
                         state=state, basis=basis,
                         obligationRefs=refs,
                         obligationStatus="mapped" if refs else "unmapped",
                         axes=dict(applicability="not_applicable" if state == "not_applicable" else "unknown",
                                   reachability="unknown", expectedDefinition="unknown",
                                   obligation="mapped" if refs else "unmapped",
                                   executionEvidence="none_recorded"),
                         verified=False))
    return rows


def expand_interactions(snapshot_id, profile, points=None):
    """Expand each interaction candidate over the spec-declared points of its dimensions.

    points: {dimension: [point labels]} supplied by the spec reviewer. A candidate whose
      dimension has no declared points is unknown with no cases. Timing and resource stay
      unknown and no expected grant is set.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot_id, profile)):
        raise ValueError("Snapshot and profile are required")
    points = points or {}
    dimensions = {d for _, kind, dims in CANDIDATES if kind == "interaction" for d in dims}
    if set(points) - dimensions:
        raise ValueError("Unknown dimension")
    for labels in points.values():
        if (not isinstance(labels, (list, tuple)) or not labels or len(set(labels)) != len(labels)
                or any(not isinstance(v, str) or not _ID.fullmatch(v) for v in labels)):
            raise ValueError("Invalid points")
    out = []
    for cid, kind, dims in CANDIDATES:
        if kind != "interaction":
            continue
        missing = [d for d in dims if d not in points]
        if missing:
            out.append(dict(id=cid, status="unknown", missing=missing, cases=[]))
            continue
        cases = []
        for combo in itertools.product(*(points[d] for d in dims)):
            point = dict(zip(dims, combo))
            digest = hashlib.sha256(json.dumps([snapshot_id, profile, cid, point], sort_keys=True,
                                               separators=(",", ":")).encode()).hexdigest()[:20]
            cases.append(dict(id="ARBI-" + digest, candidateId=cid, snapshotId=snapshot_id, profileId=profile,
                              points=point, timing="unknown", resource="unknown", state="unexplored",
                              expectedGrant=None, verified=False))
        out.append(dict(id=cid, status="expanded", missing=[], cases=cases))
    return out


def summary(rows):
    """Count states separately so unexplored and not_applicable stay distinct."""
    counts = dict.fromkeys(STATES, 0)
    for row in rows:
        counts[row["state"]] += 1
    return dict(total=len(rows), byState=counts,
                unmappedObligations=[r["id"] for r in rows if r["obligationStatus"] == "unmapped"])


def decision_vector_page(snapshot_id, profile, requester_count, pointer_values, *, start=0, size=100,
                         instance_id=None, requester_ids=None):
    """List request-mask × pointer × lock × ready candidates without choosing a grant.

    Pointer values must be supplied by the specification. Their ordering does
    not define arbitration priority or pointer updates.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot_id, profile)):
        raise ValueError("Snapshot and profile are required")
    if type(requester_count) is not int or not 1 <= requester_count <= 256:
        raise ValueError("Requester count must be in 1..256")
    if (not isinstance(pointer_values, (list, tuple)) or not pointer_values
            or any(type(v) is not int or not 0 <= v < requester_count for v in pointer_values)
            or len(set(pointer_values)) != len(pointer_values)):
        raise ValueError("Distinct declared pointer values are required")
    if type(start) is not int or start < 0 or type(size) is not int or not 1 <= size <= 100:
        raise ValueError("Invalid vector page")
    total = (1 << requester_count) * len(pointer_values) * 4
    if start > total:
        raise ValueError("Vector offset outside scope")
    scope = [snapshot_id, profile, requester_count, list(pointer_values)]
    if instance_id is not None or requester_ids is not None:
        if not isinstance(instance_id, str) or not instance_id.strip():
            raise ValueError("Arbiter instance ID is required")
        if (not isinstance(requester_ids, (list, tuple)) or len(requester_ids) != requester_count
                or any(not isinstance(v, str) or not v.strip() for v in requester_ids)
                or len(set(requester_ids)) != requester_count):
            raise ValueError("Distinct ordered requester IDs are required")
        scope.append([instance_id, list(requester_ids)])
    digest = hashlib.sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest()
    rows = []
    end = min(total, start + size)
    for ordinal in range(start, end):
        q, ready = divmod(ordinal, 2)
        q, lock = divmod(q, 2)
        mask, pointer = divmod(q, len(pointer_values))
        rows.append(dict(id="ARBV-" + hashlib.sha256(f"{digest}:{ordinal}".encode()).hexdigest()[:20],
                         ordinal=str(ordinal), requestMask=mask if mask <= (1 << 53) - 1 else str(mask),
                         requestMaskDecimal=str(mask), pointer=pointer_values[pointer],
                         lock=bool(lock), ready=bool(ready), state="unexplored", expectedGrant=None,
                         pointerPost=None, verified=False))
    return dict(scopeDigest=digest, total=str(total), rows=rows, nextOrdinal=str(end) if end < total else None)
