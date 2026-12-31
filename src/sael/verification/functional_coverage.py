"""Functional coverage bin aggregation (docs/57 section 9.2) and
bin -> obligation mapping rules (docs/57 section 9.3).

Aggregation is pure and conservative: the normal-bin denominator is fixed by
the definition, unmeasured bins never count as 0 hit, and a final rate is
withheld while any normal bin is unmeasured. Tool-specific weight/goal/merge
data is kept raw.

Mapping: a bin hit only observes a stimulus condition; it never proves
expected-value correctness. Links count only when approved for the same profile
and definition digest. Unobserved is never unreachable. Missing required
combinations are plan-gap candidates, not confirmed gaps. Insufficient grounds
yield "unknown".
"""

from bisect import bisect_left

KINDS = {"normal", "ignore", "illegal"}
NON_EVIDENCE = {"demo", "synthetic", "not_run", "not_implemented"}


def _scope_mismatch(measurement, profile, snapshot_id=None):
    for key in ("profileId", "profile"):
        if key in measurement and measurement[key] != profile:
            return "profile_mismatch"
    if snapshot_id is not None and "snapshotId" in measurement and measurement["snapshotId"] != snapshot_id:
        return "snapshot_mismatch"
    return None


def _non_evidence(measurement):
    return (measurement.get("demo") is True or any(
        isinstance(measurement.get(key), str) and measurement[key].strip().lower() in NON_EVIDENCE
        for key in ("status", "provenance")))


def _classify(bin_def, items):
    """Return (state, hit) where state is covered/uncovered/unmeasured."""
    if len(items) > 1:
        return "unmeasured", "conflicting_measurements"
    if not items:
        return "unmeasured", "missing"
    item = items[0]
    status = item.get("status")
    if _non_evidence(item):
        return "unmeasured", status if status in ("not_run", "not_implemented") else "demo"
    if status == "not_run":
        return "unmeasured", "not_run"
    if status != "measured":
        return "unmeasured", status if status in {"not_collected", "unsupported", "unknown"} else "unknown"
    hit = item.get("hitCount")
    if isinstance(hit, bool) or not isinstance(hit, int) or hit < 0:
        return "unmeasured", "invalid_hit_count"
    return ("measured", hit)


def aggregate(bins, measurements, *, definition_digest, instance_ref, profile, tool_reported=None, snapshot_id=None):
    """Aggregate one (definition digest, instance, profile) scope.

    bins: BinDefinition dicts; cross bins are used as given (parentRef = cross id),
    nothing is generated or excluded here. measurements: CoverageMeasurement dicts.
    """
    bins = list(bins)
    if not all(isinstance(v, str) and v for v in (definition_digest, instance_ref, profile)):
        raise ValueError("definition digest, instance and profile are required")
    if len({b["id"] for b in bins}) != len(bins):
        raise ValueError("duplicate bin definition")
    by_bin, rejected = {}, []
    for m in measurements:
        mismatch = _scope_mismatch(m, profile, snapshot_id)
        if mismatch:
            rejected.append({"binRef": m.get("binRef"), "runId": m.get("runId"), "reason": mismatch})
        elif m.get("definitionDigest") != definition_digest or m.get("instanceRef") != instance_ref:
            rejected.append({"binRef": m.get("binRef"), "runId": m.get("runId"), "reason": "scope_mismatch"})
        else:
            by_bin.setdefault(m.get("binRef"), []).append(m)
    known = {b["id"] for b in bins}
    runs = {m.get("runId") for ref, items in by_bin.items() if ref in known for m in items}
    rejected += [{"binRef": ref, "runId": m.get("runId"), "reason": "undefined_bin"}
                 for ref, items in by_bin.items() if ref not in known for m in items]

    rows, normal, unclassified = [], [], []
    ignore, illegal = [], []
    for b in bins:
        kind = b.get("kind")
        state, detail = _classify(b, by_bin.get(b["id"], []))
        if len(runs) > 1 and state == "measured":
            state, detail = "unmeasured", "multiple_runs_not_merged"
        row = {"binRef": b["id"], "parentRef": b.get("parentRef"), "kind": kind, "weight": b.get("weight"),
               "atLeast": b.get("atLeast"), "state": state}
        if state == "measured":
            row["hitCount"] = detail
            at_least = b.get("atLeast")
            if kind == "normal":
                if isinstance(at_least, bool) or not isinstance(at_least, int) or at_least < 1:
                    row["state"] = "unmeasured"
                    row["reason"] = "atLeast_undefined"
                else:
                    row["state"] = "covered" if detail >= at_least else "zero_hit" if detail == 0 else "below_goal"
        else:
            row["hitCount"] = None
            row["reason"] = detail
        rows.append(row)
        if kind == "normal":
            normal.append(row)
        elif kind == "ignore":
            ignore.append(row)
        elif kind == "illegal":
            illegal.append(row)
        else:
            unclassified.append(b["id"])

    covered = sum(r["state"] == "covered" for r in normal)
    unmeasured = [r["binRef"] for r in normal if r["state"] == "unmeasured"]
    total = len(normal)
    complete = not unmeasured and not unclassified
    result = {
        "scope": {"definitionDigest": definition_digest, "instanceRef": instance_ref, "profile": profile},
        "normal": {"denominator": total, "knownCovered": covered, "unmeasured": len(unmeasured),
                   "unmeasuredBins": unmeasured,
                   "simpleBinRate": (round(100 * covered / total, 2) if total else None) if complete else None,
                   "rateStatus": "final" if complete and total else "undetermined"},
        "ignore": {"count": len(ignore), "excludedFromDenominator": True},
        "illegal": {"count": len(illegal), "excludedFromDenominator": True,
                    "hits": [{"binRef": r["binRef"], "hitCount": r["hitCount"]}
                             for r in illegal if r["state"] == "measured" and r["hitCount"] > 0],
                    "unmeasured": [r["binRef"] for r in illegal if r["state"] == "unmeasured"]},
        "unclassifiedBins": unclassified,
        "rejectedMeasurements": rejected,
        "bins": rows,
        "toolReported": tool_reported,
    }
    if snapshot_id is not None:
        result["scope"]["snapshotId"] = snapshot_id
    return result


def merge(*results):
    """Compatibility gate for merging aggregate() results.

    Scope (definition digest, instance, profile) must match, else ValueError.
    The merge rule (hit summing, weight, goal) is not specified, so no merged
    rate or hit count is computed: inputs are kept raw and the merged rate is unknown.
    """
    if len(results) < 2:
        raise ValueError("merge needs at least two results")
    scope = results[0]["scope"]
    for r in results[1:]:
        if r["scope"] != scope:
            raise ValueError("incompatible scope: definitionDigest/instanceRef/profile must match")
    return {"scope": dict(scope), "inputs": list(results),
            "mergedRate": None, "rateStatus": "unknown", "reason": "merge_rule_unspecified"}


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool)


def observation(bin_def, measurement):
    """Observation of one bin; never returns 'unreachable'."""
    if bin_def is None:
        return "undefined"
    if bin_def.get("kind", "normal") != "normal":
        return "excluded"
    if measurement is None:
        return "unmeasured"
    if _non_evidence(measurement):
        return "unknown"
    status = measurement.get("status")
    if status in {"not_collected", "unsupported"}:
        return status
    if status != "measured":
        return "unknown"
    hits = measurement.get("hitCount")
    at_least = bin_def.get("atLeast", 1)
    if not _is_count(hits) or hits < 0 or not _is_count(at_least) or at_least < 1:
        return "unknown"
    return "hit" if hits >= at_least else "zero" if hits == 0 else "below_goal"


def link_state(link, review, *, profile, definition_digest, snapshot_id=None):
    """'approved' only for a review matching the selected scope."""
    if review is None or review.get("decision") != "approved":
        return "unapproved"
    if link.get("profileId") != profile or link.get("definitionDigest") != definition_digest:
        return "stale"
    if (review.get("profileId") != profile
        or review.get("definitionDigest") != definition_digest
        or review.get("linkId") != link["id"]):
        return "stale"
    snapshots = [item["snapshotId"] for item in (link, review) if "snapshotId" in item]
    if ((snapshot_id is not None and any(s != snapshot_id for s in snapshots))
            or len(snapshots) == 2 and snapshots[0] != snapshots[1]):
        return "stale"
    return "approved"


def map_obligations(links, bins, measurements, reviews, *, profile, definition_digest, snapshot_id=None):
    """Per-obligation result. 'stimulusObserved' is never a verification verdict."""
    bins_by_id = {b["id"]: b for b in bins}
    eligible = [m for m in measurements if m.get("definitionDigest") == definition_digest
                and not _scope_mismatch(m, profile, snapshot_id)]
    scopes = {(m.get("runId"), m.get("instanceRef")) for m in eligible}
    by_bin = {}
    for m in eligible:
        by_bin.setdefault(m["binRef"], []).append(m)
    # A caller must select a single run and instance before mapping evidence.
    meas = {key: values[0] for key, values in by_bin.items() if len(values) == 1} if len(scopes) <= 1 else {}
    out = {}
    for link in links:
        state = link_state(link, reviews.get(link["id"]), profile=profile,
                           definition_digest=definition_digest, snapshot_id=snapshot_id)
        obs = observation(bins_by_id.get(link["binRef"]), meas.get(link["binRef"]))
        row = out.setdefault(link["obligationId"], dict(
            obligationId=link["obligationId"], bins=[], stimulusObserved="unknown",
            verified=False, expectedValueEvidence="not_established"))
        row["bins"].append(dict(binRef=link["binRef"], linkState=state, observation=obs))
    for row in out.values():
        counted = [b["observation"] for b in row["bins"] if b["linkState"] == "approved"]
        if counted and all(o in ("hit", "below_goal") for o in counted):
            row["stimulusObserved"] = "observed"
        elif counted and all(o == "zero" for o in counted):
            row["stimulusObserved"] = "unobserved"
        else:
            row["stimulusObserved"] = "unknown"
    return out


def checkpoint_status(coverage_result, *, expectation_verified=False):
    """Coverage -> checkpoint gate: coverage alone never yields 'pass'.

    The rule for combining coverage with expected-value evidence is not
    specified, so even with expectation_verified=True this returns 'unknown'.
    """
    if expectation_verified is not True:
        return "not_verified"
    return "unknown"


def navigate(start_id, links, *, snapshot_id, profile):
    """Return explicit adjacent evidence references in the selected snapshot/profile.

    This read helper never infers links from names or traverses another revision.
    Links contain fromId, toId, snapshotId and profileId.
    """
    if not snapshot_id or not profile:
        raise ValueError("snapshot and profile are required")
    neighbors = set()
    for link in links:
        if link.get("snapshotId") != snapshot_id or link.get("profileId") != profile:
            continue
        source, target = link.get("fromId"), link.get("toId")
        if not source or not target:
            continue
        if source == start_id:
            neighbors.add(target)
        if target == start_id:
            neighbors.add(source)
    return sorted(neighbors)


def plan_gap_candidates(required, definition_bin_ids):
    """Required combinations absent from the covergroup -> candidates (not confirmed).

    definition_bin_ids=None means the definition is unavailable -> unknown.
    """
    out = []
    for req in required:
        if definition_bin_ids is None:
            state = "unknown"
        elif req["binId"] in definition_bin_ids:
            continue
        else:
            state = "plan_gap_candidate"
        out.append(dict(obligationId=req["obligationId"], binId=req["binId"], state=state,
                        approved=False))
    return out


# Draft read model for functional coverage GUI data (docs/57 9.1, 9.2, 9.4).
# Operates on plain dicts so no formal schema is implied; formal types and
# adapters still need contract review. Missing evidence is reported as unknown.
MAX_WINDOW = 200


class CoverageError(ValueError):
    pass


def _select_run(measurements, run_id):
    runs = sorted({m["runId"] for m in measurements})
    if run_id is None and len(runs) > 1:
        raise CoverageError("multiple runs: select one explicitly; runs are not merged")
    if run_id is not None and run_id not in runs:
        raise CoverageError("unknown run")
    return run_id or (runs[0] if runs else None)


def _bin_state(bin_def, meas):
    if meas is None:
        return "not_collected"
    if _non_evidence(meas):
        return "unknown"
    status = meas.get("status")
    if status == "measured":
        hits = meas.get("hitCount")
        at_least = bin_def.get("atLeast", 1)
        if not _is_count(hits) or hits < 0 or not _is_count(at_least) or at_least < 1:
            return "unknown"
        if hits == 0:
            return "zero"
        return "hit" if hits >= at_least else "below_goal"
    return status if status in ("not_collected", "unsupported") else "unknown"


class CoverageView:
    def __init__(self, definitions, bins, measurements, *, snapshot_id, profile, run_id=None):
        definitions, bins, measurements = list(definitions), list(bins), list(measurements)
        self.snapshot_id, self.profile = snapshot_id, profile
        self.defs = {d["id"]: d for d in definitions}
        self.bins = {b["id"]: b for b in bins}
        if len(self.defs) != len(definitions) or len(self.bins) != len(bins):
            raise CoverageError("duplicate definition or bin id")
        self.parents = {}
        for d in definitions:
            aliases = dict.fromkeys((d["id"], d.get("covergroupRef", d["id"])))
            for parent in (*aliases, *d.get("coverpointRefs", []), *d.get("crossRefs", [])):
                if parent in self.parents:
                    raise CoverageError("ambiguous coverage parent")
                self.parents[parent] = d
        for b in bins:
            if self._group(b["parentRef"]) is None:
                raise CoverageError("bin %s has unknown parent" % b["id"])
        self.crosses = {ref for d in definitions for ref in d.get("crossRefs", [])}
        self.by_parent = {}
        for b in bins:
            self.by_parent.setdefault(b["parentRef"], []).append(b)
        self.cross_rows = {}
        self.unplaced_cross_bins = {}
        self.cross_dimensions = {}
        for cross in self.crosses:
            cells = self.by_parent.get(cross, [])
            placed = [b for b in cells if "coord" in b]
            if any(not isinstance(b["coord"], (list, tuple)) or len(b["coord"]) != 2
                   or any(not _is_count(v) or v < 0 for v in b["coord"]) for b in placed):
                raise CoverageError("cross bin without valid 2-D coord")
            if len({tuple(b["coord"]) for b in placed}) != len(placed):
                raise CoverageError("multiple bins occupy the same cross coordinate")
            self.unplaced_cross_bins[cross] = len(cells) - len(placed)
            self.cross_rows[cross] = sorted(placed, key=lambda b: (b["coord"][0], b["coord"][1], b["id"]))
            self.cross_dimensions[cross] = (max((b["coord"][0] + 1 for b in placed), default=0),
                                             max((b["coord"][1] + 1 for b in placed), default=0))
        self.rejected, self.meas = [], {}
        eligible = []
        for m in measurements:
            b = self.bins.get(m["binRef"])
            group = self._group(b["parentRef"]) if b else None
            mismatch = _scope_mismatch(m, profile, snapshot_id)
            if mismatch:
                self.rejected.append(dict(binRef=m["binRef"], reason=mismatch))
            elif group is None:
                self.rejected.append(dict(binRef=m["binRef"], reason="undefined_bin"))
            elif m.get("definitionDigest") != group.get("digest"):
                self.rejected.append(dict(binRef=m["binRef"], reason="definition_digest_mismatch"))
            else:
                eligible.append(m)
        self.run_id = _select_run(eligible, run_id)
        for m in eligible:
            if m["runId"] != self.run_id:
                continue
            if (m["binRef"], m["instanceRef"]) in self.meas:
                raise CoverageError("duplicate measurement for bin/instance")
            else:
                self.meas[(m["binRef"], m["instanceRef"])] = m

    def _group(self, parent):
        return self.parents.get(parent)

    def _parents(self, group_id):
        if group_id not in self.defs:
            raise CoverageError("unknown covergroup")
        d = self.defs[group_id]
        return {group_id, d.get("covergroupRef", group_id), *d.get("coverpointRefs", []), *d.get("crossRefs", [])}

    def instances(self, group_id):
        names = {i for (b, i) in self.meas if self._group(self.bins[b]["parentRef"])["id"] == group_id}
        return sorted(names | set(self.defs[group_id].get("instances", [])))

    def covergroups(self):
        return [dict(id=d["id"], covergroupRef=d.get("covergroupRef", d["id"]), digest=d.get("digest"), instances=self.instances(d["id"]),
                     sampleEvent=d.get("sampleEvent"), iffRef=d.get("iffRef"),
                     crossRefs=list(d.get("crossRefs", [])))
                for d in sorted(self.defs.values(), key=lambda d: d["id"])]

    def _row(self, b, instance):
        m = self.meas.get((b["id"], instance))
        hit = m.get("hitCount") if m and m.get("status") == "measured" and not _non_evidence(m) else None
        if not _is_count(hit) or hit < 0:
            hit = None
        return dict(binId=b["id"], parentRef=b["parentRef"], kind=b["kind"], rangeSpec=b.get("rangeSpec"),
                    atLeast=b.get("atLeast", 1), weight=b.get("weight"), instanceRef=instance,
                    hitCount=hit, state=_bin_state(b, m), runId=self.run_id if m else None)

    def _rows(self, group_id, instance):
        parents = self._parents(group_id)
        return [self._row(b, instance) for b in sorted(self.bins.values(), key=lambda b: b["id"])
                if b["parentRef"] in parents]

    def bin_table(self, group_id, instance, start=0, size=100):
        if not 1 <= size <= MAX_WINDOW or start < 0:
            raise CoverageError("invalid window")
        parents = self._parents(group_id)
        bins = sorted((b for b in self.bins.values() if b["parentRef"] in parents), key=lambda b: b["id"])
        return dict(total=len(bins), start=start, items=[self._row(b, instance) for b in bins[start:start + size]])

    def denominator(self, group_id, instance):
        """Normal-bin denominator; ignore/illegal bins are listed separately."""
        rows = self._rows(group_id, instance)
        normal = [r for r in rows if r["kind"] == "normal"]
        excluded = [dict(binId=r["binId"], kind=r["kind"], hitCount=r["hitCount"]) for r in rows if r["kind"] != "normal"]
        covered = sum(r["state"] == "hit" for r in normal)
        unmeasured = sum(r["state"] in ("not_collected", "unsupported", "unknown") for r in normal)
        total = len(normal)
        return dict(snapshotId=self.snapshot_id, profileId=self.profile, runId=self.run_id,
                    denominator=total, knownCovered=covered, unmeasured=unmeasured,
                    zero=sum(r["state"] == "zero" for r in normal),
                    belowGoal=sum(r["state"] == "below_goal" for r in normal),
                    percent=round(100 * covered / total, 2) if total and not unmeasured else None,
                    excluded=excluded,
                    illegalHits=[e["binId"] for e in excluded if e["kind"] == "illegal" and e["hitCount"]])

    def cross_matrix(self, cross_id, instance, row_start=0, row_size=50, col_start=0, col_size=50):
        """Sparse window: only bins that exist in the cross definition get cells."""
        if not (1 <= row_size <= MAX_WINDOW and 1 <= col_size <= MAX_WINDOW and row_start >= 0 and col_start >= 0):
            raise CoverageError("invalid window")
        if cross_id not in self.crosses:
            raise CoverageError("unknown cross")
        cells = self.cross_rows[cross_id]
        coord = lambda b: tuple(b["coord"])
        out = []
        for row in range(row_start, row_start + row_size):
            lo = bisect_left(cells, (row, col_start), key=coord)
            hi = bisect_left(cells, (row, col_start + col_size), key=coord)
            out.extend(dict(row=row, col=b["coord"][1], **self._row(b, instance)) for b in cells[lo:hi])
        rows, cols = self.cross_dimensions[cross_id]
        return dict(crossId=cross_id, instanceRef=instance, cells=sorted(out, key=lambda c: (c["row"], c["col"])),
                    totalCells=len(cells), unplacedBins=self.unplaced_cross_bins[cross_id], rowStart=row_start, colStart=col_start,
                    rowCount=rows, colCount=cols)

    def cell_detail(self, bin_id, instance):
        b = self.bins.get(bin_id)
        if b is None:
            raise CoverageError("unknown bin")
        group = self._group(b["parentRef"])
        return dict(self._row(b, instance), sampleEvent=group.get("sampleEvent"), iffRef=group.get("iffRef"),
                    transitionSpec=b.get("transitionSpec"), wildcard=b.get("wildcard"),
                    sourceAnchors=b.get("sourceAnchors", []), definitionAnchors=group.get("sourceAnchors", []),
                    toolMetricRefs=(self.meas.get((bin_id, instance)) or {}).get("toolMetricRefs", []),
                    snapshotId=self.snapshot_id, profileId=self.profile,
                    sourceMissing=not b.get("sourceAnchors"))
