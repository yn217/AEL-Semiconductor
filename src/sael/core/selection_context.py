"""GUI-006 selection context, pane sync decisions and session manifest restore.

Pure model (no I/O, no rendering). Nothing here approves a relation; relations
stay candidates until a separate review action.
"""
import json
import hashlib
from collections import Counter
from fractions import Fraction

KINDS = ("Document", "SourceOccurrence", "Requirement", "RTLAnchor", "Signal", "ConditionCell",
         "State", "Event", "Sequence", "Pattern", "Checker", "Run", "Failure", "Finding",
         "ReviewObligation", "Gate", "GraphNode", "DiagramElement")
COMPOSITE_KINDS = ("ConditionSet", "ComparisonSet")
SELECTION_STATES = ("selected", "null", "unresolved", "not-applicable", "stale", "forbidden")
SYNC_MODES = ("S01", "S02", "S03", "S04", "S05")
USER_INTERACTIONS = ("click", "keyboard", "reveal")
RESTORE_ORDER = ("permission", "project-snapshot", "profile", "target", "layout",
                 "filter", "anchor-scroll", "focus", "draft-validation")
SCHEMA_VERSION = 1
SECRET_KEYS = ("credential", "password", "token", "secret", "sourceText", "apiKey")


class SelectionError(ValueError):
    pass


def make_selection(kind, stable_id, scope, revision, state="selected"):
    if kind not in KINDS + COMPOSITE_KINDS:
        raise SelectionError("unknown kind: %r" % (kind,))
    if state not in SELECTION_STATES:
        raise SelectionError("unknown state: %r" % (state,))
    if state == "selected" and (not stable_id or not scope):
        raise SelectionError("selected target needs stableId and scope")
    if kind in COMPOSITE_KINDS and state == "selected":
        normalized = composite_scope(kind, scope)
        if stable_id != composite_id(kind, normalized, revision):
            raise SelectionError("composite identity mismatch")
        scope = normalized
    return dict(kind=kind, stableId=stable_id, scope=dict(scope or {}), revision=revision, state=state)


def composite_scope(kind, scope):
    if not isinstance(scope, dict):
        raise SelectionError("composite scope required")
    def identifier(value):
        return isinstance(value, str) and bool(value.strip()) and len(value) <= 256
    keys = ("projectId", "snapshotId", "profileId")
    if any(not identifier(scope.get(k)) for k in keys):
        raise SelectionError("complete composite scope required")
    result = {k: scope[k] for k in keys}
    if kind == "ConditionSet":
        values = scope.get("assignments")
        if not isinstance(values, list) or not 1 <= len(values) <= 256:
            raise SelectionError("condition assignments required")
        seen, normalized = set(), []
        for item in values:
            if (not isinstance(item, dict) or not identifier(item.get("signalId"))
                    or type(item.get("value")) not in (str, int, bool)
                    or isinstance(item["value"], str) and len(item["value"]) > 256):
                raise SelectionError("invalid condition assignment")
            if item["signalId"] in seen:
                raise SelectionError("duplicate condition signal")
            seen.add(item["signalId"])
            normalized.append(dict(signalId=item["signalId"], value=item["value"]))
        result["assignments"] = sorted(normalized, key=lambda x: x["signalId"])
    elif kind == "ComparisonSet":
        endpoints = scope.get("endpoints")
        fields = ("snapshotId", "profileId", "instanceId", "domain", "stableId")
        if not isinstance(endpoints, list) or not 2 <= len(endpoints) <= 32:
            raise SelectionError("comparison endpoints required")
        if any(not isinstance(e, dict) or any(not identifier(e.get(k)) for k in fields) for e in endpoints):
            raise SelectionError("complete comparison endpoint required")
        result["endpoints"] = [{k: e[k] for k in fields} for e in endpoints]
        if len({json.dumps(e, sort_keys=True) for e in result["endpoints"]}) != len(endpoints):
            raise SelectionError("duplicate comparison endpoint")
    else:
        raise SelectionError("unknown composite kind")
    return result


def composite_id(kind, scope, revision):
    if not isinstance(revision, (str, int)) or isinstance(revision, bool) or revision == "":
        raise SelectionError("composite revision required")
    raw = json.dumps([kind, scope, revision], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make_composite_selection(kind, scope, revision):
    normalized = composite_scope(kind, scope)
    return make_selection(kind, composite_id(kind, normalized, revision), normalized, revision)


def same_target(a, b):
    """Module vs instance, REQ vs ACCEPT etc. never compare equal: scope is part of identity."""
    return all(a[k] == b[k] for k in ("kind", "stableId", "scope"))


class SelectionStore:
    def __init__(self, project_id, snapshot_id, profile_id, workflow_id=None):
        self.ctx = dict(projectId=project_id, snapshotId=snapshot_id, profileId=profile_id,
                        workflowId=workflow_id, primarySelection=None, relatedSelections=[],
                        originPaneId=None, selectionRevision=0, conditionAssignment=None,
                        timebase=None)
        self.hover = None
        self.pins = {}
        self.panes = {}
        self.drafts = {}
        self.draft_refs = set()
        self.modes = {"S01"}
        self.seen_events = set()
        self.pending = {}
        self.log = []

    def set_modes(self, modes):
        modes = set(modes)
        if not modes <= set(SYNC_MODES):
            raise SelectionError("unknown sync mode")
        if "S05" in modes and len(modes) > 1:
            raise SelectionError("S05 (independent) excludes other modes")
        self.modes = modes

    def hover_target(self, target):
        """Hover is transient and never changes the persistent context."""
        self.hover = target
        return self.ctx["selectionRevision"]

    def select(self, event_id, origin_pane, target, interaction, related=(), multi=False):
        """Returns the SelectionChanged event, or None if eventId was already applied."""
        if event_id in self.seen_events:
            return None
        if interaction not in USER_INTERACTIONS:
            raise SelectionError("selection must come from a user interaction")
        if target["state"] == "selected" and target["kind"] not in KINDS + COMPOSITE_KINDS:
            raise SelectionError("unknown kind")
        if target["kind"] in COMPOSITE_KINDS:
            target = make_selection(target["kind"], target["stableId"], target["scope"],
                                    target["revision"], target["state"])
        self.seen_events.add(event_id)
        c = self.ctx
        if multi and c["primarySelection"] is not None:
            if not any(same_target(r, target) for r in c["relatedSelections"]):
                c["relatedSelections"].append(target)
        else:
            c["primarySelection"] = target
            c["relatedSelections"] = [r for r in related]
        c["originPaneId"] = origin_pane
        c["selectionRevision"] += 1
        # In-flight relation requests belong to the previous selection.
        self.pending.clear()
        self.hover = None
        return dict(type="SelectionChanged", eventId=event_id, originPaneId=origin_pane,
                    contextRevision=c["selectionRevision"], target=target, interactionKind=interaction)

    def request_relations(self, request_id):
        rev = self.ctx["selectionRevision"]
        if request_id in self.pending:
            raise SelectionError("duplicate pending request")
        self.pending[request_id] = rev
        return dict(requestId=request_id, contextRevision=rev)

    def accept_relations(self, request_id, context_revision, relations, completeness):
        """A->B->A: a reply for an older revision or unknown request is discarded."""
        if self.pending.get(request_id) != context_revision or context_revision != self.ctx["selectionRevision"]:
            return None
        self.pending.pop(request_id)
        if completeness not in ("complete", "partial"):
            raise SelectionError("completeness must be complete or partial")
        marked = [dict(r, status="candidate") if r.get("status") not in ("approved", "stale", "unresolved")
                  else dict(r) for r in relations]
        return dict(type="RelationResolved", requestId=request_id, contextRevision=context_revision,
                    relations=marked, completeness=completeness,
                    unexplored=completeness == "partial")

    def pin(self, pane_id, anchor):
        self.pins[pane_id] = anchor

    def unpin(self, pane_id):
        self.pins.pop(pane_id, None)

    def pane_action(self, pane_id, relation_anchor, interaction="derived", explicit_reveal=False,
                    same_timebase=True):
        """Decide what a pane does for the current selection: highlight/badge/scroll/none."""
        if interaction == "ai-complete":
            return dict(action="none", reason="no-focus-steal")
        if "S05" in self.modes:
            return dict(action="none", reason="independent")
        highlight = "S01" in self.modes or "S02" in self.modes
        if pane_id in self.pins:
            return dict(action="badge", anchor=self.pins[pane_id], candidate=relation_anchor,
                        reason="pinned")
        if "S03" in self.modes and not same_timebase and "S02" not in self.modes and not highlight:
            return dict(action="none", reason="timebase-mismatch")
        if explicit_reveal or ("S02" in self.modes and interaction in USER_INTERACTIONS):
            if relation_anchor is None:
                return dict(action="none", reason="no-relation")
            return dict(action="scroll", anchor=relation_anchor)
        if highlight and relation_anchor is not None:
            return dict(action="highlight", anchor=relation_anchor)
        return dict(action="none", reason="no-relation" if relation_anchor is None else "mode")

    def sync_time(self, source, target, conversion=None):
        """source/target={runId, domain, timebase, cycle}. cycles of other clocks are not equal."""
        if "S03" not in self.modes:
            return dict(status="off")
        if (not isinstance(source, dict) or not isinstance(target, dict)
                or any(not isinstance(endpoint.get(key), str) or not endpoint[key].strip()
                       for endpoint in (source, target) for key in ("runId", "domain", "timebase", "phase"))
                or type(source.get("cycle")) is not int or source["cycle"] < 0):
            return dict(status="unsupported", reason="invalid-time-endpoint")
        if source["runId"] != target["runId"]:
            return dict(status="unsupported", reason="different-run")
        if (source["domain"] != target["domain"] or source["timebase"] != target["timebase"]
                or source.get("phase") != target.get("phase")):
            if not conversion:
                return dict(status="unsupported", reason="clock-or-timebase-mismatch")
            # A conversion is an explicit reviewed mapping between these exact endpoints.
            keys = ("domain", "timebase", "phase")
            if (not isinstance(conversion, dict) or conversion.get("reviewed") is not True
                    or not conversion.get("evidenceRef")
                    or any(not source.get(k) or not target.get(k) for k in keys)
                    or conversion.get("source") != {k: source[k] for k in keys}
                    or conversion.get("target") != {k: target[k] for k in keys}):
                return dict(status="unsupported", reason="conversion-basis-mismatch")
            try:
                scale, offset = Fraction(conversion["scale"]), Fraction(conversion["offset"])
                error, tolerance = Fraction(conversion["maxError"]), Fraction(conversion["tolerance"])
                if (scale <= 0 or error < 0 or tolerance < error or type(source.get("cycle")) is not int
                        or source["cycle"] < 0):
                    raise ValueError
                cycle = source["cycle"] * scale + offset
                if cycle.denominator != 1 or cycle < 0:
                    raise ValueError
            except (KeyError, ValueError, TypeError, ZeroDivisionError):
                return dict(status="unsupported", reason="conversion-range-or-precision")
            return dict(status="synced", cycle=int(cycle), phase=target["phase"],
                        evidenceRef=conversion["evidenceRef"], maxError=str(error))
        return dict(status="synced", cycle=source["cycle"])

    def sync_condition(self, assignment, profile_id):
        if "S04" not in self.modes:
            return dict(status="off")
        if profile_id != self.ctx["profileId"]:
            return dict(status="unsupported", reason="profile-mismatch")
        self.ctx["conditionAssignment"] = dict(assignment)
        return dict(status="synced", assignment=dict(assignment))

    def save_draft(self, draft_id, draft, *, reference=False):
        if reference:
            if not isinstance(draft_id, str) or not draft_id or len(draft_id) > 256 or (
                    draft_id not in self.draft_refs and len(self.draft_refs) >= 100):
                raise SelectionError("invalid draft reference")
            self.draft_refs.add(draft_id)
        self.drafts[draft_id] = draft

    def has_unsaved_draft(self, draft_id):
        return draft_id in self.drafts

    def discard_draft(self, draft_id):
        self.draft_refs.discard(draft_id)
        return self.drafts.pop(draft_id, None)

    def set_pane_state(self, pane_id, **state):
        self.panes.setdefault(pane_id, {}).update(state)


def edge_summary(endpoints, visible, limit=20):
    """Off-screen link ends: direction + count; many-to-many keeps the selection centre."""
    if type(limit) is not int or limit < 0:
        raise SelectionError("nonnegative edge limit required")
    hidden = [e for e in endpoints if e["id"] not in visible]
    visible_ends = [e for e in endpoints if e["id"] in visible]
    out = dict(above=sum(1 for e in hidden if e["direction"] == "above"),
               below=sum(1 for e in hidden if e["direction"] == "below"),
               shown=visible_ends[:limit], clippedVisibleCount=max(0, len(visible_ends)-limit))
    out["hiddenCount"] = len(endpoints) - len(out["shown"])
    out["hiddenByStatus"] = dict(sorted(Counter(e.get("status", "candidate")
        for e in [*hidden, *visible_ends[limit:]]).items()))
    return out


def build_manifest(store):
    c = store.ctx
    return dict(schemaVersion=SCHEMA_VERSION, projectId=c["projectId"], snapshotId=c["snapshotId"],
                profileId=c["profileId"], workflowId=c["workflowId"],
                primarySelection=c["primarySelection"], relatedSelections=list(c["relatedSelections"]),
                panes={k: dict(v) for k, v in store.panes.items()},
                pins=dict(store.pins), modes=sorted(store.modes), draftRefs=sorted(store.draft_refs))


def _contains_secret(obj):
    if isinstance(obj, dict):
        return any(str(k).lower() in {s.lower() for s in SECRET_KEYS} or _contains_secret(v) for k, v in obj.items())
    if isinstance(obj, list):
        return any(_contains_secret(v) for v in obj)
    return False


def dump_manifest(manifest):
    if _contains_secret(manifest):
        raise SelectionError("manifest must not contain credentials or source text")
    return json.dumps(manifest, sort_keys=True)


def safe_initial(project_id, snapshot_id, profile_id, notice):
    return dict(state="initial", notice=notice, store=SelectionStore(project_id, snapshot_id, profile_id))


def restore(text, env):
    """env={permitted:bool, snapshots:{id:{lineage:{oldTargetId:[newIds]}, targets:set}},
    profiles:set, current:{projectId,snapshotId,profileId}}. Never auto-approves a mapping."""
    cur = env["current"]
    if not env.get("permitted"):
        return dict(state="forbidden", steps=[])
    try:
        m = json.loads(text)
        if not isinstance(m, dict) or m.get("schemaVersion") != SCHEMA_VERSION:
            raise ValueError("schema")
        for k in ("projectId", "snapshotId", "profileId", "panes", "pins"):
            if k not in m:
                raise ValueError(k)
        if (_contains_secret(m) or not isinstance(m["panes"], dict) or
                any(not isinstance(v, dict) for v in m["panes"].values()) or
                not isinstance(m["pins"], dict) or not isinstance(m.get("relatedSelections", []), list) or
                not isinstance(m.get("draftRefs", []), list) or len(m.get("draftRefs", [])) > 100 or
                any(not isinstance(ref, str) or not ref or len(ref) > 256 for ref in m.get("draftRefs", []))):
            raise ValueError("invalid view state")
        modes = set(m.get("modes") or ["S01"])
        if not modes <= set(SYNC_MODES) or "S05" in modes and len(modes) > 1:
            raise ValueError("invalid sync modes")
        for target in [m.get("primarySelection"), *m.get("relatedSelections", [])]:
            if target is not None:
                make_selection(target["kind"], target["stableId"], target["scope"], target["revision"], target["state"])
    except (ValueError, TypeError, KeyError, AttributeError):
        return safe_initial(cur["projectId"], cur["snapshotId"], cur["profileId"],
                            "manifest-corrupt: started from a safe initial state")
    steps = []
    steps.append("permission")
    snap = env["snapshots"].get(m["snapshotId"])
    if m["projectId"] != cur["projectId"] or snap is None:
        return dict(state="unresolved", steps=steps, reason="snapshot-or-project")
    steps.append("project-snapshot")
    if m["profileId"] not in env["profiles"]:
        return dict(state="not-applicable", steps=steps, reason="profile")
    steps.append("profile")
    store = SelectionStore(m["projectId"], m["snapshotId"], m["profileId"], m.get("workflowId"))
    store.set_modes(modes)
    def available(selection):
        scope = selection["scope"]
        if any(k in scope and scope[k] != m[k] for k in ("projectId", "snapshotId", "profileId")):
            return False
        if selection["state"] != "selected" or selection["stableId"] not in snap["targets"]:
            return False
        # When supplied, the snapshot's target revision index is authoritative.
        revisions = snap.get("targetRevisions")
        return revisions is None or revisions.get(selection["stableId"]) == selection["revision"]

    primary = m.get("primarySelection")
    result = dict(state="restored", store=store, steps=steps)
    if primary:
        stable = primary["stableId"]
        if available(primary):
            store.ctx["primarySelection"] = primary
            related = m.get("relatedSelections", [])
            store.ctx["relatedSelections"] = [r for r in related if available(r)]
            if len(store.ctx["relatedSelections"]) != len(related):
                result["state"] = "unresolved"
                result["notice"] = "Some related targets are unavailable"
        else:
            cands = snap.get("lineage", {}).get(stable, [])
            result["state"] = "unresolved"
            result["lineageCandidates"] = list(cands)
            result["choices"] = ["open-old-snapshot", "choose-new-target", "cancel"]
            result["autoApproved"] = False
    steps.append("target")
    if result["state"] == "restored":
        store.panes = {k: dict(v) for k, v in m["panes"].items()}
        store.pins = dict(m["pins"])
    steps.append("layout")
    steps.extend(["filter", "anchor-scroll", "focus"])
    rejected = []
    if result["state"] == "restored":
        selections = [r for r in [primary, *m.get("relatedSelections", [])] if r]
        for ref in m.get("draftRefs", []):
            draft = env.get("draftRegistry", {}).get(ref)
            if (not isinstance(draft, dict) or any(draft.get(k) != m[k] for k in
                    ("projectId", "snapshotId", "profileId")) or not any(
                    s["stableId"] == draft.get("targetId") and s["revision"] == draft.get("revision")
                    for s in selections) or "value" not in draft):
                rejected.append(ref)
            else:
                store.save_draft(ref, draft["value"], reference=True)
    steps.append("draft-validation")
    if rejected:
        result["unresolvedDraftRefs"] = rejected
    return result


def deep_link(ids, env):
    """Deep link carries minimal IDs only; permission is re-checked on open."""
    allowed = {"projectId", "snapshotId", "profileId", "kind", "stableId"}
    if set(ids) - allowed:
        raise SelectionError("deep link may carry only IDs")
    if not env.get("permitted"):
        return dict(state="forbidden")
    return dict(state="open", ids=dict(ids))
