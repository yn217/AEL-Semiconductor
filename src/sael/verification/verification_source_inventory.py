"""Registered verification links and source locations, without semantic verdicts."""

import model_loader
import reviews
from collections import OrderedDict
from threading import Lock
from sael.verification.verification_impl_review import ROLES, ROLE_APPLICABILITY


class InventoryIndex(dict):
    def __init__(self, values):
        super().__init__(values)
        self.summaries = OrderedDict()
        self.role_indexes = OrderedDict()
        self.lock = Lock()

    def lookup(self, model, pattern_id):
        """Snapshot-local reverse links shared by drilldown and approval."""
        with self.lock:
            cached = self.role_indexes.get(pattern_id)
            if cached is not None:
                self.role_indexes.move_to_end(pattern_id)
                return cached
        obligations, roles = {}, {}
        for cp in model.records[pattern_id].get("expected", ()):
            for oid in set(cp.get("obligationRefs", ())):
                obligations.setdefault(oid, []).append(cp["id"])
        for ids in obligations.values():
            ids.sort()
        for tid in self.get(pattern_id, ()):
            trace = model.records[tid]
            key = trace["from"].get("fieldId"), trace.get("role", "").upper()
            roles.setdefault(key, []).append(tid)
        with self.lock:
            self.role_indexes[pattern_id] = obligations, roles
            while len(self.role_indexes) > 16:
                self.role_indexes.popitem(last=False)
        return obligations, roles


def checkpoint_page(model, index, pattern_id, obligation, offset=0):
    pattern = model.records.get(pattern_id, {})
    if (pattern.get("kind") != "VerificationPattern" or model.profile not in model_loader.profiles(pattern)
            or type(offset) is not int or not 0 <= offset <= 10**9):
        raise ValueError("Invalid checkpoint scope")
    ids = index.lookup(model, pattern_id)[0].get(obligation)
    if not ids:
        raise ValueError("Unknown pattern obligation")
    return dict(patternId=pattern_id, obligationId=obligation, start=offset, total=len(ids),
                items=ids[offset:offset+10], next=offset+10 if offset+10 < len(ids) else None)


def build_index(model):
    index = {}
    for trace in model.by_kind.get("Trace", ()):
        if trace.get("relation") not in {"observed_by", "verified_by", "realized_by"}:
            continue
        if model.profile not in trace.get("scope", ()):
            continue
        source = trace.get("from", {})
        pattern = model.records.get(source.get("id"), {})
        if pattern.get("kind") == "VerificationPattern":
            index.setdefault(pattern["id"], []).append(trace["id"])
    return InventoryIndex({k: sorted(v) for k, v in index.items()})


def role_summary(model, index, pattern_id):
    """Count explicit role links only. A link is not a semantic or execution verdict."""
    with index.lock:
        if pattern_id in index.summaries:
            index.summaries.move_to_end(pattern_id)
            return index.summaries[pattern_id]
    counts = {}
    for tid in index.get(pattern_id, ()):
        trace = model.records[tid]
        role = trace.get("role", "").upper()
        checkpoint = trace["from"].get("fieldId")
        if role not in ROLES or not checkpoint:
            continue
        state = reviews.describe(model, trace, include_digest=False)["reviewState"]
        bucket = ("approved" if state == "approved" else "stale" if state == "stale" else
                  "candidate" if state in ("proposed", "reproposed") else "unresolved")
        row = counts.setdefault(checkpoint, {}).setdefault(role, {})
        row[bucket] = row.get(bucket, 0) + 1
    with index.lock:
        index.summaries[pattern_id] = counts
        index.summaries.move_to_end(pattern_id)
        while len(index.summaries) > 16:
            index.summaries.popitem(last=False)
    return counts


def page(model, index, pattern_id, offset=0, checkpoint=None, role=None):
    pattern = model.records.get(pattern_id, {})
    if pattern.get("kind") != "VerificationPattern" or model.profile not in model_loader.profiles(pattern):
        raise ValueError("Active verification pattern required")
    if type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError("Invalid offset")
    ids = index.get(pattern_id, ())
    if checkpoint is not None or role is not None:
        if (role not in ROLES or not isinstance(checkpoint, str)
                or checkpoint not in {c["id"] for c in pattern.get("expected", ())}):
            raise ValueError("Invalid checkpoint role filter")
        _, role_index = index.lookup(model, pattern_id)
        ids = role_index.get((checkpoint, role), ())
    items = []
    for tid in ids[offset:offset+50]:
        trace = model.records[tid]
        artifact = model.records.get(trace.get("to", {}).get("id"), {})
        anchors = []
        for ref in trace.get("anchors", ()):
            aid = ref["anchorId"]
            anchor = model.records.get(aid, {})
            if aid in model.resolved and anchor.get("artifact") == artifact.get("id"):
                anchors.append(dict(id=aid, span=model.anchor_spans[aid]))
        eligible = bool(anchors) and reviews._eligible(model, trace)
        items.append(dict(traceId=tid, checkpointId=trace["from"].get("fieldId"),
                          relation=trace["relation"], artifactId=artifact.get("id"),
                          path=artifact.get("path"), artifactKind=artifact.get("artifactKind"),
                          anchors=anchors, resolved=bool(eligible),
                          reviewState=reviews.describe(model, trace, include_digest=False)["reviewState"] if eligible else "unresolved"))
    summary = role_summary(model, index, pattern_id)
    checkpoints = pattern.get("expected", ())
    checkpoint_ids = {c["id"] for c in checkpoints[offset:offset+50]}
    if checkpoint:
        checkpoint_ids = {checkpoint}
    checkpoint_ids.update(item["checkpointId"] for item in items if item["checkpointId"])
    return dict(patternId=pattern_id, profileId=model.profile, total=len(ids), start=offset,
                roleSummary={cid: summary.get(cid, {}) for cid in sorted(checkpoint_ids)},
                roleApplicability=ROLE_APPLICABILITY,
                next=offset+50 if offset+50 < (len(ids) if role else max(len(ids), len(checkpoints))) else None,
                items=items)
