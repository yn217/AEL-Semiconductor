"""Coverage of registered obligations only. No inferred project-wide denominator."""
from collections import defaultdict

import model_loader


def build(model):
    obligations = {o["id"]: o for o in model.by_kind.get("VerificationObligation", ())
                   if o.get("profileId") == model.profile and o.get("lifecycle") != "deprecated"}
    links = defaultdict(lambda: dict(patterns=set(), sourceLinks=set(), currentRuns=set(), recordedPass=set()))
    checkpoints = defaultdict(set)
    for p in model.by_kind.get("VerificationPattern", ()):
        if model.profile not in model_loader.profiles(p) or p.get("lifecycle") == "deprecated":
            continue
        for cp in p.get("expected", ()):
            for oid in cp.get("obligationRefs", ()):
                if oid in obligations:
                    links[oid]["patterns"].add(p["id"])
                    checkpoints[p["id"], cp["id"]].add(oid)
    for t in model.by_kind.get("Trace", ()):
        if (t["id"] not in model.valid_traces or model.profile not in t.get("scope", ())
                or t.get("relation") not in {"observed_by", "verified_by", "realized_by"}):
            continue
        source = t.get("from", {})
        for oid in checkpoints.get((source.get("id"), source.get("fieldId")), ()):
            links[oid]["sourceLinks"].add(t["id"])
    for run in model.by_kind.get("EvidenceRun", ()):
        if model.runs.get(run["id"]) != "current" or run.get("provenance") == "demo":
            continue
        for result in run.get("results", ()):
            for oid in checkpoints.get((result.get("patternId"), result.get("checkpointId")), ()):
                links[oid]["currentRuns"].add(run["id"])
                if result.get("status") == "pass":
                    links[oid]["recordedPass"].add(run["id"])
    rows = []
    for oid, ob in sorted(obligations.items()):
        rows.append(dict(id=oid, requirementId=ob.get("requirementId"), applicability=ob.get("applicability"),
                         **{k: sorted(links[oid][k]) for k in ("patterns", "sourceLinks", "currentRuns", "recordedPass")}))
    applicable = [r for r in rows if r["applicability"] == "applicable"]
    counts = {k: sum(bool(r[k]) for r in applicable) for k in ("patterns", "sourceLinks", "currentRuns", "recordedPass")}
    gaps = [r for r in applicable if any(not r[k] for k in ("patterns", "sourceLinks", "currentRuns", "recordedPass"))]
    return dict(rows=rows, gaps=gaps, total=len(rows), applicable=len(applicable), other=len(rows)-len(applicable), counts=counts)


def page(index, offset=0, gaps=False):
    if type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError("Invalid coverage offset")
    rows = index["gaps"] if gaps else index["rows"]
    keys = ("patterns", "sourceLinks", "currentRuns", "recordedPass")
    items = [dict(r, **{k: r[k][:20] for k in keys}, linkCounts={k: len(r[k]) for k in keys})
             for r in rows[offset:offset+50]]
    return dict(total=index["total"], applicable=index["applicable"], other=index["other"], counts=index["counts"],
                filteredTotal=len(rows), items=items, next=offset+50 if offset+50 < len(rows) else None)
