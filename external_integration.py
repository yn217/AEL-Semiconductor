"""docs/95 §8.2 external-tool sync procedure (#543). Pure decision logic; no transport, no schema finalisation.
Anything the spec does not define is returned as state "unknown" rather than guessed."""
from __future__ import annotations

import itertools

STATES = ("resolved", "ambiguous", "missing", "stale", "unsupported", "offline")
KINDS = ("instance", "port", "net", "signal_slice", "time_range", "diagram_element")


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
