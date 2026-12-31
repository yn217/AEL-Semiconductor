"""docs/96 8.2 measurement record (per-condition 30 trials, cold/warm separation, raw data kept)
and 8.3 scale/anomaly rules (pure decisions; unknown inputs yield 'unknown').
"""
import ctypes
import hashlib
import json
import math
import os
import platform
import re
import tempfile
from itertools import islice
from pathlib import Path
from performance_summary import summarize_trials


REQUIRED_TRIALS = 30
# docs/96 8.2: measurement endpoints per metric
METRICS = {
    'initial_display': ('navigation_start', 'interactive_body_nav_selection_ready'),
    'selection': ('user_event', 'opposite_highlight_for_correct_token'),
    'open': ('request_start', 'target_row_rendered'),
}
MODES = ('cold', 'warm')


def build_measurement(metric, mode, trials, *, warmup_count, cache_clear_method,
                      environment=None, goal_ms=None, required_count=REQUIRED_TRIALS):
    """Return a storable record. Trials keep raw data; failures count against the verdict."""
    if metric not in METRICS:
        raise ValueError('Unknown metric')
    if mode not in MODES:
        raise ValueError('mode must be cold or warm')
    if type(warmup_count) is not int or warmup_count < 0:
        raise ValueError('warmup_count must be a non-negative integer')
    if not isinstance(cache_clear_method, str) or not cache_clear_method.strip():
        raise ValueError('cache_clear_method must be recorded')
    trials = list(trials)
    for trial in trials:
        if not isinstance(trial, dict):
            raise ValueError('trial must be an object')
        for key in ('peakCoreRssBytes', 'peakBrowserMemoryBytes', 'transferredBytes'):
            value = trial.get(key)
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(key + ' must be a non-negative integer or null')
        if trial.get('mode', mode) != mode or trial.get('cacheMode', mode) != mode:
            raise ValueError('cold and warm trials must not be mixed')
        if trial.get('metric', metric) != metric:
            raise ValueError('trials of different metrics must not be mixed')
    identity = {}
    for key in ('snapshotId', 'profileId', 'fixtureDigest', 'buildDigest'):
        values = [trial.get(key) for trial in trials]
        if any(v is not None and (not isinstance(v, str) or not v.strip()) for v in values):
            raise ValueError(key + ' must be a nonempty string or null')
        known = {v for v in values if isinstance(v, str) and v.strip()}
        if len(known) > 1 or (known and any(v not in known for v in values)):
            raise ValueError(key + ' must be consistent across trials')
        if known:
            identity[key] = next(iter(known))
    summary = summarize_trials(trials, required_count=required_count, goal_ms=goal_ms)
    start, end = METRICS[metric]
    resources = {}
    for key in ('peakCoreRssBytes', 'peakBrowserMemoryBytes', 'transferredBytes'):
        values = [t[key] for t in trials if t.get(key) is not None]
        resources[key] = dict(max=max(values) if values else None, measuredTrials=len(values))
    return dict(metric=metric, mode=mode, startEvent=start, endEvent=end, **identity,
                warmupCount=warmup_count, cacheClearMethod=cache_clear_method.strip(),
                environment=environment if environment else None,
                environmentRecorded=bool(environment),
                resources=resources,
                failedCount=sum(summary['counts'][k] for k in ('failed', 'timeout', 'interrupted', 'unverified')),
                summary=summary, rawTrials=[dict(t) for t in trials])


REFERENCE_CPU_COUNT = 8
REFERENCE_RAM_BYTES = 32 * 2**30


def total_ram_bytes():
    if os.name == 'nt':
        class MemoryStatus(ctypes.Structure):
            _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong),
                        ('totalPhys', ctypes.c_ulonglong), ('availPhys', ctypes.c_ulonglong),
                        ('totalPageFile', ctypes.c_ulonglong), ('availPageFile', ctypes.c_ulonglong),
                        ('totalVirtual', ctypes.c_ulonglong), ('availVirtual', ctypes.c_ulonglong),
                        ('availExtendedVirtual', ctypes.c_ulonglong)]
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return int(status.totalPhys)
    try:
        return os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
    except (ValueError, OSError):
        return None


def collect_environment(*, storage=None, browser=None, build_digest=None):
    """Hardware/OS facts; storage, browser and build digest are recorded only when supplied."""
    return dict(os=platform.platform(), cpuCount=os.cpu_count(), ramBytes=total_ram_bytes(),
                storage=storage, browser=browser, buildDigest=build_digest)


def compare_reference(environment):
    """docs/96 8.1 reference: 8core+, RAM 32GB, SSD, Chromium; each unknown or lower item is a difference."""
    differences = []
    cpu = environment.get('cpuCount')
    if type(cpu) is not int or cpu < 1:
        differences.append('cpu_unknown')
    elif cpu < REFERENCE_CPU_COUNT:
        differences.append('cpu_below_reference')
    ram = environment.get('ramBytes')
    if type(ram) is not int or ram < 1:
        differences.append('ram_unknown')
    elif ram < REFERENCE_RAM_BYTES:
        differences.append('ram_below_reference')
    for key, matches in (
        ('storage', lambda s: 'ssd' in s),
        ('browser', lambda s: bool(re.search(r'chromium|chrome|msedge(?:\s|/)(\d+)', s))
         and ('chromium' in s or 'chrome' in s or int(re.search(r'msedge(?:\s|/)(\d+)', s).group(1)) >= 79)),
        ('buildDigest', lambda s: True),
        ('os', lambda s: 'linux' in s or bool(re.search(r'windows[\s_-]*(10|11)(?!\d)', s))),
    ):
        value = environment.get(key)
        if not isinstance(value, str) or not value.strip():
            differences.append(key + '_unknown')
        elif not matches(value.lower()):
            differences.append(key + '_outside_reference')
    return dict(matchesReference=not differences, differences=differences)


def group_by_condition(records):
    """Aggregate by (metric, mode) only; refuse duplicates so cold/warm never merge."""
    out = {}
    for record in records:
        key = (record['metric'], record['mode'])
        if key in out:
            raise ValueError('Duplicate condition')
        out[key] = record
    return out


def save_measurement_report(path, records, *, fixture_digest, benchmark_profile=None):
    """Store records (p50/p95/max, failedCount, rawTrials) as JSON; mixed or duplicate conditions are refused."""
    if not isinstance(fixture_digest, str) or not fixture_digest.strip():
        raise ValueError('fixture_digest is required')
    records = list(records)
    if not records:
        raise ValueError('no measurement records')
    group_by_condition(records)
    for key in ('warmupCount', 'cacheClearMethod', 'rawTrials', 'failedCount', 'summary'):
        if any(key not in record for record in records):
            raise ValueError('record lacks ' + key)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    report = dict(schemaVersion=1, fixtureDigest=fixture_digest, records=records)
    if benchmark_profile is not None:
        if not isinstance(benchmark_profile, dict) or benchmark_profile.get('fixtureDigest') != fixture_digest:
            raise ValueError('benchmark profile fixture digest differs from report')
        from .performance_benchmark import assess_p0
        report.update(benchmarkProfile=benchmark_profile, assessment=assess_p0(benchmark_profile, records))
    payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return path


MAX_PAGE_ITEMS = 1000
MAX_LINE_WINDOW = 5000
# docs/96 8.3 gives no numeric transfer limits; these are provisional engineering defaults.
LIMIT_BASIS = 'unspecified_provisional'


def limit_basis():
    """The transfer limits are not derived from the spec, so they must not be shown as confirmed values."""
    return dict(maxPageItems=MAX_PAGE_ITEMS, maxLineWindow=MAX_LINE_WINDOW, basis=LIMIT_BASIS, confirmed=False)


def check_transfer(request):
    """Reject whole-file / whole-product transfers; require a bounded window."""
    kind = request.get('kind')
    if kind == 'file_range':
        start, end = request.get('startLine'), request.get('endLine')
        if type(start) is not int or type(end) is not int or start < 1 or end < start:
            return dict(allowed=False, diagnostic='invalid_range')
        if end - start + 1 > MAX_LINE_WINDOW:
            return dict(allowed=False, diagnostic='range_too_large')
        return dict(allowed=True, diagnostic=None)
    if kind in ('list', 'combinations', 'search'):
        limit = request.get('limit')
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE_ITEMS:
            return dict(allowed=False, diagnostic='page_limit_required')
        return dict(allowed=True, diagnostic=None)
    return dict(allowed=False, diagnostic='unsupported_transfer')


def product_size(radices):
    total = 1
    for radix in radices:
        if type(radix) is not int or radix < 0:
            raise ValueError('invalid radix')
        total *= radix
    return total


def combination_page(radices, cursor, limit):
    """One page of the cartesian product by ordinal; only `limit` tuples are built."""
    radices = tuple(radices)
    total = product_size(radices)
    if type(cursor) is not int or not 0 <= cursor <= total:
        raise ValueError('invalid cursor')
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE_ITEMS:
        raise ValueError('invalid limit')
    items = []
    for ordinal in range(cursor, min(total, cursor + limit)):
        digits, rest = [], ordinal
        for radix in reversed(radices):
            rest, digit = divmod(rest, radix)
            digits.append(digit)
        items.append(tuple(reversed(digits)))
    nxt = cursor + len(items)
    return dict(items=items, nextCursor=None if nxt >= total else nxt, total=total)


def resource_decision(budget, measured):
    """Compare a measured value to a ResourceBudget; no limit means unknown."""
    limit = budget.get('limit')
    if limit is None:
        return dict(state='unknown', diagnostic='budget_not_determined')
    if measured is None:
        return dict(state='unknown', diagnostic='not_measured')
    if any(type(v) not in (int, float) or v < 0 or not math.isfinite(v) for v in (limit, measured)):
        return dict(state='unknown', diagnostic='invalid_measurement_or_budget')
    if measured > limit:
        return dict(state='limit_reached', diagnostic='limit_reached', partial=True)
    return dict(state='within_limit', diagnostic=None, partial=False)


def apply_limit(current_snapshot, candidate, limit_reached):
    """A limit hit publishes partial output with a diagnostic and keeps the old snapshot."""
    if limit_reached:
        return dict(active=current_snapshot, partial=True, diagnostic='limit_reached',
                    candidate=candidate)
    return dict(active=candidate, partial=False, diagnostic=None, candidate=None)


def index_digest(entries):
    """Hash the canonical JSON sequence without materializing a second full index."""
    h = hashlib.sha256()
    h.update(b'[')
    for i, key in enumerate(sorted(entries)):
        if i:
            h.update(b',')
        row = json.dumps([key, entries[key]], sort_keys=True, separators=(',', ':'), allow_nan=False)
        h.update(row.encode())
    h.update(b']')
    return h.hexdigest()


def incremental_index_check(incremental, full):
    """Performance may only be evaluated once incremental content equals a full reindex."""
    same = index_digest(incremental) == index_digest(full)
    return dict(contentMatch=same, performanceEvaluable=same,
                diagnostic=None if same else 'incremental_mismatch')


def compare_index_models(incremental, full):
    """Compare actual index outputs without serializing source text into a report."""
    def digest_rows(rows):
        h, count = hashlib.sha256(), 0
        for row in rows:
            h.update(json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False).encode())
            h.update(b'\n')
            count += 1
        return h.hexdigest(), count

    def section(model, name):
        if name == 'records':
            return index_digest(model.records), len(model.records)
        if name == 'anchorSpans':
            return index_digest(model.anchor_spans), len(model.anchor_spans)
        if name == 'profile':
            return digest_rows([model.profile])
        if name == 'sources':
            return digest_rows((key, model.sources[key].hash) for key in sorted(model.sources))
        if name == 'resolved':
            return digest_rows(sorted(model.resolved))
        if name == 'validTraces':
            return digest_rows(sorted(model.valid_traces))
        if name == 'diagnostics':
            return digest_rows(sorted(model.diagnostics, key=lambda row: json.dumps(row, sort_keys=True)))
        return digest_rows([model.snapshot_id])

    results = {}
    for name in ('records', 'sources', 'anchorSpans', 'resolved', 'validTraces', 'diagnostics', 'profile', 'snapshot'):
        a, count_a = section(incremental, name)
        b, count_b = section(full, name)
        results[name] = dict(match=a == b, incrementalCount=count_a,
                             fullCount=count_b, incrementalDigest=a, fullDigest=b)
    same = all(section['match'] for section in results.values())
    return dict(contentMatch=same, performanceEvaluable=same, sections=results,
                diagnostic=None if same else 'incremental_mismatch')


def check_measurement_set(measurements):
    """Reject mixing snapshot/profile or cold/warm in one aggregate."""
    if not measurements or any(not isinstance(m, dict) for m in measurements):
        return dict(ok=False, diagnostic='measurements_missing')
    if any(m.get('cacheMode') not in MODES for m in measurements):
        return dict(ok=False, diagnostic='cache_mode_unknown')
    for key, code in (('snapshotId', 'snapshot_mismatch'), ('profileId', 'profile_mismatch'),
                      ('cacheMode', 'cache_mode_mixed')):
        if any(not isinstance(m.get(key), str) or not m[key] for m in measurements):
            return dict(ok=False, diagnostic=key + '_unknown')
        if len({m.get(key) for m in measurements}) > 1:
            return dict(ok=False, diagnostic=code)
    return dict(ok=True, diagnostic=None)


def stress_count(iterable_factory, page=MAX_PAGE_ITEMS):
    """Walk a lazy sequence by pages, holding at most one page; returns (count, max_page)."""
    if type(page) is not int or not 1 <= page <= MAX_PAGE_ITEMS:
        raise ValueError('invalid page size')
    it, count, biggest = iterable_factory(), 0, 0
    while True:
        chunk = list(islice(it, page))
        if not chunk:
            break
        count += len(chunk)
        biggest = max(biggest, len(chunk))
    return count, biggest
