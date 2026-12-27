"""Version-pinned mapping between Timing Chart signals/cycles and VCD index entries.

Nothing is inferred from names alone: the binding must declare the VCD path,
width, clock domain, and cycle-to-tick rule. Failures return a status and
never a partial window.
"""
from contextlib import closing
from pathlib import Path
import re
import sqlite3

MAX_SIGNALS = 32
MAX_TIME = 2**63 - 1
UNITS = {"fs": 1, "ps": 10**3, "ns": 10**6, "us": 10**9, "ms": 10**12, "s": 10**15}


def unit_fs(text):
    match = re.fullmatch(r"(1|10|100)?(fs|ps|ns|us|ms|s)", str(text).replace(" ", ""))
    if not match:
        return None
    return int(match.group(1) or 1) * UNITS[match.group(2)]


def fail(status, **detail):
    return dict(status=status, **detail)


def is_int(value, low=0, high=MAX_TIME):
    return type(value) is int and low <= value <= high


def domain_of(binding, domain_id):
    domain = binding.get("clockDomains", {}).get(domain_id)
    if not isinstance(domain, dict) or not is_int(domain.get("period"), 1) or not is_int(domain.get("origin")):
        return None
    return domain


def cycle_to_tick(domain, cycle):
    tick = domain["origin"] + cycle * domain["period"]
    return tick if is_int(cycle) and tick <= MAX_TIME else None


def tick_to_cycle(domain, tick):
    """Return (cycle, exact). Ticks before the domain origin have no cycle."""
    if not is_int(tick) or tick < domain["origin"]:
        return None
    cycle, rest = divmod(tick - domain["origin"], domain["period"])
    return cycle, rest == 0


def load(index_path):
    with closing(sqlite3.connect(Path(index_path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        meta = dict(db.execute("SELECT key,value FROM meta"))
        signals = db.execute("SELECT id,name,width FROM signals").fetchall()
    return meta, signals


def check_version(binding, request, meta):
    if request.get("timingId") != binding.get("timingId"):
        return fail("versionMismatch", reason="timingId")
    if (request.get("revision") != binding.get("sourceRevision")
            or request.get("contentHash") != binding.get("contentHash")):
        return fail("versionMismatch", reason="chart")
    if not binding.get("waveHash") or binding.get("waveHash") != meta.get("hash"):
        return fail("versionMismatch", reason="wave")
    return None


def signal_registry(binding):
    """Reject ambiguous chart IDs rather than silently taking the last entry."""
    signals = binding.get('signals')
    if not isinstance(signals, list):
        return None
    result = {}
    for signal in signals:
        if not isinstance(signal, dict) or not isinstance(signal.get('signalId'), str) or not signal['signalId']:
            return None
        if signal['signalId'] in result:
            return None
        result[signal['signalId']] = signal
    return result


def resolve(binding, request, meta, wave_signals):
    """Map a chart signal/cycle range to VCD signal ids and an inclusive tick window."""
    bad = check_version(binding, request, meta)
    if bad:
        return bad
    ids = request.get("signalIds")
    if (not isinstance(ids, list) or not 1 <= len(ids) <= MAX_SIGNALS or len(set(ids)) != len(ids)
            or not all(isinstance(i, str) for i in ids)):
        return fail("invalidRequest", reason="signalIds")
    start, end = request.get("cycleStart"), request.get("cycleEnd")
    if not (is_int(start) and is_int(end) and start <= end):
        return fail("invalidRequest", reason="cycleRange")
    domain_id = request.get("domainId")
    domain = domain_of(binding, domain_id)
    if domain is None:
        return fail("unsupported", reason="clockDomain", domainId=domain_id)
    scale, unit = unit_fs(meta.get("scale", "")), unit_fs(domain.get("timeUnit", ""))
    if scale is None or unit != scale:
        return fail("unsupported", reason="timeUnit", waveScale=meta.get("scale"), domainUnit=domain.get("timeUnit"))
    by_path = {}
    for sid, name, width in wave_signals:
        by_path.setdefault(name, []).append((sid, width))
    declared = signal_registry(binding)
    if declared is None:
        return fail('invalidRequest', reason='signalRegistry')
    mapped, missing, mismatched = [], [], []
    for chart_id in ids:
        entry = declared.get(chart_id)
        if entry is None or not entry.get("wavePath"):
            missing.append(chart_id)
            continue
        if entry.get("domainId") != domain_id:
            mismatched.append(chart_id)
            continue
        found = by_path.get(entry["wavePath"], [])
        if len(found) != 1:
            (missing if not found else mismatched).append(chart_id)
            continue
        sid, width = found[0]
        if entry.get("width") != width:
            mismatched.append(chart_id)
            continue
        mapped.append(dict(signalId=chart_id, waveSignalId=sid, wavePath=entry["wavePath"], width=width))
    if missing:
        return fail("missing", signalIds=missing)
    if mismatched:
        return fail("domainOrSignalMismatch", signalIds=mismatched)
    first, last = cycle_to_tick(domain, start), cycle_to_tick(domain, end)
    if first is None or last is None or last > int(meta.get("end", -1)):
        return fail("outOfRange", waveEnd=meta.get("end"))
    return dict(status="ok", signals=mapped, domainId=domain_id, start=first, end=last,
                runId=binding.get("runId"), waveHash=meta["hash"])


def reverse(binding, meta, wave_signals, wave_signal_id, tick, domain_id, chart_version=None):
    """Map a VCD signal and tick back to the chart signal and cycle in an explicit domain."""
    if chart_version is not None:
        bad = check_version(binding, chart_version, meta)
        if bad:
            return bad
    if not binding.get("waveHash") or binding["waveHash"] != meta.get("hash"):
        return fail("versionMismatch", reason="wave")
    declared = signal_registry(binding)
    if declared is None:
        return fail('invalidRequest', reason='signalRegistry')
    domain = domain_of(binding, domain_id)
    if domain is None:
        return fail("unsupported", reason="clockDomain", domainId=domain_id)
    if unit_fs(meta.get('scale', '')) != unit_fs(domain.get('timeUnit', '')) or unit_fs(meta.get('scale', '')) is None:
        return fail('unsupported', reason='timeUnit')
    names = {sid: (name, width) for sid, name, width in wave_signals}
    if wave_signal_id not in names:
        return fail("missing", waveSignalId=wave_signal_id)
    name, width = names[wave_signal_id]
    owners = [s for s in declared.values() if s.get("wavePath") == name and s.get('width') == width
              and s.get("domainId") == domain_id]
    if len(owners) != 1:
        return fail("domainOrSignalMismatch", waveSignalId=wave_signal_id)
    converted = tick_to_cycle(domain, tick)
    if converted is None:
        return fail("outOfRange", tick=tick)
    return dict(status="ok", signalId=owners[0]["signalId"], cycle=converted[0], exact=converted[1], domainId=domain_id,
                chartVersionChecked=chart_version is not None)
