"""EXT-141 candidate conflict hold (adoption-pending). Synthetic, in-memory; no approval, no I/O."""
from dataclasses import dataclass, field

COMPATIBLE, INCOMPATIBLE, STALE = "compatible", "incompatible", "stale"
CONFLICT_CANDIDATE = "conflict_candidate"


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    target: str
    input_version: str
    result_digest: str
    agent: str
    evidence: tuple = ()


@dataclass
class TargetLedger:
    target: str
    input_version: str
    first: Candidate = None
    others: list = field(default_factory=list)
    approved: str = None


class ConflictHold:
    """Never auto-approves; later results never replace earlier evidence or approval."""

    def __init__(self):
        self._ledgers = {}
        self._seen = set()

    def open_target(self, target, input_version):
        if target in self._ledgers:
            raise ValueError("target already open")
        self._ledgers[target] = TargetLedger(target, input_version)

    def submit(self, cand):
        if not isinstance(cand, Candidate) or any(
                not isinstance(v, str) or not v.strip()
                for v in (cand.candidate_id, cand.target, cand.input_version, cand.result_digest, cand.agent)):
            raise ValueError("candidate identity, version, digest and agent are required")
        if not isinstance(cand.evidence, tuple) or any(not isinstance(ref, str) or not ref.strip() for ref in cand.evidence):
            raise ValueError("evidence must contain immutable reference strings")
        ledger = self._ledgers.get(cand.target)
        if ledger is None:
            raise ValueError("unknown target")
        if cand.candidate_id in self._seen:
            raise ValueError("duplicate candidate id")
        self._seen.add(cand.candidate_id)
        if cand.input_version != ledger.input_version:
            kind = STALE
        elif ledger.first is None:
            ledger.first = cand
            return {"candidate": cand.candidate_id, "classification": COMPATIBLE, "hold": False}
        elif cand.result_digest == ledger.first.result_digest:
            kind = COMPATIBLE
        else:
            kind = CONFLICT_CANDIDATE
        ledger.others.append((cand, kind))
        return {"candidate": cand.candidate_id, "classification": kind,
                "hold": kind != COMPATIBLE}

    def approve(self, target, candidate_id, human):
        ledger = self._ledgers[target]
        if human is not True:
            raise PermissionError("approval requires a human")
        if ledger.approved is not None:
            raise ValueError("already approved; later approval would overwrite")
        allowed = {c.candidate_id for c in ([ledger.first] if ledger.first else [])}
        allowed |= {c.candidate_id for c, k in ledger.others if k == COMPATIBLE}
        if candidate_id not in allowed:
            raise ValueError("candidate is held, stale, or unknown")
        ledger.approved = candidate_id

    def report(self, target):
        ledger = self._ledgers[target]
        held = {c.candidate_id for c, k in ledger.others if k != COMPATIBLE}
        candidates = ([ledger.first] if ledger.first else []) + [c for c, _ in ledger.others]
        if any(k == CONFLICT_CANDIDATE for _, k in ledger.others):
            held.update(c.candidate_id for c in candidates if c.input_version == ledger.input_version)
        return {"target": target, "inputVersion": ledger.input_version,
                "first": ledger.first.candidate_id if ledger.first else None,
                "approved": ledger.approved,
                "classes": {c.candidate_id: k for c, k in ledger.others},
                "candidates": {c.candidate_id: {"inputVersion": c.input_version,
                    "resultDigest": c.result_digest, "agent": c.agent, "evidence": list(c.evidence)}
                    for c in candidates},
                "heldForHuman": sorted(held), "needsHuman": bool(held), "authoritative": False}
