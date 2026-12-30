"""Snapshot-local checkpoint evidence. Results remain separate by run."""
from collections import defaultdict
import hashlib
import json
from .verification_result_gui import audit_checkpoint_record


class CheckpointEvidence:
    def __init__(self, model):
        self.rows = defaultdict(list)
        self.states = {}
        self.audit_states = {}
        self.conflicts = {}
        self.conflict_rows = {}
        self.failures = {}
        self.failure_group_cache = {}
        self.failure_group_lookup = {}
        for run in model.by_kind["EvidenceRun"]:
            if run.get("lifecycle") == "deprecated":
                continue
            state = ("other_profile" if run["profileId"] != model.profile else
                     getattr(model, "runs", {}).get(run["id"], "blocked"))
            manifest = {key: run.get(key) for key in ("id", "revision", "runId", "profileId", "seed", "startedAt", "endedAt", "inputs",
                                                       "tool", "provenance", "artifacts", "commandArtifactId")}
            for result in run["results"]:
                key = result["patternId"], result["checkpointId"]
                command = getattr(model, "command_checks", {}).get(run["id"], "unverified")
                warnings = []
                if result["status"] == "pass":
                    if run["provenance"] == "synthetic" or state == "demo":
                        warnings.append("synthetic_pass")
                    elif state != "current":
                        warnings.append("noncurrent_pass")
                    if command != "matched":
                        warnings.append("command_unverified")
                self.rows[key].append(dict(runId=run["runId"], recordId=run["id"], profileId=run["profileId"],
                    patternId=result["patternId"], checkpointId=result["checkpointId"],
                    freshness=state, provenance=run["provenance"], status=result["status"],
                    commandCheck=command, warnings=warnings, manifest=manifest,
                    resultAudit=audit_checkpoint_record(result["status"], state, run["provenance"], command,
                                                       result.get("artifactId"), result.get("span")),
                    reason=result["reason"], artifactId=result.get("artifactId"), span=result.get("span")))
        for key, items in self.rows.items():
            items.sort(key=lambda item: (item["runId"], item["recordId"]))
            current = [item for item in items if item["freshness"] == "current" and item["provenance"] != "synthetic"]
            verdicts = defaultdict(set)
            for item in current:
                verdicts[item["runId"]].add(item["status"])
            conflicting = {rid for rid, values in verdicts.items() if {"pass", "fail"} <= values}
            if conflicting:
                positions = {}
                for index, item in enumerate(items):
                    if (item["runId"] not in conflicting or item["freshness"] != "current"
                            or item["provenance"] == "synthetic" or item["status"] not in ("pass", "fail")):
                        continue
                    item["warnings"].append("contradictory_run_verdicts")
                    positions.setdefault(item["runId"], {}).setdefault(item["status"], index)
                    if item["status"] != "pass":
                        continue
                    audit = item["resultAudit"]
                    item["resultAudit"] = dict(status="SUSPECT", reasons=["contradictory_run_verdicts", *audit["reasons"]])
                self.conflicts[key] = positions
                self.conflict_rows[key] = []
                for item in current:
                    if item["runId"] in positions and item["status"] in ("pass", "fail"):
                        self.conflict_rows[key].append(item)
                        other = "fail" if item["status"] == "pass" else "pass"
                        item["oppositeVerdictIndex"] = positions[item["runId"]][other]
            state = ("multiple" if len(current) > 1 else current[0]["status"] if current else
                     "stale" if any(item["freshness"] == "stale" for item in items) else
                     "demo" if any(item["freshness"] == "demo" for item in items) else
                     "blocked" if any(item["freshness"] == "blocked" for item in items) else
                     "other_profile" if any(item["freshness"] == "other_profile" for item in items) else "not_run")
            self.states[key] = state, len(current)
            self.audit_states[key] = ("CONFLICT" if conflicting else "AMBIGUOUS" if len(current) > 1 else current[0]["resultAudit"]["status"]
                                      if current else "NO_CURRENT")
            self.failures[key] = [item for item in items if item["status"] == "fail"]

    def page(self, pattern, checkpoint, start=0, size=20, status_filter=None, compact=False):
        if not 0 <= start <= 10**9 or not 1 <= size <= 100 or status_filter not in (None, "fail", "conflict"):
            raise ValueError("Invalid evidence page")
        items = self.rows.get((pattern, checkpoint), ())
        failures = self.failures.get((pattern, checkpoint), ())
        total = len(items)
        if status_filter == "fail":
            items = failures
        elif status_filter == "conflict":
            items = self.conflict_rows.get((pattern, checkpoint), ())
        state, count = self.states.get((pattern, checkpoint), ("not_run", 0))
        result = dict(state=state, currentCount=count, total=len(items), allCount=total, failureCount=len(failures),
                      auditState=self.audit_states.get((pattern, checkpoint), "NO_CURRENT"),
                      filter=status_filter, start=start, items=items[start:start + size])
        conflicts = self.conflicts.get((pattern, checkpoint))
        if conflicts:
            first = next(iter(conflicts))
            result["conflictCount"] = len(conflicts)
            result["conflictRecordCount"] = len(self.conflict_rows[(pattern, checkpoint)])
            result["conflictExample"] = dict(runId=first, **conflicts[first])
        if status_filter == "fail":
            key = pattern, checkpoint
            if key not in self.failure_group_cache:
                self.failure_group_cache[key] = self.failure_groups(failures, full=True)
            groups = self.failure_group_cache[key]
            result["failureGroups"] = dict(total=len(groups), items=[] if compact else [
                dict(g, indices=g["indices"][:100]) for g in groups[:100]])
        return result

    def group_page(self, pattern, checkpoint, start=0, size=20, group_id=None):
        if not 0 <= start <= 10**9 or not 1 <= size <= 100:
            raise ValueError("Invalid group page")
        key = pattern, checkpoint
        if key not in self.failure_group_cache:
            self.failure_group_cache[key] = self.failure_groups(self.failures.get(key, ()), full=True)
        groups = self.failure_group_cache[key]
        if group_id is None:
            return dict(total=len(groups), start=start, items=[
                dict(signature=g["signature"], reason=g["reason"], count=g["count"])
                for g in groups[start:start+size]])
        if key not in self.failure_group_lookup:
            self.failure_group_lookup[key] = {g["signature"]: g for g in groups}
        group = self.failure_group_lookup[key].get(group_id)
        if group is None:
            raise ValueError("Unknown failure group")
        return dict(total=group["count"], start=start, indices=group["indices"][start:start+size])

    @staticmethod
    def failure_groups(failures, full=False):
        """Group current recorded reasons with identical inputs, without inferring cause."""
        groups = {}
        for index, item in enumerate(failures):
            manifest = item.get("manifest") or {}
            if (item.get("freshness") != "current" or item.get("provenance") == "synthetic" or
                    not item.get("reason") or not manifest.get("inputs") or not manifest.get("tool")):
                continue
            signature = json.dumps([item["reason"], manifest.get("inputs"), manifest.get("tool"),
                                    manifest.get("seed"), item.get("commandCheck")],
                                   ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            digest = hashlib.sha256(signature.encode("utf-8")).hexdigest()
            group = groups.setdefault(digest, dict(signature=digest, reason=item["reason"], indices=[]))
            group["indices"].append(index)
        repeated = [dict(signature=g["signature"], reason=g["reason"], count=len(g["indices"]),
                         indices=g["indices"] if full else g["indices"][:100])
                    for g in groups.values() if len(g["indices"]) > 1]
        if full:
            return repeated
        return dict(items=repeated[:100], total=len(repeated))
