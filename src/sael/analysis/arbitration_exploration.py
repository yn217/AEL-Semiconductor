"""Arbitration combination-exploration candidates (docs/43 §9.3).

Lists the nine spec-named dimensions as candidates for the 33-35 exploration
plan and maps them to 09 verification obligations. It never decides priority,
pointer-update or lock rules, and never reports PASS or coverage.
"""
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


def explore(snapshot_id, profile, entries=None, obligations=None):
    """Return one record per spec-named candidate.

    entries: {candidateId: {state, basis, snapshotId, profileId}}.
      Missing entry -> unexplored. not_applicable/explored need a non-empty
      basis, otherwise the record is unknown. A different snapshot/profile
      makes the entry stale, not current.
    obligations: {candidateId: [obligation IDs]} from 09. Unmapped candidates
      are reported with obligationRefs=[] and obligationStatus="unmapped".
    """
    if not isinstance(snapshot_id, str) or not snapshot_id.strip() or not isinstance(profile, str) or not profile.strip():
        raise ValueError("Snapshot and profile are required")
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
                         snapshotId=snapshot_id, profileId=profile, state=state, basis=basis,
                         obligationRefs=refs,
                         obligationStatus="mapped" if refs else "unmapped",
                         verified=False))
    return rows


def summary(rows):
    """Count states separately so unexplored and not_applicable stay distinct."""
    counts = dict.fromkeys(STATES, 0)
    for row in rows:
        counts[row["state"]] += 1
    return dict(total=len(rows), byState=counts,
                unmappedObligations=[r["id"] for r in rows if r["obligationStatus"] == "unmapped"])


def decision_vector_page(snapshot_id, profile, requester_count, pointer_values, *, start=0, size=100):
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
    digest = hashlib.sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest()
    rows = []
    end = min(total, start + size)
    for ordinal in range(start, end):
        q, ready = divmod(ordinal, 2)
        q, lock = divmod(q, 2)
        mask, pointer = divmod(q, len(pointer_values))
        rows.append(dict(id="ARBV-" + hashlib.sha256(f"{digest}:{ordinal}".encode()).hexdigest()[:20],
                         ordinal=str(ordinal), requestMask=mask, pointer=pointer_values[pointer],
                         lock=bool(lock), ready=bool(ready), state="unexplored", expectedGrant=None,
                         pointerPost=None, verified=False))
    return dict(scopeDigest=digest, total=str(total), rows=rows, nextOrdinal=str(end) if end < total else None)
