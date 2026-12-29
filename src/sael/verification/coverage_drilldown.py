"""Coverage dashboard operations: scope digest, metric drill-down, scoped CSV."""
import csv
import hashlib
import io
import json
import zlib
from array import array
from collections import OrderedDict

from coverage_report import report

METRICS = ("applicability", "plan", "implementation", "evaluated", "passed")


def scope_digest(model, run_id=None, requirement_ids=None):
    scope = dict(snapshotId=model.snapshot_id, profileId=model.profile, runId=run_id,
                 requirementIds=None if requirement_ids is None else sorted(requirement_ids))
    return hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()


def _checkpoint_index(model):
    refs = {}
    for pattern in model.by_kind["VerificationPattern"]:
        if model.profile not in pattern["profiles"] or pattern.get("lifecycle") == "deprecated":
            continue
        for cp in pattern["expected"]:
            for obligation in cp["obligationRefs"]:
                refs.setdefault(obligation, []).append(dict(patternId=pattern["id"], checkpointId=cp["id"]))
    return refs


def _project(model, metric, run_id, requirement_ids, expected_digest, emit):
    """List members of one metric. Rows outside the denominator are marked, never counted as unmet."""
    if metric not in METRICS:
        raise ValueError("invalid coverage metric")
    digest = scope_digest(model, run_id, requirement_ids)
    if expected_digest is not None and expected_digest != digest:
        raise ValueError("scopeDigest mismatch: refetch the aggregate for the current filters")
    checkpoints = _checkpoint_index(model)
    breakdown = dict(applicable=0, na=0, undecided=0)

    def collect(row):
        breakdown[{"applicable": "applicable", "NA": "na"}.get(row["applicability"], "undecided")] += 1
        if metric == "applicability":
            in_denominator, met = True, row["applicability"] != "undecided"
        else:
            in_denominator = row["applicability"] == "applicable"
            met = in_denominator and row[metric]
        emit(dict(
            requirementId=row["requirementId"], acceptanceId=row["acceptanceId"],
            obligationId=row["obligationId"], inDenominator=in_denominator, met=bool(met),
            unknown=row["applicability"] == "undecided", reasons=row["reasons"],
            checkpoints=[cp for cp in checkpoints.get(row["obligationId"], [])
                         if cp["patternId"] in row["patternIds"]],
            compare=dict(requirementId=row["requirementId"], obligationId=row["obligationId"])))
    result = report(model, "obligation", run_id, requirement_ids=requirement_ids,
                    summary_only=True, row_sink=collect)
    rate = result["summary"]["rates"].get(metric)
    if metric != "applicability" and breakdown["undecided"]:
        # The aggregate dashboard has no denominator until applicability is resolved.
        rate = dict(numerator=None, denominator=None, percent=None)
    return dict(scopeDigest=digest, metricKind=metric, profileId=model.profile, runId=run_id,
                rate=rate, denominatorBreakdown=breakdown,
                unknownCount=breakdown["undecided"])


def metric_members(model, metric, run_id=None, requirement_ids=None, *, expected_digest=None):
    members = []
    meta = _project(model, metric, run_id, requirement_ids, expected_digest, members.append)
    return dict(meta, members=members)


_STATES = ("unknown", "excluded", "met", "missing")


def _state(member):
    if member["unknown"]:
        return "unknown"
    if not member["inDenominator"]:
        return "excluded"
    return "met" if member["met"] else "missing"


class _Pages:
    """Sorted offsets let filtered and unfiltered pages share compressed blocks."""
    block_size = 128

    def __init__(self):
        self.positions = {state: array("I") for state in _STATES}
        self.blocks = []
        self.pending = []
        self.count = self.size = 0

    def append(self, member):
        self.positions[_state(member)].append(self.count)
        self.count += 1
        self.pending.append(member)
        if len(self.pending) == self.block_size:
            self.flush()

    def flush(self):
        if self.pending:
            block = zlib.compress(json.dumps(self.pending, separators=(",", ":")).encode(), 1)
            self.size += len(block) + 4 * len(self.pending)
            self.blocks.append(block)
            self.pending.clear()

    def read(self, positions):
        current = -1
        for position in positions:
            index, slot = divmod(position, self.block_size)
            if index != current:
                rows = json.loads(zlib.decompress(self.blocks[index]))
                current = index
            yield rows[slot]


def export_csv(model, metric, run_id=None, requirement_ids=None, *, state="all"):
    if state != "all" and state not in _STATES:
        raise ValueError("Invalid coverage state")
    body = io.StringIO(newline="")
    body_writer = csv.writer(body, lineterminator="\n")

    def write_member(m):
        if state != "all" and _state(m) != state:
            return
        body_writer.writerow([m["requirementId"], m["acceptanceId"], m["obligationId"] or "",
                         m["inDenominator"], m["met"], m["unknown"], ";".join(m["reasons"])])

    data = _project(model, metric, run_id, requirement_ids, None, write_member)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    rate = data["rate"] or {}
    writer.writerow(["# scopeDigest", data["scopeDigest"]])
    writer.writerow(["# profileId", data["profileId"]])
    writer.writerow(["# runId", data["runId"] or ""])
    writer.writerow(["# metric", metric])
    if state != "all":
        writer.writerow(["# memberFilter", state])
    writer.writerow(["# numerator", "" if rate.get("percent") is None else rate["numerator"]])
    writer.writerow(["# denominator", "" if not rate.get("denominator") else rate["denominator"]])
    for key, value in data["denominatorBreakdown"].items():
        writer.writerow([f"# denominator.{key}", value])
    writer.writerow(["# unknownCount", data["unknownCount"]])
    writer.writerow(["requirementId", "acceptanceId", "obligationId", "inDenominator", "met", "unknown", "reasons"])
    return out.getvalue() + body.getvalue()


def member_page(model, metric, run_id=None, requirement_ids=None, *, expected_digest, offset=0, limit=100, state="all"):
    """Page a pinned projection. Caller holds the model's coverage lock."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid coverage page")
    if expected_digest != scope_digest(model, run_id, requirement_ids):
        raise ValueError("scopeDigest mismatch: refetch the aggregate for the current filters")
    if state != "all" and state not in _STATES:
        raise ValueError("Invalid coverage state")
    if metric not in METRICS:
        raise ValueError("invalid coverage metric")
    cache = getattr(model, "_coverage_drill_cache", None)
    if cache is None:
        cache = model._coverage_drill_cache = OrderedDict()
    key = (metric, expected_digest)
    if key in cache:
        meta, pages = cache[key]
        cache.move_to_end(key)
    else:
        pages = _Pages()
        meta = _project(model, metric, run_id, requirement_ids, expected_digest, pages.append)
        pages.flush()
        budget = 32 * 1024 * 1024
        if pages.size <= budget:
            cache[key] = (meta, pages)
            while len(cache) > 4 or sum(item.size for _, item in cache.values()) > budget:
                cache.popitem(last=False)
    positions = range(pages.count) if state == "all" else pages.positions[state]
    total = len(positions)
    return dict(meta, members=list(pages.read(positions[offset:offset + limit])), total=total,
                allCount=pages.count, memberFilter=state,
                nextOffset=offset + limit if offset + limit < total else None)
