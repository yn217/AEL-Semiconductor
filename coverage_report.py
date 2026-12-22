"""Conservative, profile-local verification completeness from a loaded model.

Each obligation is counted once. Only current approvals and current evidence
can satisfy a metric. Multiple current runs require an explicit selection.
"""
from collections import defaultdict

from model_loader import approved_na


def measurements(model, requirement_ids=None, run_id=None):
    """Yield independently measured bin counts; never combine runs or infer PASS."""
    for run in sorted(model.by_kind["EvidenceRun"], key=lambda r: (r["runId"], r["id"])):
        if (run.get("lifecycle") == "deprecated" or run["profileId"] != model.profile or run["provenance"] == "synthetic"
                or getattr(model, "runs", {}).get(run["id"]) != "current"
                or run_id and run["runId"] != run_id):
            continue
        for item in run.get("coverageMeasurements", []):
            if requirement_ids is not None and item["requirementId"] not in requirement_ids:
                continue
            total = item["total"]
            yield dict(item, runId=run["runId"], profileId=model.profile, tool=run["tool"],
                       percent=round(100 * item["covered"] / total, 2) if total else None)


def report(model, by="requirement", run_id=None, *, summary_only=False, requirement_ids=None):
    if by not in {"requirement", "obligation", "pattern"}:
        raise ValueError("invalid coverage grouping")
    records, profile = model.records, model.profile
    def approved(key):
        record = records.get(key, {})
        return (record.get("lifecycle") != "deprecated" and
                model.reviews.get(key, {}).get("decision") == "approved" and
                (record.get("kind") != "Trace" or key in model.valid_traces) and
                all(a in model.resolved for a in record.get("sourceAnchors", [])))
    patterns, obligations, runs = (defaultdict(list) for _ in range(3))
    verified, implemented_links = defaultdict(list), defaultdict(set)
    for trace in model.by_kind["Trace"]:
        if (trace["id"] in model.valid_traces and profile in trace["scope"]
                and approved(trace["id"])):
            owner, target = trace["from"], trace["to"]
            if trace["relation"] == "verified_by":
                verified[(owner["id"], target["id"])].append((owner.get("fieldId"), target.get("fieldId")))
            elif trace["relation"] == "implemented_by":
                implemented_links[owner["id"]].add(owner.get("fieldId"))
    for pattern in model.by_kind["VerificationPattern"]:
        if profile in pattern["profiles"] and pattern.get("lifecycle") != "deprecated":
            for cp in pattern["expected"]:
                for oid in cp["obligationRefs"]:
                    patterns[oid].append((pattern, cp))
    for ob in model.by_kind["VerificationObligation"]:
        if ob["profileId"] == profile and ob.get("lifecycle") != "deprecated":
            obligations[(ob["requirementId"], ob["acceptanceId"])].append(ob)
    if run_id and not any(r["runId"] == run_id and r["profileId"] == profile and r.get("lifecycle") != "deprecated"
                          and getattr(model, "runs", {}).get(r["id"]) == "current"
                          for r in model.by_kind["EvidenceRun"]):
        raise ValueError("selected run is unknown or not current for this profile")
    for run in model.by_kind["EvidenceRun"]:
        if (run.get("lifecycle") == "deprecated" or run["profileId"] != profile
                or getattr(model, "runs", {}).get(run["id"]) != "current"
                or run["provenance"] == "synthetic" or run_id and run["runId"] != run_id):
            continue
        for result in run["results"]:
            runs[(result["patternId"], result["checkpointId"])].append((run["runId"], result["status"]))

    def empty_counts():
        return dict.fromkeys(("applicable", "na", "undecided", "plan", "implementation", "evaluated", "passed"), 0)

    def add_count(counts, row):
        counts[{"applicable": "applicable", "NA": "na"}.get(row["applicability"], "undecided")] += 1
        for key in ("plan", "implementation", "evaluated", "passed"):
            counts[key] += row[key]

    def count_metrics(counts):
        a, n, u = (counts[key] for key in ("applicable", "na", "undecided"))
        def ratio(num, den):
            return dict(numerator=num, denominator=den, percent=round(100 * num / den, 2) if den else None)
        return dict(counts=counts, rates={"applicability": ratio(a + n, a + n + u),
            **{k: ratio(counts[k], a) for k in ("plan", "implementation", "evaluated", "passed")}})

    def metrics(rows):
        counts = empty_counts()
        for row in rows:
            add_count(counts, row)
        return count_metrics(counts)

    rows, pattern_groups = [], defaultdict(list)
    summary_counts = empty_counts()
    requirements = sorted((r for r in model.by_kind["Requirement"]
        if (requirement_ids is None or r["id"] in requirement_ids) and r["verificationScope"] == "leaf"
        and r["lifecycle"] != "deprecated" and profile in r["applicability"]["profiles"]), key=lambda r: r["id"])
    for req in requirements:
        for ac in req["acceptance"]:
            targets = obligations[(req["id"], ac["id"])] or [None]
            for ob in sorted(targets, key=lambda o: o["id"] if o else ""):
                state, reasons = "undecided", []
                if ob and ob["applicability"] == "applicable":
                    state = "applicable"
                elif ob and approved_na(model, ob) and approved(ob["id"]):
                    state = "NA"
                else:
                    reasons.append("applicability_unresolved")
                mapped, candidate_ids, expected_counts = [], set(), defaultdict(int)
                for pattern, cp in patterns.get(ob["id"] if ob else "", ()):
                    candidate_ids.add(pattern["id"])
                    if approved(pattern["id"]):
                        expected_counts[pattern["id"]] += 1
                    if approved(pattern["id"]) and any(src in (None, ac["id"]) and dst in (None, cp["id"])
                           for src, dst in verified[(req["id"], pattern["id"])]):
                        mapped.append((pattern, cp))
                mapped_counts = defaultdict(int)
                for pattern, _ in mapped:
                    mapped_counts[pattern["id"]] += 1
                # A partially linked pattern cannot satisfy an obligation.
                mapped = [(p, cp) for p, cp in mapped if mapped_counts[p["id"]] == expected_counts[p["id"]]]
                fields = implemented_links[req["id"]]
                implemented = None in fields or ac["id"] in fields
                def classify(mapping):
                    issues = list(reasons)
                    plan = state == "applicable" and approved(req["id"]) and bool(mapping)
                    implementation = plan and implemented
                    keys = {(p["id"], cp["id"]) for p, cp in mapping}
                    candidates = {rid for key in keys for rid, _ in runs[key]}
                    selected = next(iter(candidates)) if len(candidates) == 1 else None
                    outcomes = [next((status for rid, status in runs[key] if rid == selected), None) for key in keys]
                    evaluated = implementation and bool(keys) and selected is not None and all(
                        status in ("pass", "fail") for status in outcomes)
                    passed = evaluated and all(status == "pass" for status in outcomes)
                    if state == "applicable":
                        if not plan: issues.append("plan_unapproved_or_missing")
                        if plan and not implemented: issues.append("implementation_unapproved_or_missing")
                        if len(candidates) > 1: issues.append("select_baseline_run")
                        if not evaluated: issues.append("evaluation_incomplete")
                        if any(status == "fail" for key in keys for _, status in runs[key]): issues.append("fail")
                    return dict(requirementId=req["id"], acceptanceId=ac["id"],
                        obligationId=ob["id"] if ob else None, patternIds=sorted({p["id"] for p, _ in mapping}),
                        applicability=state, plan=bool(plan), implementation=bool(implementation),
                        evaluated=bool(evaluated), passed=bool(passed), reasons=issues)
                row = classify(mapped)
                add_count(summary_counts, row)
                if not summary_only:
                    rows.append(row)
                if by == "pattern" and not summary_only:
                    per_pattern = defaultdict(list)
                    for pattern, cp in mapped:
                        per_pattern[pattern["id"]].append((pattern, cp))
                    if not candidate_ids:
                        pattern_groups[None].append(classify([]))
                    for pid in sorted(candidate_ids):
                        pattern_groups[pid].append(classify(per_pattern[pid]))
    measured = measurements(model, requirement_ids, run_id)
    measured_rows = None if summary_only else list(measured)
    count = sum(1 for _ in measured) if summary_only else len(measured_rows)
    summary_result = count_metrics(summary_counts)
    summary_result["functionalCoverage"] = dict(measurements=count)
    if summary_only:
        return dict(summary=summary_result)
    groups = defaultdict(list)
    for row in rows if by != "pattern" else []:
        ids = ([row["requirementId"]] if by == "requirement" else [row["obligationId"]]
               if by == "obligation" else row["patternIds"] or [None])
        for key in ids:
            groups[key].append(row)
    if by == "pattern":
        groups = pattern_groups
    return dict(profileId=profile, groupBy=by, runId=run_id,
                denominatorScope="registered obligations and acceptances without obligations", summary=summary_result,
                groups=[dict(id=key, **metrics(group)) for key, group in sorted(groups.items(), key=lambda x: x[0] or "")],
                rows=rows, measuredFunctionalCoverage=measured_rows or None,
                note="Functional coverage uses reported bin counts from current evidence runs; runs are not merged.")


def summary(model):
    """Compute aggregate counts without retaining per-obligation report rows."""
    return report(model, summary_only=True)["summary"]


def _cell(numerator, denominator, reason):
    """Numerator/denominator cell; an unknown or zero denominator yields no rate."""
    if not denominator:
        return dict(numerator=None, denominator=None, percent=None, state="unknown",
                    reason=reason if denominator is None else "分母が0のため率なし")
    return dict(numerator=numerator, denominator=denominator, percent=round(100 * numerator / denominator, 2),
                state="complete" if numerator == denominator else "incomplete", reason=None)


def dashboard(model, run_id=None):
    """Hierarchy table for the Coverage screen; measured coverage stays a separate count."""
    import hashlib
    data = report(model, by="requirement", run_id=run_id)
    unresolved = "適用判断が未決のため分母不明"

    def cells(counts):
        applicable, na, undecided = counts["applicable"], counts["na"], counts["undecided"]
        denominator = None if undecided else applicable
        return dict(
            obligations=dict(count=applicable + na + undecided, state="count"),
            plan=_cell(counts["plan"], denominator, unresolved),
            implementation=_cell(counts["implementation"], denominator, unresolved),
            evaluated=_cell(counts["evaluated"], denominator, unresolved),
            passed=_cell(counts["passed"], denominator, unresolved),
            undecided=dict(count=undecided, state="count"),
            excluded=dict(count=na, state="count"))

    scope = "\0".join(str(p) for p in (model.snapshot_id, model.profile, run_id))
    return dict(
        snapshotId=model.snapshot_id, profileId=model.profile, runId=run_id,
        scopeDigest=hashlib.sha256(scope.encode()).hexdigest(),
        runs=sorted(r["runId"] for r in model.by_kind["EvidenceRun"]
                    if r.get("lifecycle") != "deprecated" and r["profileId"] == model.profile
                    and getattr(model, "runs", {}).get(r["id"]) == "current" and r["provenance"] != "synthetic"),
        aggregation="適用義務を分母に計画・実装リンク・実行・PASSを独立集計。profile・runは合算しない。DEMO(synthetic)と旧版の証跡は除外。",
        freshness=dict(snapshotId=model.snapshot_id, state="current"),
        ip=dict(id=None, reason="仕様にIP階層の定義がないため未判定"),
        total=cells(data["summary"]["counts"]),
        rows=[dict(id=g["id"], **cells(g["counts"])) for g in data["groups"]],
        measured=dict(count=len(data["measuredFunctionalCoverage"] or []),
                      state="measured" if data["measuredFunctionalCoverage"] else "not_measured"))
