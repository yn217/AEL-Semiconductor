"""Snapshot-local checkpoint evidence. Results remain separate by run."""
from collections import defaultdict


class CheckpointEvidence:
    def __init__(self, model):
        self.rows = defaultdict(list)
        self.states = {}
        for run in model.by_kind["EvidenceRun"]:
            if run["profileId"] != model.profile or run.get("lifecycle") == "deprecated":
                continue
            state = getattr(model, "runs", {}).get(run["id"], "blocked")
            for result in run["results"]:
                key = result["patternId"], result["checkpointId"]
                self.rows[key].append(dict(runId=run["runId"], recordId=run["id"],
                    freshness=state, provenance=run["provenance"], status=result["status"],
                    commandCheck=getattr(model, "command_checks", {}).get(run["id"], "unverified"),
                    reason=result["reason"], artifactId=result.get("artifactId"), span=result.get("span")))
        for key, items in self.rows.items():
            items.sort(key=lambda item: (item["runId"], item["recordId"]))
            current = [item for item in items if item["freshness"] == "current" and item["provenance"] != "synthetic"]
            state = ("multiple" if len(current) > 1 else current[0]["status"] if current else
                     "stale" if any(item["freshness"] == "stale" for item in items) else
                     "demo" if any(item["freshness"] == "demo" for item in items) else
                     "blocked" if any(item["freshness"] == "blocked" for item in items) else "not_run")
            self.states[key] = state, len(current)

    def page(self, pattern, checkpoint, start=0, size=20):
        if not 0 <= start <= 10**9 or not 1 <= size <= 100:
            raise ValueError("Invalid evidence page")
        items = self.rows.get((pattern, checkpoint), ())
        state, count = self.states.get((pattern, checkpoint), ("not_run", 0))
        return dict(state=state, currentCount=count, total=len(items), start=start, items=items[start:start + size])
