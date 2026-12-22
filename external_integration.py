"""docs/95 §8.2 external-tool sync procedure (#543) and §8.3 diagram/timing/MCP contract checks (#544).
Pure decision logic; no transport, no schema finalisation.
Anything the spec does not define is returned as state "unknown" rather than guessed."""
from __future__ import annotations

import hashlib
import itertools
import json

STATES = ("resolved", "ambiguous", "missing", "stale", "unsupported", "offline")
KINDS = ("instance", "port", "net", "signal_slice", "time_range", "diagram_element")
SERIES = frozenset(("expected", "observed"))


def check_capability(manifest, selection_kind):
    """Step 1. Unknown kind or kind not declared by the tool -> unsupported."""
    if not manifest or selection_kind not in KINDS:
        return "unsupported"
    return "resolved" if selection_kind in (manifest.get("selectionKinds") or []) else "unsupported"


def resolve_ids(artifact_ref, snapshot_id, profile_id, digest, id_map, external_id):
    """Steps 2-3. Pinned artifact must match the current profile and digest; id_map maps external ID -> local IDs."""
    if artifact_ref.get("revisionDigest") != digest or artifact_ref.get("profileId") != profile_id:
        return {"state": "stale", "candidates": []}
    cands = list((id_map or {}).get(external_id, []))
    if not cands:
        return {"state": "missing", "candidates": []}
    if len(cands) > 1:
        return {"state": "ambiguous", "candidates": cands}
    return {"state": "resolved", "candidates": cands}


def may_auto_follow(follow_on, msg_snapshot, msg_profile, artifact_ref, cur_snapshot, cur_profile, cur_digest, mapping_approved):
    """All conditions required; none is inferred."""
    return bool(follow_on and mapping_approved and msg_snapshot == cur_snapshot and msg_profile == cur_profile
                and artifact_ref.get("profileId") == cur_profile and artifact_ref.get("revisionDigest") == cur_digest)


class SyncSession:
    def __init__(self, snapshot_id, profile_id, digest, manifest=None):
        self.snapshot_id, self.profile_id, self.digest = snapshot_id, profile_id, digest
        self.manifest = manifest
        self.online = True
        self.follow = False
        self.mapping_approved = False
        self.overlay = None        # last shown overlay; kept across disconnect
        self._epoch = itertools.count(1)
        self.selection_epoch = 0
        self._emitted = set()      # correlationTokens we sent
        self._handled = set()      # messageIds already processed

    def local_selection_changed(self):
        self.selection_epoch = next(self._epoch)
        return self.selection_epoch

    def request_selection(self, token):
        """Returns (token, epoch); the epoch is passed back with the external response."""
        self._emitted.add(token)
        return token, self.selection_epoch

    def disconnect(self):
        self.online = False

    def reconnect(self):
        self.online = True

    def status(self):
        return {"state": "resolved" if self.online else "offline", "overlay": self.overlay, "viewerUsable": True}

    def on_message(self, msg, id_map, request_epoch=None):
        """Inbound SelectionMessage. Never emits a new request (no re-fire)."""
        if not self.online:
            return {"state": "offline", "overlay": self.overlay, "fire": False}
        if msg.get("messageId") in self._handled:
            return {"state": "ignored", "reason": "duplicate", "fire": False}
        self._handled.add(msg.get("messageId"))
        is_echo = msg.get("correlationToken") in self._emitted
        if is_echo and request_epoch is not None and request_epoch != self.selection_epoch:
            return {"state": "discarded", "reason": "selection_changed", "fire": False}
        if msg.get("cause") == "programmatic" and not is_echo:
            return {"state": "ignored", "reason": "programmatic", "fire": False}
        kind = msg.get("selectionKind")
        if check_capability(self.manifest, kind) != "resolved":
            return {"state": "unsupported", "fire": False, "overlay": self.overlay}
        if msg.get("snapshotId") != self.snapshot_id or msg.get("profileId") != self.profile_id:
            return {"state": "stale", "fire": False, "overlay": self.overlay}
        ref = msg.get("artifactRef") or {}
        ext_id = (msg.get("selectionPayload") or {}).get("elementId")
        r = resolve_ids(ref, self.snapshot_id, self.profile_id, self.digest, id_map, ext_id)
        out = {"state": r["state"], "candidates": r["candidates"], "fire": False, "overlay": self.overlay}
        if r["state"] == "resolved":
            if is_echo or may_auto_follow(self.follow, msg.get("snapshotId"), msg.get("profileId"), ref,
                                          self.snapshot_id, self.profile_id, self.digest, self.mapping_approved):
                self.overlay = {"target": r["candidates"][0], "cause": "programmatic"}
                out["overlay"] = self.overlay
            else:
                out["needsUserAction"] = True
        return out

    def choose_candidate(self, candidate):
        """User picks from the ambiguous list."""
        self.overlay = {"target": candidate, "cause": "user"}
        return self.overlay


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
