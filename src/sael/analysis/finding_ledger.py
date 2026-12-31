"""SEC-024 candidate finding ledger: cause taxonomy, merge/split, state, closure.

Pure in-memory reducer. AI actors may only submit candidates and reviews; they
never confirm, close or change specifications. Persistence stays with the caller.
"""
import json
from collections import Counter

CAUSES = {
    "GAP-001": ("extraction_missed", "extraction"), "GAP-002": ("partial_extraction", "extraction"),
    "GAP-003": ("spec_omission", "spec_change"), "GAP-004": ("condition_undefined", "spec_change"),
    "GAP-005": ("timing_undefined", "spec_change"), "GAP-006": ("state_undefined", "spec_change"),
    "GAP-007": ("priority_undefined", "spec_change"), "GAP-008": ("boundary_undefined", "spec_change"),
    "GAP-009": ("spec_contradiction", "spec_change"), "GAP-010": ("cross_chapter_mismatch", "spec_change"),
    "GAP-011": ("hierarchy_mismatch", "spec_change"), "GAP-012": ("ambiguous", "spec_change"),
    "GAP-013": ("term_mismatch", "spec_change"), "GAP-014": ("reference_defect", "reference"),
    "GAP-015": ("formalization_error", "ir_fix"), "GAP-016": ("assumption_defect", "assumption"),
    "GAP-017": ("rtl_mismatch", "rtl_or_spec"), "GAP-018": ("verification_item_missing", "verification_plan"),
    "GAP-019": ("checker_missing", "checker"), "GAP-020": ("evidence_missing", "evidence"),
}
STATES = ("CANDIDATE", "TRIAGED", "INVESTIGATING", "REVIEW_PENDING", "CONFIRMED", "REFUTED",
          "UNRESOLVED", "FIX_PLANNED", "FIX_IN_PROGRESS", "FIX_VERIFIED", "CLOSED",
          "DEFERRED", "STALE", "REOPENED")
NEXT = {
    "CANDIDATE": {"TRIAGED", "DEFERRED"}, "TRIAGED": {"INVESTIGATING", "DEFERRED"},
    "INVESTIGATING": {"REVIEW_PENDING", "UNRESOLVED", "DEFERRED"},
    "REVIEW_PENDING": {"CONFIRMED", "REFUTED", "UNRESOLVED", "INVESTIGATING"},
    "CONFIRMED": {"FIX_PLANNED", "DEFERRED"}, "REFUTED": {"REOPENED"},
    "UNRESOLVED": {"INVESTIGATING", "DEFERRED"}, "FIX_PLANNED": {"FIX_IN_PROGRESS"},
    "FIX_IN_PROGRESS": {"FIX_VERIFIED", "FIX_PLANNED"}, "FIX_VERIFIED": {"CLOSED", "REOPENED"},
    "CLOSED": {"REOPENED"}, "DEFERRED": {"TRIAGED", "REOPENED"}, "STALE": {"REOPENED", "INVESTIGATING"},
    "REOPENED": {"TRIAGED", "INVESTIGATING"},
}
SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNASSESSED")
REQUIRED = ("findingId", "scopeId", "symptom", "causeCandidates", "target", "condition",
            "originRefs", "evidenceRefs", "searchManifestRef", "version")
SCOPE_KEYS = ("scopeId", "projectId", "snapshotId", "profileId", "mode", "instance", "resource", "observation")
AI_ACTORS = {"ai"}


def is_ai_actor(actor):
    name = str(actor).strip().lower()
    return name in AI_ACTORS or name.startswith("ai:")


class LedgerError(ValueError):
    pass


def _canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def validate_candidate(c):
    """Return issue codes. Unknown cause IDs and missing evidence are rejected."""
    if not isinstance(c, dict):
        return ['invalid_candidate']
    issues = [f"missing:{k}" for k in REQUIRED if k not in c or c[k] in (None, "")]
    for key in ('findingId', 'scopeId', 'symptom', 'searchManifestRef'):
        if not isinstance(c.get(key), str) or not c[key].strip():
            issues.append('invalid:' + key)
    causes = c.get('causeCandidates')
    if not isinstance(causes, list) or not causes or any(not isinstance(x, str) for x in causes):
        issues.append('invalid_cause_candidates')
    else:
        for cause in causes:
            if cause not in CAUSES:
                issues.append("unknown_cause:" + cause)
    for key in ('originRefs', 'evidenceRefs'):
        refs = c.get(key)
        if not isinstance(refs, list) or any(not isinstance(x, str) or not x.strip() for x in refs):
            issues.append('invalid:' + key)
    return issues


def search_complete(manifest):
    """A search can support review only if its declared scope was processed."""
    return bool(manifest) and bool(manifest.get("searchedRanges")) \
        and not manifest.get("unanalyzedRanges") and not manifest.get("unresolvedReferenceRefs") \
        and not manifest.get("truncated") and manifest.get("complete", True) is True


def same_scope(a, b):
    return all(a.get(k) == b.get(k) for k in SCOPE_KEYS)


def duplicate_key(c):
    """Structural identity. Text similarity is deliberately not used."""
    s = c["scope"]
    return _canon([[s.get(k) for k in SCOPE_KEYS], c["target"], c["condition"],
                   sorted(c["causeCandidates"])])


class FindingLedger:
    def __init__(self, scope):
        self.scope = dict(scope)
        self.findings = {}
        self.log = []
        self.rejected = []

    def _note(self, event, fid, **kw):
        self.log.append(dict(event=event, findingId=fid, **kw))

    def ingest(self, candidate, detector):
        """Import a candidate keeping its original detection ID, Pass and version."""
        if not isinstance(candidate, dict):
            return ['invalid_candidate']
        c = json.loads(json.dumps(candidate))
        c.setdefault("scope", self.scope)
        issues = validate_candidate(c)
        if not isinstance(c['scope'], dict) or not same_scope(c["scope"], self.scope) or c.get('scopeId') != self.scope.get('scopeId'):
            issues.append("scope_mismatch")
        if isinstance(c.get("findingId"), str) and c["findingId"] in self.findings:
            issues.append("duplicate_id")
        if not c.get("evidenceRefs"):
            issues.append("no_evidence")
        if issues:
            self.rejected.append({"findingId": c.get("findingId"), "issues": issues})
            return issues
        c.update(status="CANDIDATE", severity="UNASSESSED", reachability=c.get("reachability", "UNTESTED"),
                 rootCause=None, resolution=None, detectors=[detector], linked=[], mergedFrom=[],
                 history=[], supersededBy=None, staleBasis=None, fix={}, deferral=None, refutation=None)
        self.findings[c["findingId"]] = c
        self._note("ingest", c["findingId"], detector=detector)
        return []

    def duplicate_groups(self):
        groups = {}
        for f in self.findings.values():
            if f["supersededBy"] is None:
                groups.setdefault(duplicate_key(f), []).append(f["findingId"])
        return [ids for ids in groups.values() if len(ids) > 1]

    def merge(self, keep, drop, actor):
        if is_ai_actor(actor):
            raise LedgerError("ai_cannot_merge")
        if keep == drop or keep not in self.findings or drop not in self.findings:
            raise LedgerError("invalid_merge_targets")
        a, b = self.findings[keep], self.findings[drop]
        if a["supersededBy"] is not None or b["supersededBy"] is not None:
            raise LedgerError("superseded_merge_target")
        if duplicate_key(a) != duplicate_key(b):
            raise LedgerError("not_structural_duplicate")
        for ref, evidence in (b.get("evidence") or {}).items():
            if ref in (a.get("evidence") or {}) and a["evidence"][ref] != evidence:
                raise LedgerError("conflicting_evidence")
        for k in ("originRefs", "evidenceRefs", "detectors"):
            a[k] = a[k] + [x for x in b[k] if x not in a[k]]
        if b.get("evidence"):
            a.setdefault("evidence", {}).update(b["evidence"])
        bases = ([b["source"]] if b.get("source") else []) + b.get("sourceBases", [])
        if bases:
            a.setdefault("sourceBases", []).extend(x for x in bases if x not in a.get("sourceBases", []))
        a["mergedFrom"].append({"id": drop, "originRefs": b["originRefs"], "version": b["version"]})
        b["supersededBy"] = keep
        if a["status"] != "CANDIDATE":
            self.mark_changed({"merged_evidence"}, {keep})
        self._note("merge", keep, dropped=drop, actor=actor)

    def split(self, fid, parts, actor):
        """Split into findings with distinct conditions; the old ID is kept as superseded."""
        if is_ai_actor(actor):
            raise LedgerError("ai_cannot_split")
        src = self.findings[fid]
        if src["supersededBy"] is not None:
            raise LedgerError("superseded_split_target")
        if len(parts) < 2 or len({_canon(p["condition"]) for p in parts}) != len(parts):
            raise LedgerError("split_needs_distinct_conditions")
        child_ids = [p["findingId"] for p in parts]
        if len(set(child_ids)) != len(child_ids) or any(i in self.findings for i in child_ids):
            raise LedgerError("split_child_exists")
        ids = []
        for p in parts:
            child = {k: src[k] for k in REQUIRED if k not in ("findingId", "condition")}
            child.update(findingId=p["findingId"], condition=p["condition"], scope=src["scope"],
                         evidenceRefs=list(src["evidenceRefs"]))
            if self.ingest(child, src["detectors"][0]):
                raise LedgerError("split_child_invalid")
            self.findings[p["findingId"]]["splitFrom"] = fid
            ids.append(p["findingId"])
        src["supersededBy"] = ids
        self._note("split", fid, children=ids, actor=actor)
        return ids

    def link(self, a, b):
        self.findings[a]["linked"].append(b)
        self.findings[b]["linked"].append(a)

    def set_severity(self, fid, severity, actor):
        if severity not in SEVERITIES:
            raise LedgerError("bad_severity")
        if is_ai_actor(actor):
            raise LedgerError("ai_cannot_set_severity")
        self.findings[fid]["severity"] = severity

    def transition(self, fid, to, actor, **info):
        f = self.findings[fid]
        if is_ai_actor(actor):
            raise LedgerError("ai_cannot_transition")
        if to not in NEXT.get(f["status"], ()):
            raise LedgerError(f"illegal_transition:{f['status']}->{to}")
        if to == "CONFIRMED":
            if actor in AI_ACTORS or info.get("authority") not in ("designer", "approved_machine_rule"):
                raise LedgerError("confirm_needs_designer_or_approved_rule")
            review = info.get("review") or {}
            if not review.get("independent"):
                raise LedgerError("independent_review_required")
            if info.get("rootCause") not in CAUSES:
                raise LedgerError("root_cause_required")
            if info["rootCause"] not in f["causeCandidates"] and not info.get("causeRationale"):
                raise LedgerError("new_root_cause_needs_rationale")
            if f["symptom"].startswith("UNDEFINED") and not search_complete(info.get("manifest")):
                raise LedgerError("search_incomplete")
            f["rootCause"] = info["rootCause"]
        elif to == "REFUTED":
            if not info.get("refutationEvidence"):
                raise LedgerError("refutation_evidence_required")
            f["refutation"] = info["refutationEvidence"]
        elif to == "DEFERRED":
            if not all(info.get(k) for k in ("reason", "owner", "due", "approval")):
                raise LedgerError("deferral_fields_required")
            f["deferral"] = {k: info[k] for k in ("reason", "owner", "due", "approval")}
        elif to == "FIX_PLANNED":
            if actor in AI_ACTORS or not info.get("approvedTarget"):
                raise LedgerError("approved_fix_target_required")
            f["fix"] = {"route": CAUSES[f["rootCause"]][1], "target": info["approvedTarget"]}
        elif to == "FIX_VERIFIED":
            if not (info.get("artifact") and info.get("regression") and info.get("impactReassessed")):
                raise LedgerError("fix_verification_incomplete")
            f["fix"].update(artifact=info["artifact"], regression=info["regression"])
        elif to == "CLOSED":
            if actor in AI_ACTORS or info.get("commitOnly") or not info.get("review") \
                    or not info.get("residualChecked") or f["staleBasis"]:
                raise LedgerError("closure_conditions_unmet")
            if info.get("unanalyzedSourcesAffect"):
                raise LedgerError("unanalyzed_sources_affect_decision")
        f["history"].append({"from": f["status"], "to": to, "actor": actor})
        f["status"] = to
        self._note("transition", fid, to=to, actor=actor)

    def mark_changed(self, kinds, affected=None):
        """Dependency change: dependents become STALE; old decisions are never inherited."""
        out = []
        for f in self.findings.values():
            if f["supersededBy"] is not None or f["status"] in ("STALE", "CANDIDATE"):
                continue
            if affected is not None and f["findingId"] not in affected:
                continue
            f["staleBasis"] = {"changed": sorted(kinds), "previousStatus": f["status"]}
            f["history"].append({"from": f["status"], "to": "STALE", "actor": "system"})
            f["status"] = "STALE"
            out.append(f["findingId"])
        self._note("stale", None, changed=sorted(kinds), affected=out)
        return out

    def reopen(self, fid, actor):
        self.transition(fid, "REOPENED", actor)
        self.findings[fid]["staleBasis"] = None

    def coverage(self):
        live = [f for f in self.findings.values() if f["supersededBy"] is None]
        n = Counter(f["status"] for f in live)
        confirmed = [f for f in live if f["rootCause"] and f["status"] != "STALE"]
        verified = sum(1 for f in confirmed if f["status"] in ("FIX_VERIFIED", "CLOSED"))
        return {
            "detected": len(self.findings), "afterMerge": len(live),
            "confirmed": len(confirmed), "refuted": n["REFUTED"], "unresolved": n["UNRESOLVED"],
            "fixPlanned": sum(1 for f in confirmed if f["fix"]), "fixVerified": verified,
            "closed": n["CLOSED"], "stale": n["STALE"],
            "bySeverity": dict(Counter(f["severity"] for f in live)),
            "fixVerifiedRatio": verified / len(confirmed) if confirmed else None,
            "completenessClaim": False,
        }
