"""Code coverage import and merge (docs/58 9.2). Conservative: unknown stays unknown."""
import hashlib
import json

METRICS = ("line", "statement", "branch", "condition", "toggle", "fsm")
MERGE_RULES = ("union", "sum")
HEADER = ("toolId", "toolVersion", "compileDigest", "instrumentationDigest", "sourceDigest")


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def _span_lines(span):
    """Accept candidate-schema spans and native adapter line pairs."""
    if isinstance(span, dict):
        start, end = span.get('startLine'), span.get('endLine')
        if (start == end and type(span.get('startColumn')) is int and
                type(span.get('endColumn')) is int and span['endColumn'] < span['startColumn']):
            return None
    elif isinstance(span, (list, tuple)) and len(span) == 2:
        start, end = span
    else:
        return None
    return (start, end) if type(start) is int and type(end) is int else None


def import_document(doc, source_lengths, *, source_digest, approved_exclusions=()):
    """Import a validated candidate document against independently verified source.

    The caller supplies the current source digest and independently approved
    exclusion IDs. Candidate approval fields alone never establish approval.
    """
    from .coverage_report import check_code_coverage
    errors = check_code_coverage(doc)
    if errors:
        raise ValueError('; '.join(errors))
    header = doc['report']
    measurements = {m['regionRef']: m for m in doc['measurements']}
    approved_ids = set(approved_exclusions)
    approved = {e['id']: e for e in doc.get('exclusions', []) if e['id'] in approved_ids
                and e.get('approval') == 'approved' and e.get('origin') != 'ai_candidate'}
    regions = []
    for region in doc['regions']:
        m = measurements.get(region['id'], {})
        status = m.get('status', 'unmeasured')
        if status == 'excluded':
            ex = approved.get(m.get('exclusionRef'), {}).get('anchor', {})
            spans = [_span_lines(s) for s in region['sourceSpans']]
            if (ex.get('artifactRef') != region['artifactRef'] or not spans or
                    not all(s and ex.get('startLine', 0) <= s[0] <= s[1] <= ex.get('endLine', -1)
                            for s in spans)):
                status = 'unknown'
        regions.append(dict(region, status=status, hitCount=m.get('hitCount') if status == 'measured' else None,
                            measurement=dict(m)))
    lengths = source_lengths if source_digest and source_digest == header['sourceDigest'] else {}
    return import_run(dict(header, snapshotId=doc['snapshotId'], profileId=doc['profileId'], regions=regions), lengths)


def import_run(report, source_lengths=None):
    """Validate one CodeCoverageReport; unresolvable spans keep the tool region as unknown.

    source_lengths maps artifactRef -> line count used to resolve spans (None = cannot resolve).
    """
    if not isinstance(report, dict) or not report.get("runId"):
        raise ValueError("runId is required")
    missing = [k for k in HEADER if not report.get(k)]
    if missing:
        raise ValueError("missing report fields: " + ", ".join(missing))
    lengths = source_lengths or {}
    regions, seen = {}, set()
    for reg in report.get("regions", []):
        kind = reg.get("metricKind")
        if kind not in METRICS:
            raise ValueError(f"unsupported metric kind: {kind!r}")
        key = reg.get("toolRegionKey")
        if not key or (kind, reg.get("instanceRef"), key) in seen:
            raise ValueError(f"region key missing or duplicated: {key!r}")
        seen.add((kind, reg.get("instanceRef"), key))
        hit = reg.get("hitCount")
        if hit is not None and (not isinstance(hit, int) or isinstance(hit, bool) or hit < 0):
            raise ValueError(f"invalid hitCount for {key}")
        spans = reg.get("sourceSpans") or []
        limit = lengths.get(reg.get("artifactRef"))
        bounds = [_span_lines(s) for s in spans]
        resolved = bool(bounds) and type(limit) is int and all(
            b is not None and 1 <= b[0] <= b[1] <= limit for b in bounds)
        status = reg.get("status")
        if status is None:
            status = "unmeasured" if hit is None else "measured"
        decided = status in ("measured", "unmeasured", "excluded", "unreachable") and not (
            status == "measured" and hit is None)
        if status == "unmeasured":
            hit = None
        regions[(kind, reg.get("instanceRef"), key)] = dict(
            reg, hitCount=hit, status="unknown" if not (resolved and decided) else status,
            spanResolved=resolved, toolStatus=status)
    run = {k: report[k] for k in HEADER}
    run.update(runId=report["runId"], regions=regions, snapshotId=report.get("snapshotId"),
               profileId=report.get("profileId"), provenance=report.get("provenance"),
               metricDefinitions=report.get("metricDefinitions"),
               runStatus=report.get("status"),
               contentDigest=_digest([{k: v for k, v in report.items() if k not in ("runId", "regions")},
                                      sorted((str(k), v) for k, v in regions.items())]))
    return run


def _universe(run):
    return frozenset(regions_key for regions_key in run["regions"])


def check_compatible(a, b, proof=None):
    """Return a list of reasons the two runs cannot merge; empty means compatible."""
    reasons = [f"{k} differs" for k in HEADER if a[k] != b[k] and k != "toolVersion"]
    if a["toolVersion"] != b["toolVersion"]:
        if not (proof and proof.get("adapterId") and proof.get("toolVersionsCompatible")):
            reasons.append("toolVersion differs")
    for k in ("snapshotId", "profileId"):
        if not a.get(k) or not b.get(k):
            reasons.append(f"{k} missing")
        elif a.get(k) != b.get(k):
            reasons.append(f"{k} differs")
    if a.get("metricDefinitions") is None or b.get("metricDefinitions") is None:
        reasons.append("metricDefinitions missing")
    elif a["metricDefinitions"] != b["metricDefinitions"]:
        reasons.append("metricDefinitions differ")
    if _universe(a) != _universe(b):
        proven = bool(proof and proof.get("adapterId") and proof.get("compatibleRuns")
                      and {a["runId"], b["runId"]} <= set(proof["compatibleRuns"]))
        if not proven:
            reasons.append("metric universe differs")
    # Equal tool keys alone do not establish equal source locations or outcomes.
    identity_fields = ("artifactRef", "sourceSpans", "branchOutcome", "toggleDirection",
                       "fsmStateOrTransition", "toolAttributes")
    for key in _universe(a) & _universe(b):
        left, right = a["regions"][key], b["regions"][key]
        fields = identity_fields if left["spanResolved"] and right["spanResolved"] else tuple(
            k for k in identity_fields if k != "sourceSpans")
        if any(left.get(k) != right.get(k) for k in fields):
            reasons.append("region definition differs: " + str(key))
    return reasons


def merge(runs, rule=None, proof=None):
    """Merge runs of one tool by its own rule ('union' or 'sum'); refuse otherwise.

    rule must be supplied by the tool adapter; it is never guessed.
    """
    if rule not in MERGE_RULES:
        return dict(merged=False, reasons=["tool merge rule is not specified"], regions={}, runIds=[])
    unique, identities = [], {}
    duplicates, not_evidence = [], []
    for run in runs:
        if run.get("provenance") == "demo" or run.get("runStatus") == "not_run":
            not_evidence.append(run["runId"])
            continue
        rid, digest = run["runId"], run["contentDigest"]
        if rid in identities:
            if identities[rid] != digest:
                return dict(merged=False, reasons=["conflicting content for runId " + rid], regions={},
                            runIds=list(identities), duplicates=duplicates, notEvidence=not_evidence)
            duplicates.append(rid)
            continue
        identities[rid] = digest
        unique.append(run)
    if not unique:
        return dict(merged=False, reasons=["no runs"], regions={}, runIds=[], duplicates=duplicates,
                    notEvidence=not_evidence)
    for other in unique[1:]:
        reasons = check_compatible(unique[0], other, proof)
        if reasons:
            return dict(merged=False, reasons=reasons, regions={}, runIds=[r["runId"] for r in unique],
                        duplicates=duplicates, notEvidence=not_evidence)
    out = {}
    all_keys = dict.fromkeys(k for r in unique for k in r["regions"])
    for key in all_keys:
        rows = [r["regions"][key] for r in unique if key in r["regions"]]
        if len(rows) != len(unique) or any(r["status"] in ("unknown", "unreachable") for r in rows):
            out[key] = dict(rows[0], status="unknown", hitCount=None)
            continue
        statuses = {r["status"] for r in rows}
        if statuses == {"excluded"}:
            out[key] = dict(rows[0], status="excluded", hitCount=None)
            continue
        if "excluded" in statuses:
            out[key] = dict(rows[0], status="unknown", hitCount=None)
            continue
        if "unmeasured" in statuses:
            known_hits = [r["hitCount"] for r in rows if r["status"] == "measured" and r["hitCount"] is not None]
            if rule == "union" and any(h > 0 for h in known_hits):
                out[key] = dict(rows[0], status="measured", hitCount=None, covered=True)
            else:
                out[key] = dict(rows[0], status="unmeasured", hitCount=None, knownHitLowerBound=sum(known_hits))
            continue
        hits = [r["hitCount"] for r in rows if r["hitCount"] is not None]
        if not hits:
            out[key] = dict(rows[0], status="unmeasured", hitCount=None)
        elif rule == "sum":
            out[key] = dict(rows[0], status="measured", hitCount=sum(hits))
        else:
            out[key] = dict(rows[0], status="measured", hitCount=None, covered=any(h > 0 for h in hits))
    return dict(merged=True, reasons=[], regions=out, runIds=[r["runId"] for r in unique],
                duplicates=duplicates, notEvidence=not_evidence, toolId=unique[0]["toolId"])


def regions_for_source_line(run, artifact_ref, line):
    """Reverse lookup: resolved regions of one run whose span covers the source line."""
    return [dict(r, runId=run["runId"]) for r in run["regions"].values()
            if r["spanResolved"] and r.get("artifactRef") == artifact_ref
            and any((b := _span_lines(s)) is not None and b[0] <= line <= b[1]
                    for s in r["sourceSpans"])]


def _is_covered(reg):
    return reg["covered"] if "covered" in reg else reg["hitCount"] > 0


def summarize(regions):
    """Per-metric counts only; metrics are never averaged or combined."""
    out = {}
    for (kind, _inst, _key), reg in regions.items():
        row = out.setdefault(kind, dict(covered=0, uncovered=0, unmeasured=0, unknown=0, excluded=0))
        if reg["status"] in ("unknown", "unreachable"):
            row["unknown"] += 1
        elif reg["status"] == "excluded":
            row["excluded"] += 1
        elif reg["status"] == "unmeasured":
            row["unmeasured"] += 1
        elif _is_covered(reg):
            row["covered"] += 1
        else:
            row["uncovered"] += 1
    for row in out.values():
        total = row["covered"] + row["uncovered"]
        row["complete"] = not (row["unknown"] or row["unmeasured"])
        row["percent"] = round(100 * row["covered"] / total, 2) if total and row["complete"] else None
    return out


def compare_tools(runs, rules=None, proofs=None):
    """One column per tool; results of different tools are never merged."""
    rules, proofs = rules or {}, proofs or {}
    columns = {}
    for run in runs:
        columns.setdefault(run["toolId"], []).append(run)
    return {tool: _column(group, rules.get(tool), proofs.get(tool)) for tool, group in sorted(columns.items())}


def _column(group, rule, proof):
    if len(group) == 1:
        if group[0].get("provenance") == "demo" or group[0].get("runStatus") == "not_run":
            return dict(merged=False, reasons=["not execution evidence"], summary={}, runIds=[])
        return dict(merged=True, reasons=[], summary=summarize(group[0]["regions"]), runIds=[group[0]["runId"]])
    result = merge(group, rule, proof)
    result["summary"] = summarize(result["regions"]) if result["merged"] else {}
    return {k: v for k, v in result.items() if k != "regions"}


# --- Shortfall judgement (docs/58 9.3) ---
# Each metric is evaluated independently; no cross-metric averaging and no
# inference of specification-obligation satisfaction.
STATES = ("covered", "hit0", "unmeasured", "unreachable_candidate", "excluded", "unknown")


def _classify(measurements, exclusions):
    """Return (state, reason) for one region."""
    if len(measurements) > 1 and len({repr(sorted(m.items())) for m in measurements}) > 1:
        return "unknown", "conflicting measurements"
    m = measurements[0] if measurements else None
    if m is None:
        return "unmeasured", "no measurement"
    status, hits = m.get("status"), m.get("hitCount")
    if status in ("excluded", "unreachable"):
        ex = exclusions.get(m.get("exclusionRef"))
        if not ex:
            return "unknown", f"{status} without exclusion record"
        if status == "unreachable" and not (ex.get("formalEvidenceRef") or ex.get("humanRationale")):
            return "unknown", "unreachable needs formal evidence or human rationale"
        if ex.get("approval") != "approved":
            if status == "unreachable":
                return "unreachable_candidate", "candidate pending approval"
            return "unknown", "exclusion not approved"
        if hits:
            return "unknown", "excluded region has hits"
        return "excluded", "approved exclusion"
    if status == "unmeasured":
        return "unmeasured", "not measured"
    if status != "measured":
        return "unknown", f"status {status!r} is not decided"
    if not isinstance(hits, int) or isinstance(hits, bool) or hits < 0:
        return "unknown", "invalid hitCount"
    return ("covered", "") if hits > 0 else ("hit0", "measured zero")


def evaluate(regions, measurements=(), exclusions=()):
    """regions: SourceRegion dicts; measurements: RegionMeasurement dicts."""
    by_region, excl = {}, {e["id"]: e for e in exclusions}
    for m in measurements:
        by_region.setdefault(m["regionRef"], []).append(m)
    seen, metrics = set(), {k: {s: 0 for s in STATES} for k in METRICS}
    details, unsupported = [], []
    for r in regions:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        kind = r.get("metricKind")
        measured = by_region.get(r["id"], [])
        if r.get("toolAttributes") or any(m.get("toolAttributes") for m in measured):
            state, reason = "unknown", "unsupported tool attributes kept verbatim"
        else:
            state, reason = _classify(measured, excl)
        if kind not in metrics:
            unsupported.append(r["id"])
            state, reason = "unknown", f"unsupported metricKind {kind!r}"
        else:
            metrics[kind][state] += 1
        details.append(dict(regionRef=r["id"], metricKind=kind, state=state, reason=reason))
    out = {}
    for kind, c in metrics.items():
        total = sum(c.values())
        denom = total - c["excluded"]
        short = total - c["covered"] - c["excluded"]
        out[kind] = dict(counts=c, total=total, shortfall=short,
                         status="not_evaluated" if not total else "shortfall" if short else "complete",
                         percent=round(100 * c["covered"] / denom, 2)
                         if denom and not any(c[s] for s in ("unmeasured", "unknown", "unreachable_candidate")) else None)
    return dict(metrics=out, regions=details, unsupportedRegions=unsupported,
                specObligationSatisfaction="unknown")
