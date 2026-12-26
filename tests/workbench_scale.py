"""Opt-in Core benchmark for a generated scale project. No browser is launched."""
import argparse
import json
import math
import os
from pathlib import Path
import platform
import random
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import source_index
from performance_summary import summarize_trials
from browse import BrowseIndex, IMPACT_PAGE
from serve import display_records


def timed(call):
    start = perf_counter()
    result = call()
    return result, (perf_counter() - start) * 1000


def summarize(values, *, correctness_verified=False):
    values = sorted(values)
    assessment = summarize_trials([dict(state='success', elapsedMs=v, correctness=correctness_verified) for v in values],
                                  required_count=len(values))
    return {"samples": len(values), "p50Ms": values[math.ceil(len(values) * .5) - 1],
            "p95Ms": values[math.ceil(len(values) * .95) - 1], "maxMs": values[-1],
            "assessment": assessment}


def source_oracle(source, starts, size=192):
    """Read requested lines independently in one sequential pass, outside timing."""
    if not 1 <= size <= 192 or any(not 1 <= start <= source.lines for start in starts):
        raise ValueError('Invalid oracle window')
    wanted = {line for start in starts for line in range(start, min(source.lines + 1, start + size))}
    last = max(wanted, default=0)
    lines = {}
    with source.path.open('rb') as stream:
        source.check(stream)
        line = 0
        ended_with_newline = True
        while line < last:
            raw = stream.readline(1024 * 1024 + 1)
            if not raw:
                # Source coordinates include the empty line after a final LF,
                # and line 1 for an empty file.
                if ended_with_newline and line + 1 == source.lines:
                    line += 1
                    if line in wanted:
                        lines[line] = ''
                break
            line += 1
            ended_with_newline = raw.endswith(b'\n')
            if len(raw) > 1024 * 1024:
                raise ValueError('Oracle line exceeds 1 MiB')
            if line in wanted:
                lines[line] = raw.removesuffix(b'\n').removesuffix(b'\r').decode('utf8')
        source.check(stream)
    if lines.keys() != wanted:
        raise ValueError('Oracle source line count differs')
    return {start: [lines[line] for line in range(start, min(source.lines + 1, start + size))]
            for start in starts}


def raw_records(project, kind):
    for path in (Path(project) / '.sael' / kind).glob('*.json'):
        with path.open(encoding='utf8') as stream:
            data = json.load(stream)
        yield from data.get('records', [data])


def reverse_oracle(project, anchors):
    """Resolve sampled anchors from raw generated trace records, outside timing."""
    owners = {anchor: set() for anchor in anchors}
    for trace in raw_records(project, 'traces'):
        for ref in trace.get('anchors', []):
            key = ref['anchorId']
            if key in owners:
                owners[key].add(trace['from']['id'])
    return {key: sorted(values) for key, values in owners.items()}


def link_oracle(project, requirements):
    """Build direct trace/anchor relationships from the generated sidecars."""
    expected = {rid: {} for rid in requirements}
    for trace in raw_records(project, 'traces'):
        rid = trace['from']['id']
        if rid in expected:
            expected[rid][trace['id']] = {ref['anchorId'] for ref in trace['anchors']}
    return expected


def range_projection(rows):
    return sorted((row['id'], row['artifact'], tuple(row['snapshot']['span'][key]
        for key in ('startLine', 'startColumn', 'endLine', 'endColumn'))) for row in rows)


def range_oracle(project, queries):
    """Project raw trace anchors onto sampled requirement/line queries."""
    requirements = {rid for rid, _ in queries}
    links = {rid: set() for rid in requirements}
    for trace in raw_records(project, 'traces'):
        rid = trace['from']['id']
        if rid in links and trace['to']['id'] == 'ART-SCALE-RTL':
            links[rid].update(ref['anchorId'] for ref in trace['anchors'])
    wanted = set().union(*links.values()) if links else set()
    anchors = {a['id']: a for a in raw_records(project, 'anchors') if a['id'] in wanted}
    result = {}
    for rid, line in queries:
        rows = []
        for key in links[rid]:
            anchor = anchors[key]
            span = anchor['snapshot']['span']
            if anchor['artifact'] == 'ART-SCALE-RTL' and span['startLine'] <= line <= span['endLine']:
                if (line, 4097) > (span['startLine'], span['startColumn']) and (line, 1) < (span['endLine'], span['endColumn']):
                    rows.append(anchor)
        result[rid, line] = range_projection(rows)
    return result


def run(project, samples=30, seed=42, *, allow_bundles=False):
    if samples < 1:
        raise ValueError("samples must be positive")
    with TemporaryDirectory() as cache, patch.object(source_index, "cache_dir", return_value=Path(cache)):
        cold, cold_ms = timed(lambda: model_loader.load(project, allow_bundles=allow_bundles))
        if cold.fatal:
            raise ValueError("Project has blocking diagnostics")
        warm, warm_ms = timed(lambda: model_loader.load(project, previous=cold, allow_bundles=allow_bundles))
        if warm.snapshot_id != cold.snapshot_id:
            raise ValueError("Incremental snapshot differs")
        ids = sorted(r["id"] for r in warm.by_kind["Requirement"] if r["id"].startswith("REQ-SCALE-"))
        if not ids or "ART-SCALE-RTL" not in warm.sources:
            raise ValueError("Expected a generated scale project")
        rng = random.Random(seed)
        source = warm.sources["ART-SCALE-RTL"]
        # Separate RNG keeps requirement selection stable. Oracle I/O is outside
        # the timed operation and may warm the OS file cache.
        source_rng = random.Random(seed ^ 0x534F5552)
        starts = [source_rng.randint(1, max(1, source.lines - 191)) for _ in range(samples)]
        expected = source_oracle(source, starts)
        source_trials = []
        reverse_trials = []
        range_trials = []
        link_trials = []
        index, browse_ms = timed(lambda: BrowseIndex(display_records(warm, compact_reviews=True)))
        operations = {name: [] for name in ("window", "impact", "ranges", "reverse", "source")}
        samples_seen = []
        for first in starts:
            rid = rng.choice(ids)
            page, ms = timed(lambda: index.window(rid))
            operations["window"].append(ms)
            window_ids = {r['id'] for r in page['records']
                          if r['kind'] == 'Trace' and r['from']['id'] == rid}
            window_loaded = rid in page['loaded']
            impact, ms = timed(lambda: index.impact_page(rid))
            operations["impact"].append(ms)
            target_refs = {t['anchor']['id']: {ref['t']['id'] for ref in t['refs']}
                           for t in impact['targets'] if t['anchor']}
            link_trials.append((rid, window_ids, window_loaded, operations['window'][-1],
                                target_refs, impact['targetCount'], ms))
            if not impact["active"]:
                raise ValueError("Generated requirement has no linked range")
            anchor = impact["active"][0]
            line = anchor["snapshot"]["span"]["startLine"]
            ranges, ms = timed(lambda: index.impact_ranges(rid, "ART-SCALE-RTL", line, line, columns=4096))
            operations["ranges"].append(ms)
            range_trials.append((rid, line, ranges, ms))
            reverse, ms = timed(lambda: index.reverse_many([anchor["id"]]))
            operations["reverse"].append(ms)
            reverse_trials.append((anchor['id'], reverse, ms))
            actual, ms = timed(lambda: source.read(first, 192))
            operations["source"].append(ms)
            matches = actual == expected[first]
            source_trials.append(dict(state='success' if matches else 'failed', elapsedMs=ms, correctness=matches))
            samples_seen.append((rid, first, anchor["id"], line))
        reuse = {name: [] for name in operations}
        for rid, first, anchor_id, line in samples_seen:
            reuse["window"].append(timed(lambda: index.window(rid))[1])
            reuse["impact"].append(timed(lambda: index.impact_page(rid))[1])
            reuse["ranges"].append(timed(lambda: index.impact_ranges(rid, "ART-SCALE-RTL", line, line, columns=4096))[1])
            reuse["reverse"].append(timed(lambda: index.reverse_many([anchor_id]))[1])
            reuse["source"].append(timed(lambda: source.read(first, 192))[1])
        owners = reverse_oracle(project, {key for key, _, _ in reverse_trials})
        expected_links = link_oracle(project, {rid for rid, *_ in link_trials})
        checked_window, checked_impact = [], []
        for rid, window_ids, loaded, window_ms, targets, total, impact_ms in link_trials:
            traces = expected_links[rid]
            expected_targets = {}
            for trace_id, anchor_ids in traces.items():
                for anchor_id in anchor_ids:
                    expected_targets.setdefault(anchor_id, set()).add(trace_id)
            window_ok = loaded and window_ids == set(traces)
            # impact_page is bounded. Check every returned association and the
            # full denominator; small pages also prove complete membership.
            impact_ok = (total == len(expected_targets) and len(targets) == min(total, IMPACT_PAGE) and
                         all(expected_targets.get(key) == refs for key, refs in targets.items()))
            checked_window.append(dict(state='success' if window_ok else 'failed', elapsedMs=window_ms, correctness=window_ok))
            checked_impact.append(dict(state='success' if impact_ok else 'failed', elapsedMs=impact_ms, correctness=impact_ok))
        checked_reverse = []
        for key, result, ms in reverse_trials:
            matches = result['total'] == len(owners[key]) and result['items'] == owners[key][:100]
            checked_reverse.append(dict(state='success' if matches else 'failed', elapsedMs=ms, correctness=matches))
        expected_ranges = range_oracle(project, {(rid, line) for rid, line, _, _ in range_trials})
        checked_ranges = []
        for rid, line, result, ms in range_trials:
            matches = range_projection(result) == expected_ranges[rid, line]
            checked_ranges.append(dict(state='success' if matches else 'failed', elapsedMs=ms, correctness=matches))
        return {"environment": {"python": platform.python_version(), "os": platform.platform(),
                                "machine": platform.machine(), "logicalCpus": os.cpu_count()},
                "snapshotId": warm.snapshot_id, "seed": seed, "requirements": len(ids),
                "traces": len(warm.by_kind["Trace"]), "rtlLines": source.lines,
                "coldSourceCacheMs": cold_ms, "incrementalMs": warm_ms, "browseIndexMs": browse_ms,
                "operations": {name: summarize(values) for name, values in operations.items()},
                "operationsReuse": {name: summarize(values) for name, values in reuse.items()},
                "reuseScope": "Second call on the same sampled requirement, anchor, line and source window after the first pass",
                "sourceAssessment": summarize_trials(source_trials, required_count=samples),
                "reverseAssessment": summarize_trials(checked_reverse, required_count=samples),
                "rangeAssessment": summarize_trials(checked_ranges, required_count=samples),
                "windowAssessment": summarize_trials(checked_window, required_count=samples),
                "impactAssessment": summarize_trials(checked_impact, required_count=samples),
                "sourceOracleCacheEffect": "Sequential oracle read precedes timing; OS cache may be warm",
                "scope": "Core only; browser rendering and HTTP latency excluded"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--allow-bundles", action="store_true", help="Measure the optional record bundle extension")
    args = parser.parse_args()
    result = json.dumps(run(args.project, args.samples, args.seed, allow_bundles=args.allow_bundles),
                        indent=2, ensure_ascii=False)
    if args.report:
        args.report.write_text(result + "\n", encoding="utf8")
    print(result)
