"""Draft read model for functional coverage GUI data (docs/57 9.1, 9.2, 9.4).

Operates on plain dicts so no formal schema is implied; formal types and
adapters still need contract review. Missing evidence is reported as unknown.
"""
MAX_WINDOW = 200


class CoverageError(ValueError):
    pass


def _select_run(measurements, run_id):
    runs = sorted({m["runId"] for m in measurements})
    if run_id is None and len(runs) > 1:
        raise CoverageError("multiple runs: select one explicitly; runs are not merged")
    if run_id is not None and runs and run_id not in runs:
        raise CoverageError("unknown run")
    return run_id or (runs[0] if runs else None)


def _bin_state(bin_def, meas):
    if meas is None:
        return "not_collected"
    status = meas.get("status")
    if status == "measured":
        hits = meas.get("hitCount")
        if not isinstance(hits, int) or hits < 0:
            return "unknown"
        if hits == 0:
            return "zero"
        return "hit" if hits >= bin_def.get("atLeast", 1) else "below_goal"
    return status if status in ("not_collected", "unsupported") else "unknown"


class CoverageView:
    def __init__(self, definitions, bins, measurements, *, snapshot_id, profile, run_id=None):
        definitions, bins, measurements = list(definitions), list(bins), list(measurements)
        self.snapshot_id, self.profile = snapshot_id, profile
        self.defs = {d["id"]: d for d in definitions}
        self.bins = {b["id"]: b for b in bins}
        for b in bins:
            if self._group(b["parentRef"]) is None:
                raise CoverageError("bin %s has unknown parent" % b["id"])
        self.run_id = _select_run(measurements, run_id)
        self.rejected, self.meas = [], {}
        for m in measurements:
            if m["runId"] != self.run_id:
                continue
            b = self.bins.get(m["binRef"])
            group = self._group(b["parentRef"]) if b else None
            if group is None:
                self.rejected.append(dict(binRef=m["binRef"], reason="undefined_bin"))
            elif m.get("definitionDigest") != group.get("digest"):
                self.rejected.append(dict(binRef=m["binRef"], reason="definition_digest_mismatch"))
            elif (m["binRef"], m["instanceRef"]) in self.meas:
                raise CoverageError("duplicate measurement for bin/instance")
            else:
                self.meas[(m["binRef"], m["instanceRef"])] = m

    def _group(self, parent):
        for d in self.defs.values():
            if parent == d["id"] or parent in d.get("coverpointRefs", []) or parent in d.get("crossRefs", []):
                return d
        return None

    def _parents(self, group_id):
        if group_id not in self.defs:
            raise CoverageError("unknown covergroup")
        d = self.defs[group_id]
        return {group_id, *d.get("coverpointRefs", []), *d.get("crossRefs", [])}

    def instances(self, group_id):
        names = {i for (b, i) in self.meas if self._group(self.bins[b]["parentRef"])["id"] == group_id}
        return sorted(names | set(self.defs[group_id].get("instances", [])))

    def covergroups(self):
        return [dict(id=d["id"], digest=d.get("digest"), instances=self.instances(d["id"]),
                     sampleEvent=d.get("sampleEvent"), iffRef=d.get("iffRef"))
                for d in sorted(self.defs.values(), key=lambda d: d["id"])]

    def _row(self, b, instance):
        m = self.meas.get((b["id"], instance))
        hit = m.get("hitCount") if m and m.get("status") == "measured" else None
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
        rows = self._rows(group_id, instance)
        return dict(total=len(rows), start=start, items=rows[start:start + size])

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
        if self._group(cross_id) is None:
            raise CoverageError("unknown cross")
        cells = [b for b in self.bins.values() if b["parentRef"] == cross_id]
        if any(len(b.get("coord", ())) != 2 for b in cells):
            raise CoverageError("cross bin without 2-D coord")
        out = [dict(row=b["coord"][0], col=b["coord"][1], **self._row(b, instance)) for b in cells
               if row_start <= b["coord"][0] < row_start + row_size and col_start <= b["coord"][1] < col_start + col_size]
        return dict(crossId=cross_id, instanceRef=instance, cells=sorted(out, key=lambda c: (c["row"], c["col"])),
                    totalCells=len(cells), rowStart=row_start, colStart=col_start)

    def cell_detail(self, bin_id, instance):
        b = self.bins.get(bin_id)
        if b is None:
            raise CoverageError("unknown bin")
        group = self._group(b["parentRef"])
        return dict(self._row(b, instance), sampleEvent=group.get("sampleEvent"), iffRef=group.get("iffRef"),
                    sourceAnchors=b.get("sourceAnchors", []), snapshotId=self.snapshot_id, profileId=self.profile,
                    sourceMissing=not b.get("sourceAnchors"))
