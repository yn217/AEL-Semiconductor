"""EXT-143 candidate: pin only explicitly used context identities, never source content."""
from sael.ai.ai_judgment_freshness import judgment_freshness


def pin_context(candidate_id, snapshot, used_refs, available_digests):
    if not candidate_id or not snapshot or not isinstance(used_refs, (list, tuple)):
        raise ValueError("candidate, snapshot and explicit used references are required")
    if any(not isinstance(r, str) or not r.strip() for r in used_refs):
        raise ValueError("invalid context reference")
    return dict(id=candidate_id, snapshot=snapshot,
                dependencies={r: available_digests.get(r) for r in sorted(set(used_refs))})


def freshness(candidate, current_digests):
    return judgment_freshness(candidate, current_digests)
