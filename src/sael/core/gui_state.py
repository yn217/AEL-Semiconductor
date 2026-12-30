"""GUI-025 shared state core: async query ordering, drafts (CAS), session manifest.

Pure, no I/O. Event names, limits and store layout are design candidates (issue #667),
not a fixed contract. Backend remains the source of truth for jobs and decisions.
"""
import copy
import re

QUERY_STATUSES = ("ok", "partial", "empty", "unanalyzed", "failed", "cancelled", "expired")
MANIFEST_VERSION = 1
FORBIDDEN_KEYS = frozenset(k.lower() for k in (
    "apiKey", "token", "password", "secret", "text", "body", "source", "content", "rtlText", "specText", "answer"))
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,128}$")


def query_key(project, snapshot, profile, instance, target, rng, analysis, scope):
    return (project, snapshot, profile, instance, target, tuple(rng) if rng is not None else None, analysis, scope)


class QueryStore:
    """Per-pane results. A response is applied only if it is the newest request for its
    key AND the pane still shows that key AND context/selection revisions match."""

    def __init__(self, max_cache=32):
        if type(max_cache) is not int or max_cache < 1:
            raise ValueError("positive cache bound required")
        self.max_cache = max_cache
        self._seq = 0
        self.panes = {}

    def _pane(self, pane):
        return self.panes.setdefault(pane, {"active": None, "latest": {}, "requests": {}, "cache": {},
                                            "quarantine": [], "view": None})

    def begin(self, pane, key, context_rev, selection_rev):
        p = self._pane(pane)
        previous = p["latest"].pop(key, None)
        if previous is not None:
            p["requests"].pop(previous, None)
        # Bound bookkeeping even when a transport never resolves or cancels.
        # Evicted responses are rejected by resolve().
        while len(p["requests"]) >= self.max_cache:
            old = next(iter(p["requests"]))
            old_key, _, _ = p["requests"].pop(old)
            if p["latest"].get(old_key) == old:
                del p["latest"][old_key]
        self._seq += 1
        rid = f"r{self._seq}"
        p["active"] = key
        p["latest"][key] = rid
        p["requests"][rid] = (key, context_rev, selection_rev)
        if key in p["cache"]:
            p["cache"][key] = p["cache"].pop(key)
        cached = p["cache"].get(key)
        p["view"] = {"key": key, "status": "loading", "data": cached}
        return rid

    def cancel(self, pane, rid):
        p = self._pane(pane)
        req = p["requests"].pop(rid, None)
        if req and p["latest"].get(req[0]) == rid and p["active"] == req[0]:
            p["view"] = {"key": req[0], "status": "cancelled", "data": p["cache"].get(req[0])}
        if req and p["latest"].get(req[0]) == rid:
            del p["latest"][req[0]]

    def resolve(self, pane, rid, status, data, context_rev, selection_rev):
        """Return 'applied' or 'stale' (stale results go to quarantine, never to the view)."""
        if status not in QUERY_STATUSES:
            raise ValueError(f"unknown status {status!r}")
        p = self._pane(pane)
        req = p["requests"].pop(rid, None)
        if req is None:
            return "stale"
        key, c_rev, s_rev = req
        if (p["latest"].get(key) != rid or p["active"] != key
                or c_rev != context_rev or s_rev != selection_rev):
            if p["latest"].get(key) == rid:
                del p["latest"][key]
            p["quarantine"].append({"requestId": rid, "key": key, "status": status})
            del p["quarantine"][:-self.max_cache]
            return "stale"
        del p["latest"][key]
        if status in ("ok", "partial"):
            p["cache"].pop(key, None)
            p["cache"][key] = data
            while len(p["cache"]) > self.max_cache:
                p["cache"].pop(next(iter(p["cache"])))
        p["view"] = {"key": key, "status": status, "data": data if status in ("ok", "partial") else None}
        return "applied"

    def view(self, pane):
        return self._pane(pane)["view"]

    def revoke(self, scope=None):
        """Permission/snapshot change: drop cached and quarantined data (all panes or matching scope)."""
        for p in self.panes.values():
            for rid, (key, _, _) in list(p["requests"].items()):
                if scope is None or key[-1] == scope:
                    del p["requests"][rid]
            for key in list(p["latest"]):
                if scope is None or key[-1] == scope:
                    del p["latest"][key]
            for key in [k for k in p["cache"] if scope is None or k[-1] == scope]:
                del p["cache"][key]
            p["quarantine"] = [q for q in p["quarantine"] if scope is not None and q["key"][-1] != scope]
            if p["view"] and (scope is None or p["view"]["key"][-1] == scope):
                p["view"] = {"key": p["view"]["key"], "status": "expired", "data": None}


class SelectionStore:
    """Related-selection reflection never creates a new primary selection (no cycles)."""

    def __init__(self):
        self.primary = None
        self.related = ()
        self.revision = 0

    def select(self, target_id, related=()):
        self.primary, self.related = target_id, tuple(related)
        self.revision += 1
        return self.revision

    def reflect(self, related):
        self.related = tuple(related)
        return self.revision


class DraftStore:
    """Drafts are edited locally; commit is CAS on baseDigest with an idempotency key."""

    def __init__(self):
        self.drafts = {}
        self.receipts = {}
        self.receipt_requests = {}
        self.uncertain = {}

    def create(self, draft_id, target_id, base_digest, fields):
        self.drafts[draft_id] = {"draftId": draft_id, "targetId": target_id, "baseDigest": base_digest,
                                 "base": copy.deepcopy(fields), "fields": copy.deepcopy(fields),
                                 "dirty": False, "undo": [], "redo": [], "state": "EDITING"}

    def edit(self, draft_id, field, value, composing=False):
        d = self.drafts[draft_id]
        if composing:
            d.setdefault("pending", {})[field] = value
            return False
        d.get("pending", {}).pop(field, None)
        d["undo"].append(copy.deepcopy(d["fields"]))
        d["redo"].clear()
        d["fields"][field] = value
        d["dirty"] = d["fields"] != d["base"]
        return True

    def autosave_payload(self, draft_id):
        """Confirmed content only (IME composition excluded); never touches decisions."""
        d = self.drafts[draft_id]
        return {"draftId": draft_id, "baseDigest": d["baseDigest"], "fields": copy.deepcopy(d["fields"])}

    def undo(self, draft_id):
        d = self.drafts[draft_id]
        if d["undo"]:
            d["redo"].append(copy.deepcopy(d["fields"]))
            d["fields"] = d["undo"].pop()
            d["dirty"] = d["fields"] != d["base"]

    def redo(self, draft_id):
        d = self.drafts[draft_id]
        if d["redo"]:
            d["undo"].append(copy.deepcopy(d["fields"]))
            d["fields"] = d["redo"].pop()
            d["dirty"] = d["fields"] != d["base"]

    def commit(self, draft_id, idem_key, backend):
        """backend.current(target) -> {'digest','fields'}; backend.write(target, fields, base) -> new digest.
        Returns state COMMITTED/CONFLICT/ERROR; a replayed key never writes twice."""
        d = self.drafts[draft_id]
        if not isinstance(idem_key, str) or not idem_key:
            raise ValueError("idempotency key required")
        if idem_key in self.receipts:
            prior_id, prior_fields = self.receipt_requests[idem_key]
            if prior_id != draft_id or prior_fields != d["fields"]:
                raise ValueError("idempotency key reused for a different request")
            return copy.deepcopy(self.receipts[idem_key])
        # A lost response may have followed a successful write. Never issue
        # another write for this target until the backend has resolved it.
        for pending_key, pending in self.uncertain.items():
            if pending_key == idem_key or pending["targetId"] == d["targetId"]:
                if pending_key == idem_key and (pending["draftId"] != draft_id or pending["fields"] != d["fields"]):
                    raise ValueError("idempotency key reused for a different request")
                d["state"] = "ERROR"
                return {"state": "ERROR", "retry": "query-commit-state-first", "commitKey": pending_key}
        try:
            cur = backend.current(d["targetId"])
        except Exception:
            d["state"] = "ERROR"
            return {"state": "ERROR", "retry": "reconnect-before-save"}
        if cur["digest"] != d["baseDigest"]:
            d["state"] = "CONFLICT"
            return {"state": "CONFLICT", "threeWay": {"base": copy.deepcopy(d["base"]),
                                                       "local": copy.deepcopy(d["fields"]),
                                                       "current": copy.deepcopy(cur["fields"])}}
        request = {"draftId": draft_id, "targetId": d["targetId"], "baseDigest": d["baseDigest"],
                   "fields": copy.deepcopy(d["fields"])}
        try:
            if hasattr(backend, "write_idempotent"):
                new_digest = backend.write_idempotent(d["targetId"], copy.deepcopy(request["fields"]),
                                                      d["baseDigest"], idem_key)
            else:
                new_digest = backend.write(d["targetId"], copy.deepcopy(request["fields"]), d["baseDigest"])
        except Exception as exc:  # response lost / failure: caller must query before resending
            self.uncertain[idem_key] = request
            d["state"] = "ERROR"
            return {"state": "ERROR", "error": str(exc), "retry": "query-commit-state-first"}
        return self._record_commit(idem_key, request, new_digest)

    def _record_commit(self, idem_key, request, digest):
        d = self.drafts.get(request["draftId"])
        if d and d["targetId"] == request["targetId"] and d["baseDigest"] == request["baseDigest"]:
            d.update(baseDigest=digest, base=copy.deepcopy(request["fields"]), state="COMMITTED")
            d["dirty"] = d["fields"] != d["base"]
        self.receipts[idem_key] = {"state": "COMMITTED", "digest": digest}
        self.receipt_requests[idem_key] = (request["draftId"], copy.deepcopy(request["fields"]))
        return copy.deepcopy(self.receipts[idem_key])

    def recover_commit(self, idem_key, backend):
        """Resolve an uncertain write using an authoritative backend receipt.

        backend.commit_status(key) returns {'state': 'COMMITTED', 'digest': ...},
        {'state': 'NOT_COMMITTED'} only when the write cannot still commit, or
        an unknown state. An absent status API never authorizes a resend.
        """
        if idem_key in self.receipts:
            return copy.deepcopy(self.receipts[idem_key])
        request = self.uncertain.get(idem_key)
        if request is None:
            return {"state": "UNKNOWN"}
        try:
            status = backend.commit_status(idem_key)
        except Exception:
            return {"state": "UNKNOWN"}
        if isinstance(status, dict) and status.get("state") == "COMMITTED" and status.get("digest"):
            result = self._record_commit(idem_key, request, status["digest"])
            del self.uncertain[idem_key]
            return result
        if isinstance(status, dict) and status.get("state") == "NOT_COMMITTED":
            del self.uncertain[idem_key]
            d = self.drafts.get(request["draftId"])
            if d and d["state"] == "ERROR":
                d["state"] = "EDITING"
            return {"state": "NOT_COMMITTED"}
        return {"state": "UNKNOWN"}

    def reapply(self, draft_id, current):
        """Explicit user action after conflict: keep local fields, rebase onto the current version."""
        d = self.drafts[draft_id]
        d.update(baseDigest=current["digest"], base=copy.deepcopy(current["fields"]), state="EDITING")
        d["dirty"] = d["fields"] != d["base"]


def _forbidden(value, path=""):
    if isinstance(value, dict):
        for k, v in value.items():
            here = f"{path}.{k}" if path else str(k)
            if str(k).lower() in FORBIDDEN_KEYS:
                yield here
            else:
                yield from _forbidden(v, here)
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            yield from _forbidden(v, f"{path}[{i}]")


def build_manifest(project, snapshot, profile, instance, **view):
    m = {"schemaVersion": MANIFEST_VERSION, "project": project, "snapshot": snapshot,
         "profile": profile, "instance": instance}
    m.update(view)
    bad = list(_forbidden(m))
    if bad:
        raise ValueError("forbidden content in manifest: " + ",".join(bad))
    return m


def restore_manifest(raw, auth, current):
    """auth={'authenticated','allowed_projects'}; current={'snapshots','targets','lineage':{old:[new..]}}.
    Order: auth -> project -> snapshot -> target. Never picks a replacement target silently."""
    safe = {"restored": False, "manifest": None}
    if not auth.get("authenticated"):
        return dict(safe, reason="unauthenticated")
    if not isinstance(raw, dict):
        return dict(safe, reason="corrupt")
    if type(raw.get("schemaVersion")) is not int or raw["schemaVersion"] != MANIFEST_VERSION:
        return dict(safe, reason="unknown-schema-version")
    identities = ("project", "snapshot", "profile", "instance")
    if (any(not isinstance(raw.get(k), str) or not _ID.fullmatch(raw[k]) for k in identities)
            or raw.get("primarySelection") is not None and (
                not isinstance(raw["primarySelection"], str) or not _ID.fullmatch(raw["primarySelection"]))
            or list(_forbidden(raw))):
        return dict(safe, reason="corrupt")
    if raw["project"] not in auth.get("allowed_projects", ()):
        return dict(safe, reason="permission")
    if raw["snapshot"] not in current["snapshots"]:
        return dict(safe, reason="snapshot-gone")
    out = {"restored": True, "manifest": copy.deepcopy(raw), "reason": None, "candidates": []}
    target = raw.get("primarySelection")
    if target is not None and target not in current["targets"]:
        out["manifest"]["primarySelection"] = None
        out["reason"] = "target-missing"
        out["candidates"] = list(current.get("lineage", {}).get(target, []))
    return out


def safe_url_params(params):
    """Only opaque identifiers may appear in URLs."""
    bad = [str(k) for k, v in params.items()
           if not isinstance(k, str) or not _ID.fullmatch(k) or k.lower() in FORBIDDEN_KEYS
           or not isinstance(v, str) or not _ID.fullmatch(v)]
    if bad:
        raise ValueError("unsafe URL parameters: " + ",".join(sorted(bad)))
    return "&".join(f"{k}={v}" for k, v in sorted(params.items()))
