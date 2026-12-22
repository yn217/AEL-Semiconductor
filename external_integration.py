"""Pure contract checks for diagram, timing and MCP integration (docs/95 8.3).

Unknown or unsupported input yields an explicit status, never a guessed mapping.
"""
import hashlib
import json

KINDS = frozenset("instance port net signal_slice time_range diagram_element".split())
SERIES = frozenset(("expected", "observed"))


def digest(value):
    return "sha256:" + hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def resolve_selection(message, current, elements):
    """Map an external selection onto registered element IDs.

    elements: {elementId: [paths]} registered for the pinned diagram. Equal IDs under
    different hierarchy paths are ambiguous, not merged. Returns (status, candidates).
    """
    kind = message.get("selectionKind")
    if kind not in KINDS:
        return "unsupported", []
    if (message.get("snapshotId"), message.get("profileId")) != (current["snapshotId"], current["profileId"]):
        return "stale", []
    if message.get("artifactRef", {}).get("revisionDigest") != current["artifactDigest"]:
        return "stale", []
    payload = message.get("selectionPayload") or {}
    eid, path = payload.get("elementId"), payload.get("path")
    paths = elements.get(eid)
    if not paths:
        return "missing", []
    if path is not None:
        return ("resolved", [path]) if path in paths else ("missing", [])
    return ("resolved", list(paths)) if len(paths) == 1 else ("ambiguous", sorted(paths))


def make_overlay(base_svg, highlights, resolved_ids):
    """Overlay is a separate object; only IDs resolved in the base are kept.

    Returns the overlay plus unsupported IDs. The base drawing digest is unchanged by design.
    """
    items = [h for h in highlights if h in resolved_ids]
    return dict(baseDigest=digest(base_svg), highlights=items,
                unsupported=[h for h in highlights if h not in resolved_ids])


def time_ref(ref):
    """Validate a timing reference; returns a normalized tuple or raises ValueError."""
    if not isinstance(ref, dict) or not ref.get("signalId") or ref.get("series") not in SERIES:
        raise ValueError("signalId and series (expected/observed) are required")
    if "localEdge" in ref:
        if not ref.get("domainRef") or not isinstance(ref["localEdge"], int) or isinstance(ref["localEdge"], bool):
            raise ValueError("cycle reference needs domainRef and integer localEdge")
        return ("cycle", ref["domainRef"], ref["localEdge"], ref["series"])
    if "tick" in ref:
        if not ref.get("unit") or not isinstance(ref["tick"], int) or isinstance(ref["tick"], bool):
            raise ValueError("absolute time needs integer tick and unit")
        return ("absolute", ref["unit"], ref["tick"], ref["series"])
    raise ValueError("time basis (domainRef/localEdge or tick/unit) is required")


def same_axis(a, b):
    """True/False when comparable; None (unknown) when axes differ and must not be unified."""
    ka, kb = time_ref(a), time_ref(b)
    return ka[:2] == kb[:2] or None


def check_manifest(manifest):
    """Return a list of violations of the read-only initial capability rule."""
    problems = []
    if manifest.get("writeCapabilities") not in ([], ["draft"]):
        problems.append("writeCapabilities may only be empty or draft")
    return problems


def check_tools(tools):
    return [t["name"] for t in tools if not (t.get("annotations") or {}).get("readOnlyHint")]
