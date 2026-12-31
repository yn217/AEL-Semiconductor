"""Conservative, profile-local verification completeness from a loaded model.

Each obligation is counted once. Only current approvals and current evidence
can satisfy a metric. Multiple current runs require an explicit selection.
"""

from sael.project.resources import RESOURCE_ROOT
import json
from collections import defaultdict
from pathlib import Path

from model_loader import approved_na, digest
from .verification_result_gui import audit_checkpoint_record


def coverage_percent(numerator, denominator):
    """Keep an incomplete population below 100% after display rounding."""
    if not denominator:
        return None
    value = round(100 * numerator / denominator, 2)
    return min(value, 99.99) if numerator < denominator else value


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
                       percent=coverage_percent(item["covered"], total))


def report(model, by="requirement", run_id=None, *, summary_only=False, requirement_ids=None, row_sink=None,
           dashboard_only=False):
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
    checkpoint_audits = defaultdict(list)
    observed = defaultdict(set)
    verified, implemented_links = defaultdict(list), defaultdict(set)
    # Restrict secondary indexes before expanding checkpoint and evidence fan-out.
    scoped = requirement_ids is not None
    if scoped:
        requirement_ids = frozenset(requirement_ids)
    obligation_ids, checkpoint_ids = set(), set()
    for ob in model.by_kind["VerificationObligation"]:
        if scoped and ob["requirementId"] not in requirement_ids:
            continue
        if ob["profileId"] == profile and ob.get("lifecycle") != "deprecated":
            obligations[(ob["requirementId"], ob["acceptanceId"])].append(ob)
            if scoped:
                obligation_ids.add(ob["id"])
    for pattern in model.by_kind["VerificationPattern"]:
        if profile in pattern["profiles"] and pattern.get("lifecycle") != "deprecated":
            for cp in pattern["expected"]:
                for oid in cp["obligationRefs"]:
                    if scoped and oid not in obligation_ids:
                        continue
                    patterns[oid].append((pattern, cp))
                    if scoped:
                        checkpoint_ids.add((pattern["id"], cp["id"]))
    for trace in model.by_kind["Trace"]:
        if (trace["id"] in model.valid_traces and profile in trace["scope"]
                and approved(trace["id"])):
            owner, target = trace["from"], trace["to"]
            if scoped:
                if trace["relation"] == "observed_by":
                    if (owner["id"], owner.get("fieldId")) not in checkpoint_ids:
                        continue
                elif owner["id"] not in requirement_ids:
                    continue
            if trace["relation"] == "verified_by":
                verified[(owner["id"], target["id"])].append((owner.get("fieldId"), target.get("fieldId")))
            elif trace["relation"] == "observed_by":
                observed[(owner["id"], owner.get("fieldId"))].add(target["id"])
            elif trace["relation"] == "implemented_by":
                implemented_links[owner["id"]].add(owner.get("fieldId"))
    if run_id and not any(r["runId"] == run_id and r["profileId"] == profile and r.get("lifecycle") != "deprecated"
                          and r["provenance"] != "synthetic"
                          and getattr(model, "runs", {}).get(r["id"]) == "current"
                          for r in model.by_kind["EvidenceRun"]):
        raise ValueError("selected run is unknown or not current for this profile")
    run_states = {}
    for run in model.by_kind["EvidenceRun"]:
        if (run.get("lifecycle") == "deprecated" or run["profileId"] != profile
                or getattr(model, "runs", {}).get(run["id"]) != "current"
                or run["provenance"] == "synthetic" or run_id and run["runId"] != run_id):
            continue
        # A run is a separate unit. In scoped reports only runs with a
        # result in the requested scope participate; profile reports also
        # include empty runs. Duplicate results cannot establish a pass.
        selected = [result for result in run["results"]
                    if not scoped or (result["patternId"], result["checkpointId"]) in checkpoint_ids]
        statuses = defaultdict(list)
        for result in selected:
            statuses[(result["patternId"], result["checkpointId"])].append(result["status"])
        if not scoped or selected:
            if any(len(values) > 1 for values in statuses.values()):
                state = "ambiguous"
            elif any(values[0] == "fail" for values in statuses.values()):
                state = "failed"
            elif not statuses or any(values[0] not in ("pass", "fail") for values in statuses.values()):
                state = "incomplete"
            else:
                state = "passed"
            run_states[run["id"]] = state
        for result in selected:
            key = (result["patternId"], result["checkpointId"])
            if scoped and key not in checkpoint_ids:
                continue
            # Keep record identity for aggregation. Even malformed inputs with
            # duplicate logical run IDs must never merge separate executions.
            runs[key].append((run["id"], result["status"]))
            if result["status"] == "pass":
                audit = audit_checkpoint_record(result["status"], "current", run["provenance"],
                    getattr(model, "command_checks", {}).get(run["id"], "unverified"),
                    result.get("artifactId"), result.get("span"))
                checkpoint_audits[key].append(audit["status"])

    def empty_counts():
        return dict.fromkeys(("applicable", "na", "undecided", "plan", "implementation", "evaluated", "passed"), 0)

    def gap_counts():
        return dict.fromkeys(("unlinked", "insufficient_evidence", "unexecuted", "failed"), 0)

    def add_gaps(gaps, row):
        if row["applicability"] != "applicable":
            return
        insufficient = (any(reason in row["reasons"] for reason in
                            ("select_baseline_run", "duplicate_checkpoint_result", "checkpoint_result_unresolved",
                             "checkpoint_evidence_missing"))
                        or (row["plan"] and not row["implementation"]))
        gaps["unlinked"] += not row["plan"]
        gaps["insufficient_evidence"] += bool(insufficient)
        gaps["unexecuted"] += bool(row["implementation"] and not row["evaluated"] and not insufficient)
        gaps["failed"] += "fail" in row["reasons"]

    def add_count(counts, row):
        counts[{"applicable": "applicable", "NA": "na"}.get(row["applicability"], "undecided")] += 1
        for key in ("plan", "implementation", "evaluated", "passed"):
            counts[key] += row[key]

    def count_metrics(counts, gaps=None):
        a, n, u = (counts[key] for key in ("applicable", "na", "undecided"))
        def ratio(num, den):
            return dict(numerator=num, denominator=den, percent=coverage_percent(num, den))
        return dict(counts=counts, gaps=gaps if gaps is not None else gap_counts(), rates={"applicability": ratio(a + n, a + n + u),
            **{k: ratio(counts[k], None if u else a) for k in ("plan", "implementation", "evaluated", "passed")}})

    def metrics(rows):
        counts, gaps = empty_counts(), gap_counts()
        for row in rows:
            add_count(counts, row)
            add_gaps(gaps, row)
        return count_metrics(counts, gaps)

    # These populations have different units. Deduplicate each before calculating
    # rates, so a shared pattern or checker is never counted once per obligation.
    dimension_patterns, linked_patterns, checkpoint_keys = set(), set(), set()
    linked_checkers = set()
    checker_ids = {a["id"] for a in model.by_kind.get("Artifact", [])
                   if a.get("artifactKind") in ("sva", "checker")
                   and a.get("lifecycle") != "deprecated" and profile in a.get("profiles", [])}
    rows, pattern_groups = [], defaultdict(list)
    requirement_counts = defaultdict(empty_counts)
    summary_counts, summary_gaps = empty_counts(), gap_counts()
    execution_counts = dict.fromkeys(("NO_PATTERN", "NOT_RUN", "AMBIGUOUS", "PARTIAL", "INCONCLUSIVE", "FAIL", "PASS"), 0)

    def execution_state(candidates):
        # Recorded current run results are independent of link approval and
        # implementation coverage. They do not establish obligation fulfillment.
        keys = {(p["id"], cp["id"]) for p, cp in candidates}
        outcomes = [item for key in keys for item in runs.get(key, ())]
        ids = {rid for rid, _ in outcomes}
        per_key = [runs.get(key, ()) for key in keys]
        if not keys:
            state = "NO_PATTERN"
        elif len(ids) > 1 or any(len(values) > 1 for values in per_key):
            state = "AMBIGUOUS"
        elif not outcomes or all(status == "not_run" for _, status in outcomes):
            state = "NOT_RUN"
        elif any(not values for values in per_key):
            state = "PARTIAL"
        elif any(status not in ("pass", "fail") for _, status in outcomes):
            state = "INCONCLUSIVE"
        else:
            state = "FAIL" if any(status == "fail" for _, status in outcomes) else "PASS"
        return dict(state=state, runCount=len(ids), checkpointCount=len(keys),
                    recordedCheckpointCount=sum(bool(values) for values in per_key))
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
                candidates_for_obligation = patterns.get(ob["id"] if ob else "", ())
                execution = execution_state(candidates_for_obligation)
                if state == "applicable":
                    execution_counts[execution["state"]] += 1
                if dashboard_only and (state != "applicable" or not candidates_for_obligation):
                    # No downstream metric can be met without an applicable, linked pattern.
                    bucket = "na" if state == "NA" else state
                    requirement_counts[req["id"]][bucket] += 1
                    summary_counts[bucket] += 1
                    continue
                mapped, candidate_ids, expected_counts = [], set(), defaultdict(int)
                for pattern, cp in candidates_for_obligation:
                    candidate_ids.add(pattern["id"])
                    if not approved(pattern["id"]):
                        continue
                    expected_counts[pattern["id"]] += 1
                    if any(src in (None, ac["id"]) and dst in (None, cp["id"])
                           for src, dst in verified.get((req["id"], pattern["id"]), ())):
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
                    candidates = {rid for key in keys for rid, _ in runs.get(key, ())}
                    selected = next(iter(candidates)) if len(candidates) == 1 else None
                    results = [[status for rid, status in runs.get(key, ()) if rid == selected] for key in keys]
                    # Duplicate results cannot establish a verdict, even if they agree.
                    outcomes = [values[0] if len(values) == 1 else None for values in results]
                    evaluated = implementation and bool(keys) and selected is not None and all(
                        status in ("pass", "fail") for status in outcomes)
                    passed = evaluated and all(status == "pass" for status in outcomes)
                    if state == "applicable":
                        if not plan: issues.append("plan_unapproved_or_missing")
                        if plan and not implemented: issues.append("implementation_unapproved_or_missing")
                        if len(candidates) > 1: issues.append("select_baseline_run")
                        if any(len(values) > 1 for values in results): issues.append("duplicate_checkpoint_result")
                        if selected is not None and any(not values for values in results):
                            issues.append("checkpoint_evidence_missing")
                        if any(status not in ("pass", "fail") for values in results for status in values):
                            issues.append("checkpoint_result_unresolved")
                        if not evaluated: issues.append("evaluation_incomplete")
                        if any(status == "fail" for key in keys for _, status in runs.get(key, ())): issues.append("fail")
                    return dict(requirementId=req["id"], acceptanceId=ac["id"],
                        obligationId=ob["id"] if ob else None, patternIds=sorted({p["id"] for p, _ in mapping}),
                        applicability=state, plan=bool(plan), implementation=bool(implementation),
                        evaluated=bool(evaluated), passed=bool(passed), reasons=issues)
                row = classify(mapped)
                row["execution"] = execution
                if dashboard_only:
                    # Retain one counter per requirement, never the individual obligation rows.
                    add_count(requirement_counts[req["id"]], row)
                    add_count(summary_counts, row)
                    continue
                dimension_patterns.update(candidate_ids)
                if state == "applicable" and approved(req["id"]):
                    linked_patterns.update(p["id"] for p, _ in mapped)
                    for pattern, cp in mapped:
                        key = (pattern["id"], cp["id"])
                        checkpoint_keys.add(key)
                        linked_checkers.update(a for a in observed.get(key, ())
                                               if a in checker_ids and approved(a))
                add_count(summary_counts, row)
                add_gaps(summary_gaps, row)
                if row_sink is not None:
                    row_sink(row, mapped)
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
    if dashboard_only:
        preview = []
        count = 0
        for count, item in enumerate(measured, 1):
            if count <= 100:
                preview.append(item)
        return dict(counts=summary_counts, requirements=requirement_counts, executionStates=execution_counts,
                    measurementCount=count, preview=preview)
    measured_rows = None if summary_only else list(measured)
    count = sum(1 for _ in measured) if summary_only else len(measured_rows)
    summary_result = count_metrics(summary_counts, summary_gaps)
    summary_result["functionalCoverage"] = dict(measurements=count)
    summary_result["executionStates"] = execution_counts
    def dimension(numerator, denominator):
        return dict(numerator=numerator, denominator=denominator,
                    percent=coverage_percent(numerator, denominator))
    evaluated_keys, passed_keys, failed_keys, ambiguous_keys = set(), set(), set(), set()
    for key in checkpoint_keys:
        outcomes = runs.get(key, ())
        # A duplicate result within one run is as ambiguous as competing runs.
        # Never let list order select a PASS for the checkpoint dimensions.
        if len(outcomes) > 1:
            ambiguous_keys.add(key)
        elif outcomes and outcomes[0][1] in ("pass", "fail"):
            evaluated_keys.add(key)
            (passed_keys if outcomes[0][1] == "pass" else failed_keys).add(key)
    # Recorded verdicts and evidence qualification have different denominators
    # and must remain visible separately. V1 does not record comparison counts.
    audit_states = dict(suspect=0, unverified=0, qualified=0)
    for key in passed_keys:
        status = checkpoint_audits[key][0] if checkpoint_audits[key] else "SUSPECT"
        audit_states[{"SUSPECT": "suspect", "UNVERIFIED": "unverified",
                      "VERIFIED": "qualified"}.get(status, "suspect")] += 1
    summary_result["dimensions"] = dict(
        obligations=dimension(summary_counts["passed"], None if summary_counts["undecided"] else summary_counts["applicable"]),
        patterns=dimension(len(linked_patterns), len(dimension_patterns)),
        checkers=dimension(len(linked_checkers), len(checker_ids)),
        checkpointEvidence=dimension(len(evaluated_keys), len(checkpoint_keys)),
        checkpointPass=dimension(len(passed_keys), len(checkpoint_keys)),
        runs=dimension(sum(state == "passed" for state in run_states.values()), len(run_states)),
        runStates={state: sum(value == state for value in run_states.values())
                   for state in ("passed", "failed", "ambiguous", "incomplete")},
        checkpointAudit=audit_states,
        evidenceStates=dict(failed=len(failed_keys), ambiguous=len(ambiguous_keys),
                            insufficient_or_unexecuted=len(checkpoint_keys - evaluated_keys - ambiguous_keys)),
        scope="Registered patterns for scoped obligations; profile checkers; approved linked applicable checkpoints")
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


def map_split_to_obligations(rows, mapping, known_obligation_ids):
    """Attach explicitly supplied verification obligations to split candidate rows.

    A row is mapped only when every listed obligation exists; there is no inferred mapping,
    and a mapped row is a plan link, never evaluated or passed (no evidence is consulted)."""
    out, mapped = [], 0
    for row in rows:
        ids = sorted(mapping.get(row["id"], []))
        ok = bool(ids) and all(i in known_obligation_ids for i in ids)
        mapped += ok
        out.append(dict(row, obligationRefs=ids if ok else [],
                        obligationState="mapped" if ok else "unmapped" if not ids else "unknown_obligation",
                        evaluated=False, passed=False))
    return dict(rows=out, counts=dict(total=len(rows), mapped=mapped, unmapped=len(rows) - mapped,
                                      evaluated=0, passed=0))


def map_interface_candidates_to_obligations(items, mapping, known_obligation_ids):
    """Map registered interface candidates to 09 obligations via their combination row id.

    mapping: {combinationRef: [obligation ids]}. Returns the split-style result plus
    obligationMap {candidateId: ids} (mapped only) for explore(); nothing is evaluated."""
    rows = [dict(id=i["combinationRef"], candidateId=i["id"]) for i in items if i["status"] == "registered"]
    result = map_split_to_obligations(rows, mapping, known_obligation_ids)
    result["obligationMap"] = {r["candidateId"]: r["obligationRefs"] for r in result["rows"] if r["obligationRefs"]}
    return result


def map_memory_cells_to_obligations(cells, registrations, known_obligation_ids):
    """Map registered memory exploration cells to their 09 obligations via the registered row id.

    registrations: {cell id: combination row id}. Cells without an obligation kind in 09 stay
    unmapped and keep obligationState; nothing is evaluated or passed."""
    by_row = {registrations[c["id"]]: c for c in cells if c["id"] in registrations}
    mapping = {row_id: c["obligationRefs"] for row_id, c in by_row.items()}
    rows = [dict(id=row_id, candidateId=c["id"]) for row_id, c in by_row.items()]
    result = map_split_to_obligations(rows, mapping, known_obligation_ids)
    for row in result["rows"]:
        cell = by_row[row["id"]]
        if row["obligationState"] == "unmapped":
            row["obligationState"] = cell["obligationState"]
    return result


def map_interrupt_candidates_to_obligations(registrations, mapping, known_obligation_ids):
    """Map registered interrupt candidates to 09 obligations.

    registrations: {candidate id: combination row id}; mapping: {candidate id: [obligation ids]}.
    docs/09 states no interrupt obligation kind, so candidates absent from mapping stay unmapped;
    nothing is inferred, evaluated or passed."""
    unknown = set(mapping) - set(registrations)
    if unknown:
        raise ValueError("Mapping names an unregistered candidate: " + ", ".join(sorted(unknown)))
    rows = [dict(id=row_id, candidateId=cid) for cid, row_id in registrations.items()]
    return map_split_to_obligations(rows, {registrations[c]: ids for c, ids in mapping.items()}, known_obligation_ids)


def map_power_candidates_to_obligations(registrations, mapping, obligations, profile_id):
    """Map registered power candidates to real 09 obligations of this profile.

    mapping is reviewer-supplied {candidate id: [obligation ids]}; other-profile, deprecated or unknown
    obligation IDs leave the candidate unmapped. docs/09 states no power obligation kind."""
    return map_interrupt_candidates_to_obligations(
        registrations, mapping, known_obligation_ids(obligations, profile_id))


def map_ordering_candidates_to_obligations(registrations, mapping, obligations, profile_id, snapshot_id):
    """Map registered transaction-ordering candidates to 09 obligations; same contract as arbitration.

    Candidates absent from mapping stay unmapped; deprecated, other-profile or other-snapshot obligations never count."""
    current = [o for o in obligations if o.get("snapshotId") == snapshot_id]
    return map_interrupt_candidates_to_obligations(
        registrations, mapping, known_obligation_ids(current, profile_id))


def known_obligation_ids(obligations, profile_id):
    """IDs of real 09 VerificationObligation records usable for mapping in this profile.

    Deprecated records and records of other profiles are excluded."""
    return {o["id"] for o in obligations if o.get("kind") == "VerificationObligation"
            and o.get("profileId") == profile_id and o.get("lifecycle") != "deprecated"}


def map_arbitration_candidates_to_obligations(registrations, mapping, obligations, profile_id):
    """Map registered arbitration candidates (docs/43 9.3) to real 09 obligations.

    mapping: {candidate id: [obligation ids]} supplied by a reviewer; no mapping is inferred from
    obligation text. Unknown, other-profile or deprecated obligation IDs leave the candidate unmapped."""
    return map_interrupt_candidates_to_obligations(
        registrations, mapping, known_obligation_ids(obligations, profile_id))


def map_dft_candidates_to_obligations(registrations, mapping, obligations, profile_id):
    """Map registered DFT/Scan/MBIST candidates (docs/49 9.3) to real 09 obligations.

    mapping is reviewer-supplied {candidate id: [obligation ids]}; nothing is inferred from obligation
    text. Unknown, other-profile or deprecated obligation IDs leave the candidate unmapped."""
    return map_interrupt_candidates_to_obligations(
        registrations, mapping, known_obligation_ids(obligations, profile_id))


def map_soc_candidates_to_obligations(registrations, evaluated_rows, known_obligation_ids):
    """Map registered SoC cross-IP candidates to 09 obligations.

    The obligation is the evaluate() row's obligationRef (caller supplied per category); it is
    attached only when it exists in known_obligation_ids, otherwise the candidate stays unmapped.
    Nothing is inferred, evaluated or passed."""
    by_id = {r["candidateId"]: r for r in evaluated_rows}
    unknown = set(registrations) - set(by_id)
    if unknown:
        raise ValueError("Registration names an unevaluated candidate: " + ", ".join(sorted(unknown)))
    mapping = {cid: [by_id[cid]["obligationRef"]] for cid in registrations if by_id[cid]["obligationRef"]}
    return map_interrupt_candidates_to_obligations(registrations, mapping, known_obligation_ids)


def summary(model):
    """Compute aggregate counts without retaining per-obligation report rows."""
    return report(model, summary_only=True)["summary"]


def map_numeric_candidates(model, registered):
    """Map registered numeric candidates to this profile's non-deprecated 09 obligations by explicit ref only.

    Refs naming no such obligation are `danglingRefs`; candidates with no resolvable ref are `unmapped`.
    out_of_scope candidates are listed apart so they are not counted as missing. Candidates of another profile
    are `profileMismatch`. Nothing is inferred from names.
    """
    known = {ob["id"] for ob in model.by_kind["VerificationObligation"]
             if ob["profileId"] == model.profile and ob.get("lifecycle") != "deprecated"}
    mapped, unmapped, dangling, out_of_scope, mismatch = {}, [], {}, [], []
    for c in sorted(registered, key=lambda r: r["id"]):
        if c.get("profileId") != model.profile:
            mismatch.append(c["id"])
            continue
        if c["explorationState"] == "out_of_scope":
            out_of_scope.append(c["id"])
            continue
        good = [r for r in c["obligationRefs"] if r in known]
        bad = [r for r in c["obligationRefs"] if r not in known]
        if bad:
            dangling[c["id"]] = bad
        if good:
            mapped[c["id"]] = good
        else:
            unmapped.append(c["id"])
    return dict(mapped=mapped, unmapped=unmapped, danglingRefs=dangling, outOfScope=out_of_scope,
                profileMismatch=mismatch,
                obligationsWithoutCandidate=sorted(known - {o for refs in mapped.values() for o in refs}))


def map_fsm_candidates(model, registered):
    """Map registered FSM candidates to 09 obligations by explicit ref; candidates with none are `unmapped`, not covered."""
    return map_numeric_candidates(model, registered)


def map_configuration_candidates(model, registered):
    """Map registered configuration candidates to 09 obligations by explicit ref; not_applicable ones are listed apart."""
    return map_numeric_candidates(model, [
        dict(c, explorationState="out_of_scope") if c["explorationState"] == "not_applicable" else c
        for c in registered])


def map_ras_candidates(model, registered):
    """Map registered RAS candidates to 09 obligations by explicit ref.

    `unknown` candidates are listed apart (spec gap, not a missing obligation) but keep their explicit obligation refs;
    not_applicable ones are out of scope.
    """
    unknown = sorted(c["id"] for c in registered if c["explorationState"] == "unknown")
    rest = [dict(c, explorationState="out_of_scope") if c["explorationState"] == "not_applicable" else c
            for c in registered]
    result = map_numeric_candidates(model, rest)
    result["unmapped"] = [cid for cid in result["unmapped"] if cid not in unknown]
    result["unknown"] = unknown
    return result


def map_address_space_candidates(model, registered):
    """Map registered address-space candidates to 09 obligations by explicit ref (unknown/not_applicable kept apart)."""
    return map_ras_candidates(model, registered)


def map_chiplet_candidates(model, registered):
    """Map registered chiplet candidates to 09 obligations by explicit ref; unknown listed apart, out_of_scope not missing."""
    return map_ras_candidates(model, registered)


def map_coherency_candidates(model, registered):
    """Map registered coherency candidates to 09 obligations by explicit ref; out_of_scope listed apart, none inferred."""
    return map_numeric_candidates(model, registered)


def map_csr_candidates(model, registered):
    """Map registered CSR candidates to 09 obligations by explicit ref; not_applicable ones are listed apart as outOfScope."""
    return map_configuration_candidates(model, registered)


def map_performance_candidates(model, registered):
    """Map registered performance candidates to 09 obligations by explicit ref; unknown listed apart, not_applicable as outOfScope.

    Candidates whose 33-35 case registration is not confirmed are kept in `registrationUnknown` alongside their mapping.
    """
    result = map_ras_candidates(model, registered)
    result["registrationUnknown"] = sorted(c["id"] for c in registered if c.get("caseRegistration") == "unknown")
    return result


def map_clock_reset_candidates(model, registered):
    """Map registered clock/reset candidates to 09 obligations by explicit ref; unknown listed apart and never mapped."""
    known = [c for c in registered if c["explorationState"] != "unknown"]
    result = map_ras_candidates(model, known)
    result["unknown"] = sorted(c["id"] for c in registered if c["explorationState"] == "unknown")
    return result


FUNCTIONAL_COVERAGE_SCHEMA = RESOURCE_ROOT / "contracts/schemas/functional-coverage-candidate.schema.json"


def functional_coverage_digest(data):
    """Digest of semantic definitions; optional UI coordinates are layout metadata."""
    bins = [{k: v for k, v in b.items() if k != "coord"} for b in data.get("bins", [])]
    return digest({"definitions": data.get("definitions", []), "bins": bins})


def check_functional_coverage(data):
    """Return error strings for a docs/57 9.1 candidate payload (empty list = consistent)."""
    from jsonschema import Draft202012Validator
    schema = json.loads(FUNCTIONAL_COVERAGE_SCHEMA.read_text(encoding="utf8"))
    errors = [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
              for e in Draft202012Validator(schema).iter_errors(data)]
    if errors:
        return sorted(errors)
    definitions = data.get("definitions", [])
    bins = data.get("bins", [])
    parents, owners = set(), {}
    cross_refs = {ref for d in definitions for ref in d["crossRefs"]}
    for d in definitions:
        aliases = list(dict.fromkeys((d["id"], d["covergroupRef"])))
        for ref in (*aliases, *d["coverpointRefs"], *d["crossRefs"]):
            if ref in owners:
                errors.append(f"ambiguous coverage parentRef {ref}: {owners[ref]} / {d['id']}")
            else:
                owners[ref] = d["id"]
            parents.add(ref)
    seen = set()
    for kind, items in (("definition", definitions), ("bin", bins)):
        for item in items:
            if (kind, item["id"]) in seen:
                errors.append(f"duplicate {kind} id: {item['id']}")
            seen.add((kind, item["id"]))
    coordinates = set()
    for item in bins:
        if item["parentRef"] not in parents:
            errors.append(f"bin {item['id']}: unknown parentRef {item['parentRef']}")
        if "coord" in item:
            if item["parentRef"] not in cross_refs:
                errors.append(f"bin {item['id']}: coord requires a cross parent")
            key = (item["parentRef"], *item["coord"])
            if key in coordinates:
                errors.append(f"bin {item['id']}: duplicate cross coordinate")
            coordinates.add(key)
    bin_ids = {item["id"] for item in bins}
    keys = set()
    for m in data.get("measurements", []):
        if m["binRef"] not in bin_ids:
            errors.append(f"measurement {m['runId']}/{m['binRef']}: unknown binRef")
        key = (m["runId"], m["instanceRef"], m["binRef"])
        if key in keys:
            errors.append(f"duplicate measurement: {'/'.join(key)}")
        keys.add(key)
    return sorted(errors)


def measurement_state(measurement, current_digest=None):
    """Classify one measurement without turning missing data into zero.

    A digest from another definition version is reported as unknown, not reused.
    """
    status = measurement.get("status")
    if current_digest is not None and measurement.get("definitionDigest") != current_digest:
        return {"state": "unknown", "hitCount": None, "reason": "definition_digest_mismatch"}
    if status == "measured":
        count = measurement.get("hitCount")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            return {"state": "unknown", "hitCount": None, "reason": "measured_without_count"}
        return {"state": "hit" if count else "zero_hit", "hitCount": count, "reason": None}
    if status in ("not_collected", "unsupported"):
        return {"state": status, "hitCount": None, "reason": None}
    return {"state": "unknown", "hitCount": None, "reason": "status_unknown"}


_REGION_ONLY = {'branchOutcome': 'branch', 'toggleDirection': 'toggle', 'fsmStateOrTransition': 'fsm'}


def check_code_coverage(doc):
    """Return integrity errors for a schema-valid candidate; never infers or merges."""
    errors = []
    report = doc['report']
    kinds = [d['metricKind'] for d in report['metricDefinitions']]
    if len(set(kinds)) != len(kinds):
        errors.append('duplicate metricDefinitions metricKind')
    regions = {}
    for region in doc['regions']:
        rid = region['id']
        if rid in regions:
            errors.append('duplicate region id ' + rid)
            continue
        regions[rid] = region
        if region['metricKind'] not in kinds:
            errors.append('region %s metricKind %s has no metricDefinition' % (rid, region['metricKind']))
        for field, kind in _REGION_ONLY.items():
            if field in region and region['metricKind'] != kind:
                errors.append('region %s: %s is only valid for %s' % (rid, field, kind))
        for span in region['sourceSpans']:
            if span['endLine'] < span['startLine'] or (
                    span['endLine'] == span['startLine']
                    and span.get('endColumn', 1) < span.get('startColumn', 1)):
                errors.append('region %s has inverted source span' % rid)
    if sorted(report['regionRefs']) != sorted(regions):
        errors.append('regionRefs do not match regions')
    exclusions = {}
    for ex in doc.get('exclusions', []):
        if ex['id'] in exclusions:
            errors.append('duplicate exclusion id ' + ex['id'])
        exclusions[ex['id']] = ex
        if (ex['snapshotId'], ex['profileId']) != (doc['snapshotId'], doc['profileId']):
            errors.append('exclusion %s snapshot/profile differs from the document' % ex['id'])
        if ex['origin'] == 'ai_candidate' and ex['approval'] != 'pending':
            errors.append('exclusion %s: ai_candidate must stay pending' % ex['id'])
    seen = set()
    for m in doc['measurements']:
        ref = m['regionRef']
        if ref not in regions:
            errors.append('measurement references unknown region ' + ref)
        if ref in seen:
            errors.append('duplicate measurement for region ' + ref)
        seen.add(ref)
        status = m['status']
        if (status == 'measured') != ('hitCount' in m):
            errors.append('measurement %s: hitCount is required exactly when status is measured' % ref)
        if (status == 'excluded') != ('exclusionRef' in m):
            errors.append('measurement %s: exclusionRef is required exactly when status is excluded' % ref)
        if 'exclusionRef' in m and m['exclusionRef'] not in exclusions:
            errors.append('measurement %s: exclusionRef %s is not in exclusions' % (ref, m['exclusionRef']))
    return errors


def _cell(numerator, denominator, reason):
    """Numerator/denominator cell; an unknown or zero denominator yields no rate."""
    if denominator == 0:
        return dict(numerator=0, denominator=0, percent=None, state="not_applicable", reason="分母が0のため率なし")
    if denominator is None:
        return dict(numerator=None, denominator=None, percent=None, state="unknown",
                    reason=reason)
    return dict(numerator=numerator, denominator=denominator, percent=coverage_percent(numerator, denominator),
                state="complete" if numerator == denominator else "incomplete", reason=None)


def dashboard(model, run_id=None):
    """Hierarchy table for the Coverage screen; measured coverage stays a separate count."""
    from coverage_drilldown import scope_digest
    data = report(model, run_id=run_id, dashboard_only=True)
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

    count = data["measurementCount"]
    measured_view = dict(count=count, state="measured" if count else "not_measured")
    if count:
        measured_view["items"] = data["preview"]
        measured_view["truncated"] = count > len(data["preview"])
    return dict(
        snapshotId=model.snapshot_id, profileId=model.profile, runId=run_id,
        scopeDigest=scope_digest(model, run_id),
        runs=sorted(r["runId"] for r in model.by_kind["EvidenceRun"]
                    if r.get("lifecycle") != "deprecated" and r["profileId"] == model.profile
                    and getattr(model, "runs", {}).get(r["id"]) == "current" and r["provenance"] != "synthetic"),
        aggregation="適用義務を分母に計画・実装リンク・実行・PASSを独立集計。profile・runは合算しない。DEMO(synthetic)と旧版の証跡は除外。",
        freshness=dict(snapshotId=model.snapshot_id, state="current"),
        ip=dict(id=None, reason="仕様にIP階層の定義がないため未判定"),
        total=cells(data["counts"]),
        rows=[dict(id=rid, scopeDigest=scope_digest(model, run_id, [rid]), **cells(counts))
              for rid, counts in data["requirements"].items()],
        measured=measured_view, executionStates=data["executionStates"])
