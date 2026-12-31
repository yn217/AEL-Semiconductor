"""docs/95 §8.2 external-tool sync procedure (#543) and §8.3 diagram/timing/MCP contract checks (#544).
Pure decision logic; no transport, no schema finalisation.
Anything the spec does not define is returned as state "unknown" rather than guessed."""
from __future__ import annotations

import hashlib
import itertools
import json
from copy import deepcopy

STATES = ("resolved", "ambiguous", "missing", "stale", "unsupported", "offline")
KINDS = ("instance", "port", "net", "signal_slice", "time_range", "diagram_element")
SERIES = frozenset(("expected", "observed"))


def check_capability(manifest, selection_kind):
    """Step 1. Unknown kind or kind not declared by the tool -> unsupported."""
    if not isinstance(manifest, dict) or selection_kind not in KINDS:
        return "unsupported"
    kinds = manifest.get("selectionKinds")
    return "resolved" if isinstance(kinds, (list, tuple)) and selection_kind in kinds else "unsupported"


def artifact_version_matches(artifact_ref, profile_id, digest):
    """Require both pieces of artifact identity before resolving a selection."""
    return (isinstance(artifact_ref, dict) and isinstance(profile_id, str) and bool(profile_id)
            and isinstance(digest, str) and bool(digest)
            and artifact_ref.get("profileId") == profile_id
            and artifact_ref.get("revisionDigest") == digest)


def resolve_ids(artifact_ref, snapshot_id, profile_id, digest, id_map, external_id):
    """Steps 2-3. Pinned artifact must match the current profile and digest; id_map maps external ID -> local IDs."""
    if not artifact_version_matches(artifact_ref, profile_id, digest):
        return {"state": "stale", "candidates": []}
    if not isinstance(external_id, str) or not external_id or not isinstance(id_map, dict):
        return {"state": "missing", "candidates": []}
    values = id_map.get(external_id, [])
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple)) or any(not isinstance(v, str) or not v.strip() for v in values):
        return {"state": "missing", "candidates": []}
    cands = list(dict.fromkeys(values))
    if not cands:
        return {"state": "missing", "candidates": []}
    if len(cands) > 1:
        return {"state": "ambiguous", "candidates": cands}
    return {"state": "resolved", "candidates": cands}


def may_auto_follow(follow_on, msg_snapshot, msg_profile, artifact_ref, cur_snapshot, cur_profile, cur_digest, mapping_approved):
    """All conditions required; none is inferred."""
    return bool(follow_on is True and mapping_approved is True and isinstance(artifact_ref, dict)
                and all(isinstance(v, str) and v.strip() for v in (msg_snapshot, msg_profile, cur_snapshot,
                                                                   cur_profile, cur_digest))
                and msg_snapshot == cur_snapshot and msg_profile == cur_profile
                and artifact_ref.get("profileId") == cur_profile and artifact_ref.get("revisionDigest") == cur_digest)


def _selection_key(message):
    """Use the full hierarchy when supplied so equal leaf IDs cannot be merged."""
    payload = message.get("selectionPayload") or {}
    if not isinstance(payload, dict):
        return None
    path = payload.get("path", payload.get("pathSegments"))
    if path is not None:
        if isinstance(path, list) and path and all(isinstance(part, str) and part and "/" not in part for part in path):
            key = "/".join(path)
        elif isinstance(path, str) and path:
            key = path
        else:
            return None
        if message.get("selectionKind") in ("port", "net", "signal_slice"):
            element = payload.get("elementId")
            return key + "/" + element if isinstance(element, str) and element and "/" not in element else None
        return key
    return payload.get("elementId")


def _slice_targets(message, mapping):
    """A signal ID alone cannot establish a bit range or clock domain."""
    payload = message.get("selectionPayload") or {}
    key = _selection_key(message)
    if not key or not isinstance(mapping, dict):
        return dict(state="missing", candidates=[])
    entries = mapping.get(key, [])
    entries = entries if isinstance(entries, (list, tuple)) else [entries]
    requested = payload.get("bitRange") or {}
    candidates = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("bitRange"), dict):
            continue
        bounds = entry["bitRange"]
        numbers = [requested.get("lsb"), requested.get("msb"), bounds.get("lsb"), bounds.get("msb")]
        if (any(type(v) is not int for v in numbers) or not 0 <= numbers[2] <= numbers[0] <= numbers[1] <= numbers[3]
                or not payload.get("domainRef") or entry.get("domainRef") != payload["domainRef"]):
            continue
        target = entry.get("targetId")
        if isinstance(target, str) and target and target not in candidates:
            candidates.append(target)
    return dict(state="resolved" if len(candidates) == 1 else "ambiguous" if candidates else "missing",
                candidates=candidates)


class SyncSession:
    def __init__(self, snapshot_id, profile_id, digest, manifest=None, *, active_domain=None, time_unit=None):
        self.snapshot_id, self.profile_id, self.digest = snapshot_id, profile_id, digest
        self.manifest = manifest
        self.active_domain, self.time_unit = active_domain, time_unit
        self.online = True
        self.follow = False
        self.mapping_approved = False
        self._approved_mapping = None
        self.overlay = None        # last shown overlay; kept across disconnect
        self._epoch = itertools.count(1)
        self.selection_epoch = 0
        self._emitted = {}         # correlationToken -> selection epoch at request time
        self._reflected = set()    # correlationTokens whose reflection was already processed
        self._handled = set()      # messageIds already processed
        self._choices = []
        self._choice_context = None
        self._choice_targets = {}
        self._active_token = None
        self._active_message = None

    def _clear_choices(self):
        self._choices = []
        self._choice_context = None
        self._choice_targets = {}

    def _context(self):
        return self.snapshot_id, self.profile_id, self.digest, self.selection_epoch

    def approve_mapping(self, artifact_ref, mapping, manifest=None):
        """Pin approval to the exact artifact, project scope and mapping content."""
        if (not artifact_version_matches(artifact_ref, self.profile_id, self.digest)
                or not artifact_ref.get("toolId") or not artifact_ref.get("artifactId")
                or not self.snapshot_id or not isinstance(mapping, dict)):
            raise ValueError("Current artifact and mapping required")
        manifest = manifest or self.manifest
        if (not isinstance(manifest, dict) or manifest.get("toolId") != artifact_ref["toolId"]
                or not manifest.get("toolVersion") or not manifest.get("contractVersion")):
            raise ValueError("Current capability manifest required")
        self._approved_mapping = (self.snapshot_id, self.profile_id, deepcopy(artifact_ref), digest(mapping),
                                  digest(manifest))
        self.mapping_approved = True

    def _mapping_allowed(self, message, mapping, manifest=None):
        if self.mapping_approved is not True:
            return False
        if message.get("type") != "SelectionMessage" and self._approved_mapping is None:
            return True  # Legacy callers provide the approval flag directly.
        manifest = manifest or self.manifest
        if not isinstance(manifest, dict):
            return False
        return self._approved_mapping == (self.snapshot_id, self.profile_id,
                                          message.get("artifactRef"), digest(mapping), digest(manifest))

    def _offer_choices(self, candidates, targets=None):
        self._choices = list(candidates)
        self._choice_context = self._context()
        self._choice_targets = dict(targets or {})

    def _resolve_message(self, message, id_map, manifest):
        if message.get("type") == "SelectionMessage" and message.get("selectionKind") == "signal_slice":
            ref = message.get("artifactRef")
            if not artifact_version_matches(ref, self.profile_id, self.digest):
                return dict(state="stale", candidates=[])
            return _slice_targets(message, id_map)
        if message.get("selectionKind") == "time_range":
            payload = message.get("selectionPayload") or {}
            if not isinstance(payload, dict):
                return dict(state="unsupported", candidates=[])
            signal = resolve_ids(message.get("artifactRef"), self.snapshot_id, self.profile_id, self.digest,
                                 id_map, payload.get("elementId"))
            if signal["state"] not in ("resolved", "ambiguous"):
                return signal
            current = dict(snapshotId=self.snapshot_id, profileId=self.profile_id, artifactDigest=self.digest,
                           activeDomain=self.active_domain, timeUnit=self.time_unit)
            # Check the coordinate independently of the choice of signal.
            probe_map = dict(id_map, **{payload["elementId"]: signal["candidates"][0]})
            resolved = resolve_selection(message, current, manifest, probe_map, False)
            if resolved["status"] != "resolved":
                return dict(state=resolved["status"], candidates=[])
            targets = {s: dict(signalId=s, coordinate=resolved["candidates"][0]) for s in signal["candidates"]}
            if signal["state"] == "ambiguous":
                return dict(state="ambiguous", candidates=signal["candidates"], targets=targets)
            return dict(state="resolved", candidates=[next(iter(targets.values()))])
        return resolve_ids(message.get("artifactRef"), self.snapshot_id, self.profile_id, self.digest,
                           id_map, _selection_key(message))

    def local_selection_changed(self):
        self.selection_epoch = next(self._epoch)
        self._clear_choices()
        self._active_token = None
        self._active_message = None
        return self.selection_epoch

    def request_selection(self, token):
        """Returns (token, epoch); the epoch is passed back with the external response."""
        self._emitted[token] = self.selection_epoch
        return token, self.selection_epoch

    def disconnect(self):
        self.online = False
        # Invalidate in-flight responses even if the tool reconnects before they arrive.
        self.local_selection_changed()

    def reconnect(self):
        self.online = True

    def status(self):
        return {"state": "resolved" if self.online else "offline", "overlay": self.overlay, "viewerUsable": True}

    async def synchronize(self, transport, message, id_map):
        """Follow a selection through an injected read-only external transport.

        The transport supplies async get_capability(), get_artifact(ref), and
        request_selection(message, target). No particular external API is assumed.
        The pinned reference and selection epoch are checked across each await.
        """
        def stop(state, **extra):
            return dict(state=state, overlay=self.overlay, fire=False, **extra)

        if not isinstance(message, dict):
            return stop("unknown", reason="invalid_message")
        message = deepcopy(message)
        id_map = deepcopy(id_map)
        if not self.online:
            return stop("offline")
        token = message.get("correlationToken")
        if not isinstance(token, str) or not token.strip() or message.get("cause") == "programmatic" or token in self._emitted:
            return stop("ignored", reason="programmatic_or_duplicate")
        if (message.get("cause") != "user" or not isinstance(message.get("messageId"), str)
                or not message["messageId"].strip()):
            return stop("unknown", reason="invalid_message")
        if token != self._active_token:
            self.local_selection_changed()
            self._active_token = token
            self._active_message = deepcopy(message)
        elif message != self._active_message:
            return stop("stale", reason="correlation_token_reused")
        epoch = self.selection_epoch
        context = (self.snapshot_id, self.profile_id, self.digest)

        def changed():
            return epoch != self.selection_epoch or context != (self.snapshot_id, self.profile_id, self.digest)

        try:
            capability = await transport.get_capability()
            if not self.online:
                return stop("offline")
            if changed():
                return stop("discarded", reason="selection_changed")
            if not isinstance(capability, dict) or check_capability(capability, message.get("selectionKind")) != "resolved":
                return stop("unsupported")
            if message.get("type") == "SelectionMessage":
                contract = negotiate_selection(capability, message, {})
                if contract["status"] != "resolved":
                    return stop(contract["status"], diagnostics=contract.get("diagnostics", []))
            ref = message.get("artifactRef") or {}
            if not isinstance(ref, dict):
                return stop("unknown", reason="invalid_reference")
            if (not capability.get("toolId") or ref.get("toolId") != capability["toolId"]
                    or not ref.get("artifactId") or not capability.get("toolVersion")
                    or not capability.get("contractVersion")):
                return stop("unknown", reason="incomplete_capability_or_reference")
            artifact = await transport.get_artifact(ref)
            if not self.online:
                return stop("offline")
            if changed():
                return stop("discarded", reason="selection_changed")
            if not isinstance(artifact, dict) or any(artifact.get(k) != ref.get(k) for k in
                    ("toolId", "artifactId", "profileId", "revisionDigest", "kind", "sourceMapDigest") if k in ref):
                return stop("stale")
            if (message.get("snapshotId"), message.get("profileId")) != context[:2]:
                return stop("stale")
            resolved = self._resolve_message(message, id_map, capability)
            if resolved["state"] != "resolved":
                self._clear_choices()
                if resolved["state"] == "ambiguous":
                    self._offer_choices(resolved["candidates"], resolved.get("targets"))
                return stop(resolved["state"], candidates=resolved["candidates"])
            if not may_auto_follow(self.follow, *context[:2], artifact, *context,
                                   self._mapping_allowed(message, id_map, capability)):
                return stop("resolved", candidates=resolved["candidates"], needsUserAction=True)
            # Remember the epoch before making the request. A later response cannot replace it.
            if token in self._emitted:
                return stop("ignored", reason="duplicate")
            self.manifest = deepcopy(capability)
            self.request_selection(token)
            response = await transport.request_selection(message, resolved["candidates"][0])
            if not self.online:
                return stop("offline")
            if changed():
                return stop("discarded", reason="selection_changed")
            if (not isinstance(response, dict) or not response.get("messageId") or response.get("correlationToken") != token
                    or response.get("artifactRef") != artifact
                    or response.get("selectionKind") != message.get("selectionKind")
                    or response.get("selectionPayload") != message.get("selectionPayload")):
                return stop("stale", reason="response_mismatch")
            return self.on_message(response, id_map, request_epoch=epoch)
        except (ConnectionError, TimeoutError, OSError):
            self.disconnect()
            return stop("offline")

    def on_message(self, msg, id_map, request_epoch=None):
        """Inbound SelectionMessage. Never emits a new request (no re-fire)."""
        if not isinstance(msg, dict) or any(not isinstance(msg.get(k), str) or not msg[k].strip()
                                            for k in ("messageId", "correlationToken", "cause")):
            return {"state": "unknown", "reason": "invalid_message", "fire": False, "overlay": self.overlay}
        if not self.online:
            return {"state": "offline", "overlay": self.overlay, "fire": False}
        if msg.get("messageId") in self._handled:
            return {"state": "ignored", "reason": "duplicate", "fire": False}
        self._clear_choices()
        if msg.get("cause") not in ("user", "programmatic"):
            return {"state": "unknown", "reason": "unknown_cause", "fire": False, "overlay": self.overlay}
        self._handled.add(msg.get("messageId"))
        token = msg.get("correlationToken")
        is_echo = token in self._emitted
        if is_echo:
            if token in self._reflected:
                return {"state": "ignored", "reason": "reflected", "fire": False, "overlay": self.overlay}
            epoch = self._emitted[token]
            if epoch != self.selection_epoch or (request_epoch is not None and request_epoch != epoch):
                return {"state": "discarded", "reason": "selection_changed", "fire": False}
        elif msg.get("cause") == "programmatic":
            return {"state": "ignored", "reason": "programmatic", "fire": False}
        kind = msg.get("selectionKind")
        if check_capability(self.manifest, kind) != "resolved":
            return {"state": "unsupported", "fire": False, "overlay": self.overlay}
        if msg.get("snapshotId") != self.snapshot_id or msg.get("profileId") != self.profile_id:
            return {"state": "stale", "fire": False, "overlay": self.overlay}
        ref = msg.get("artifactRef") or {}
        if not isinstance(ref, dict) or (self.manifest and self.manifest.get("toolId")
                                         and ref.get("toolId") != self.manifest["toolId"]):
            return {"state": "stale", "fire": False, "overlay": self.overlay}
        if msg.get("type") == "SelectionMessage":
            contract = negotiate_selection(self.manifest, msg, {})
            if contract["status"] != "resolved":
                return {"state": contract["status"], "fire": False, "overlay": self.overlay}
        if not is_echo and msg.get("cause") == "user":
            self.local_selection_changed()
        r = self._resolve_message(msg, id_map, self.manifest)
        if is_echo:
            self._reflected.add(token)
        if r["state"] == "ambiguous":
            self._offer_choices(r["candidates"], r.get("targets"))
        out = {"state": r["state"], "candidates": r["candidates"], "fire": False, "overlay": self.overlay}
        if r["state"] == "resolved":
            if may_auto_follow(self.follow, msg.get("snapshotId"), msg.get("profileId"), ref,
                                          self.snapshot_id, self.profile_id, self.digest,
                                          self._mapping_allowed(msg, id_map)):
                self.overlay = {"target": r["candidates"][0], "cause": "programmatic"}
                if msg.get("type") == "SelectionMessage":
                    self.overlay["selectionPayload"] = deepcopy(msg.get("selectionPayload"))
                out["overlay"] = self.overlay
            else:
                out["needsUserAction"] = True
        return out

    def choose_candidate(self, candidate):
        """User picks from the ambiguous list."""
        if not self.online or self._choice_context != self._context() or candidate not in self._choices:
            raise ValueError("candidate was not offered by the current mapping")
        target = self._choice_targets.get(candidate, candidate)
        self._clear_choices()
        self.overlay = {"target": target, "cause": "user"}
        return self.overlay


def digest(value):
    return "sha256:" + hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def mapping_approval(snapshot_id, profile_id, artifact_ref, mapping, manifest):
    """Create a receipt after explicit user approval of this exact mapping."""
    if (not snapshot_id or not isinstance(mapping, dict) or not isinstance(artifact_ref, dict)
            or not artifact_ref.get("toolId") or not artifact_ref.get("artifactId")
            or artifact_ref.get("profileId") != profile_id or not artifact_ref.get("revisionDigest")
            or not isinstance(manifest, dict) or manifest.get("toolId") != artifact_ref["toolId"]
            or not manifest.get("toolVersion") or not manifest.get("contractVersion")):
        raise ValueError("Complete artifact identity and mapping required")
    return dict(snapshotId=snapshot_id, profileId=profile_id, artifactRef=deepcopy(artifact_ref),
                mappingDigest=digest(mapping), capabilityDigest=digest(manifest))


def _resolve_elements(message, current, elements):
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


_TIME_UNITS = {"s": 10**12, "ms": 10**9, "us": 10**6, "ns": 10**3, "ps": 1}


def resolve_selection(message, current, elements, mapping=None, follow=None):
    """Resolve a pinned message. The five-argument form accepts an approved ID map.

    The three-argument form is the low-level element lookup used by existing callers.
    """
    if mapping is None:
        return _resolve_elements(message, current, elements)
    manifest = elements
    result = dict(status="unknown", autoReveal=False, candidates=[], emitted=False)
    def stop(status):
        return dict(result, status=status)
    if message.get("type") == "SelectionMessage":
        contract = negotiate_selection(elements, message, current)
        if contract["status"] != "resolved":
            return stop(contract["status"])
    if not current.get("toolOnline", True):
        return stop("offline")
    if current.get("injectedFailure") in ("failed", "interrupted", "unsupported"):
        return stop(current["injectedFailure"])
    kind = message.get("selectionKind")
    if check_capability(manifest, kind) != "resolved":
        return stop("unsupported")
    ref = message.get("artifactRef") or {}
    if (message.get("snapshotId") != current.get("snapshotId") or
            message.get("profileId") != current.get("profileId") or
            ref.get("profileId") != current.get("profileId") or
            ref.get("revisionDigest") != current.get("artifactDigest")):
        return stop("stale")
    if manifest.get("toolId") and ref.get("toolId") != manifest["toolId"]:
        return stop("stale")
    if (current.get("requestEpoch") is not None and
            current.get("requestEpoch") != current.get("selectionEpoch")):
        return stop("stale")
    payload = message.get("selectionPayload") or {}
    if kind == "time_range":
        if message.get("type") == "SelectionMessage":
            signal = resolve_ids(ref, current.get("snapshotId"), current.get("profileId"),
                                 current.get("artifactDigest"), mapping, payload.get("elementId"))
            if signal["state"] != "resolved":
                return dict(result, status=signal["state"], candidates=signal["candidates"])
            result["signalTarget"] = signal["candidates"][0]
        if "coordinate" in payload:
            coordinate = payload["coordinate"]
            if coordinate["kind"] == "localEdge":
                if coordinate["domainRef"] != current.get("activeDomain"):
                    return stop("unsupported")
                if coordinate["startEdge"] > coordinate["endEdge"]:
                    return stop("unsupported")
                target = dict(coordinate)
            else:
                src, dst = _TIME_UNITS.get(coordinate["unit"]), _TIME_UNITS.get(current.get("timeUnit"))
                if not src or not dst or coordinate["start"] > coordinate["end"]:
                    return stop("unsupported")
                start, sr = divmod(coordinate["start"] * src, dst)
                end, er = divmod(coordinate["end"] * src, dst)
                if sr or er:
                    return stop("missing")
                target = dict(kind="absolute", unit=current["timeUnit"], start=start, end=end)
        elif "localEdge" in payload:
            if not payload.get("domainRef") or payload["domainRef"] != current.get("activeDomain"):
                return stop("unsupported")
            if type(payload["localEdge"]) is not int:
                return stop("unsupported")
            target = dict(domainRef=payload["domainRef"], localEdge=payload["localEdge"])
        elif "tick" in payload:
            src, dst = _TIME_UNITS.get(payload.get("unit")), _TIME_UNITS.get(current.get("timeUnit"))
            if not src or not dst or type(payload["tick"]) is not int:
                return stop("unsupported")
            tick, remainder = divmod(payload["tick"] * src, dst)
            if remainder or ("expectedTick" in current and tick != current["expectedTick"]):
                return stop("missing")
            target = dict(tick=tick, unit=current["timeUnit"])
        else:
            return stop("unsupported")
        candidates = [target]
    elif kind == "signal_slice" and message.get("type") == "SelectionMessage":
        resolved = _slice_targets(message, mapping)
        if resolved["state"] != "resolved":
            return dict(result, status=resolved["state"], candidates=resolved["candidates"])
        candidates = resolved["candidates"]
    else:
        path = payload.get("path", payload.get("pathSegments"))
        key = "/".join(path) if isinstance(path, list) and all(isinstance(p, str) for p in path) else path
        if message.get("type") == "SelectionMessage" and kind in ("port", "net", "signal_slice"):
            key = "/".join([key, payload["elementId"]]) if key else payload["elementId"]
        key = key or payload.get("elementId")
        value = mapping.get(key)
        candidates = list(value) if isinstance(value, (list, tuple)) else [value] if value else []
    if not candidates:
        return stop("missing")
    if len(candidates) != 1:
        return dict(result, status="ambiguous", candidates=candidates)
    echo = (message.get("cause") == "programmatic" or
            message.get("correlationToken") in current.get("seenTokens", []))
    approved = current.get("mappingApproved") is True
    if message.get("type") == "SelectionMessage":
        try:
            approved = approved and current.get("mappingApproval") == mapping_approval(
                current.get("snapshotId"), current.get("profileId"), ref, mapping, manifest)
        except ValueError:
            approved = False
    reveal = bool(follow is True and approved and not echo)
    if message.get("type") == "SelectionMessage":
        result["selectionPayload"] = payload
    return dict(result, status="resolved", candidates=candidates, autoReveal=reveal, emitted=reveal)


def diagram_digest(diagram):
    return digest({k: v for k, v in diagram.items() if k != "overlay"})


def apply_overlay(diagram, resolved):
    """Return a separate highlight layer, preserving all original layout and wiring."""
    import copy
    out = copy.deepcopy(diagram)
    ids = {item.get("id") for group in ("instances", "ports", "nets", "wires", "modules", "elements")
           for item in diagram.get(group, []) if isinstance(item, dict)}
    candidates = resolved.get("candidates", []) if resolved.get("status") == "resolved" else []
    out["overlay"] = {"highlights": [x for x in candidates if isinstance(x, str) and x in ids],
                      "unsupported": [x for x in candidates if isinstance(x, str) and x not in ids],
                      "baseDigest": diagram_digest(diagram)}
    return out


def open_viewer(project_root, tool_online=True):
    """Local viewing remains available when the optional external tool is offline."""
    from pathlib import Path
    path = Path(project_root) / "diagram.json"
    diagram = {"instances": [], "wires": []}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                diagram = loaded
        except (OSError, ValueError):
            pass
    return dict(browsable=True, toolStatus="online" if tool_online else "offline", diagram=diagram)


def record_acceptance(case_id, executed, passed):
    return dict(caseId=case_id, executed=bool(executed),
                result=("pass" if passed else "fail") if executed else "not_run")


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
    return [t["name"] for t in tools if (t.get("annotations") or {}).get("readOnlyHint") is not True]


def negotiate_selection(manifest, message, current):
    """Validate the typed boundary before resolving any external element."""
    from sael.source.model_loader import check_external_candidate
    for candidate in (manifest, message):
        result = check_external_candidate(candidate)
        if result["status"] != "valid":
            return dict(status="unsupported" if result["status"] == "unsupported" else "unknown",
                        diagnostics=result.get("errors", []))
    if check_manifest(manifest):
        return dict(status="unsupported", diagnostics=check_manifest(manifest))
    kind = message["selectionKind"]
    if kind not in KINDS or kind not in manifest["selectionKinds"]:
        return dict(status="unsupported", diagnostics=["selection kind not declared"])
    ref = message["artifactRef"]
    if ref["toolId"] != manifest["toolId"] or ref["profileId"] != message["profileId"]:
        return dict(status="stale", diagnostics=["artifact identity mismatch"])
    if current.get("contractVersion") and current["contractVersion"] != manifest["contractVersion"]:
        return dict(status="unsupported", diagnostics=["contract version mismatch"])
    if kind == "time_range":
        coordinate = message["selectionPayload"]["coordinate"]
        if coordinate["kind"] not in manifest["coordinateKinds"]:
            return dict(status="unsupported", diagnostics=["coordinate kind not declared"])
    return dict(status="resolved", diagnostics=[])
