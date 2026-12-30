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
PROVENANCE = {"specification", "illustrative", "simulation", "formal"}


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
    domains = binding.get("clockDomains")
    if not isinstance(domains, dict) or not isinstance(domain_id, str) or not domain_id:
        return None
    domain = domains.get(domain_id)
    if not isinstance(domain, dict) or not is_int(domain.get("period"), 1) or not is_int(domain.get("origin")):
        return None
    return domain


def supported_domain(binding, domain_id):
    """Return (domain, None), or (None, refusal) when the domain has no agreed cycle-to-tick rule."""
    domain = domain_of(binding, domain_id)
    if domain is None:
        return None, fail("unsupported", reason="clockDomain", domainId=domain_id)
    if domain.get("phase", 0) != 0:
        return None, fail("unsupported", reason="phase", domainId=domain_id)
    return domain, None


def cycle_to_tick(domain, cycle):
    if not is_int(cycle):
        return None
    tick = domain["origin"] + cycle * domain["period"]
    return tick if tick <= MAX_TIME else None


def tick_to_cycle(domain, tick):
    """Return (cycle, exact). Ticks before the domain origin have no cycle."""
    if not is_int(tick) or tick < domain["origin"]:
        return None
    cycle, rest = divmod(tick - domain["origin"], domain["period"])
    return cycle, rest == 0


class WaveSignalIndex:
    """Read only requested VCD names/IDs from the existing signal indexes."""
    def __init__(self, path):
        self.uri = Path(path).resolve().as_uri() + "?mode=ro"

    def by_names(self, names):
        names = list(dict.fromkeys(names))
        result = {}
        with closing(sqlite3.connect(self.uri, uri=True)) as db:
            for start in range(0, len(names), 500):
                chunk = names[start:start + 500]
                marks = ",".join("?" for _ in chunk)
                for sid, name, width in db.execute(
                        "SELECT id,name,width FROM signals WHERE name IN (" + marks + ")", chunk):
                    result.setdefault(name, []).append((sid, width))
        return result

    def by_id(self, sid):
        with closing(sqlite3.connect(self.uri, uri=True)) as db:
            return db.execute("SELECT name,width FROM signals WHERE id=?", (sid,)).fetchone()


def load(index_path):
    index = WaveSignalIndex(index_path)
    with closing(sqlite3.connect(index.uri, uri=True)) as db:
        meta = dict(db.execute("SELECT key,value FROM meta"))
    return meta, index


def metadata_problem(binding):
    """Return the first artifact metadata field that violates the docs/17 section 4 contract."""
    domains = binding.get("clockDomains") or {}
    if not isinstance(domains, dict) or not all(isinstance(k, str) and k for k in domains):
        return 'clockDomains'
    registry = signal_registry(binding)
    if not isinstance(binding.get("profileId"), str) or not binding["profileId"].strip():
        return "profileId"
    if binding.get("provenance") not in PROVENANCE:
        return "provenance"
    if unit_fs(binding.get("timeUnit", "")) is None:
        return "timeUnit"
    if any(domain_of(binding, domain_id) is None for domain_id in domains):
        return "clockDomains"
    if registry is None or any(
            not isinstance(s.get("displayName"), str) or not isinstance(s.get("valueEncoding"), str)
            or not s["valueEncoding"] or not is_int(s.get("width"), 1) for s in registry.values()):
        return "signals"
    events = binding.get("events")
    if not isinstance(events, list):
        return "events"
    event_ids = set()
    for event in events:
        if (not isinstance(event, dict) or not isinstance(event.get("eventId"), str) or not event["eventId"]
                or event["eventId"] in event_ids or not isinstance(event.get("signalIds"), list)
                or not all(isinstance(sid, str) and sid in registry for sid in event["signalIds"])
                or not is_int(event.get("start")) or not is_int(event.get("end")) or event["start"] > event["end"]
                or not isinstance(event.get("unit"), str) or not event["unit"]
                or ("clockDomain" in event and (not isinstance(event["clockDomain"], str)
                                                 or event["clockDomain"] not in domains))
                or ("phase" in event and not isinstance(event["phase"], str))):
            return "events"
        event_ids.add(event["eventId"])
    return None


def check_version(binding, request, meta):
    if (any(not isinstance(binding.get(key), str) or not binding[key].strip()
            for key in ('timingId', 'sourceRevision', 'contentHash', 'waveHash'))
            or any(not isinstance(request.get(key), str) or not request[key].strip()
                   for key in ('timingId', 'revision', 'contentHash'))):
        return fail('invalidRequest', reason='versionIdentity')
    problem = metadata_problem(binding)
    if problem:
        return fail('invalidRequest', reason='metadata', field=problem)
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
    if (not isinstance(ids, list) or not 1 <= len(ids) <= MAX_SIGNALS
            or not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids)):
        return fail("invalidRequest", reason="signalIds")
    start, end = request.get("cycleStart"), request.get("cycleEnd")
    if not (is_int(start) and is_int(end) and start <= end):
        return fail("invalidRequest", reason="cycleRange")
    domain_id = request.get("domainId")
    domain, refusal = supported_domain(binding, domain_id)
    if refusal:
        return refusal
    if "period" in request and request["period"] != domain["period"]:
        return fail("unsupported", reason="period", domainId=domain_id)
    scale, unit = unit_fs(meta.get("scale", "")), unit_fs(domain.get("timeUnit", ""))
    if scale is None or unit != scale:
        return fail("unsupported", reason="timeUnit", waveScale=meta.get("scale"), domainUnit=domain.get("timeUnit"))
    declared = signal_registry(binding)
    if declared is None:
        return fail('invalidRequest', reason='signalRegistry')
    requested_paths = {declared[i].get("wavePath") for i in ids if i in declared
                       and isinstance(declared[i].get("wavePath"), str)}
    if isinstance(wave_signals, WaveSignalIndex):
        by_path = wave_signals.by_names(requested_paths)
    else:
        by_path = {}
        for sid, name, width in wave_signals:
            if name in requested_paths:
                by_path.setdefault(name, []).append((sid, width))
    owner_counts = {}
    for entry in declared.values():
        path, width = entry.get("wavePath"), entry.get("width")
        if isinstance(path, str) and path in requested_paths and type(width) is int and entry.get("domainId") == domain_id:
            key = (path, width)
            owner_counts[key] = owner_counts.get(key, 0) + 1
    mapped, missing, mismatched = [], [], []
    for chart_id in ids:
        entry = declared.get(chart_id)
        if entry is None or not isinstance(entry.get("wavePath"), str) or not entry["wavePath"]:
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
        if not is_int(entry.get("width"), 1) or entry["width"] != width:
            mismatched.append(chart_id)
            continue
        if owner_counts.get((entry["wavePath"], width)) != 1:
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


def reverse(binding, meta, wave_signals, wave_signal_id, tick, domain_id, chart_version):
    """Map a VCD signal and tick back to the chart signal and cycle in an explicit domain."""
    bad = check_version(binding, chart_version, meta)
    if bad:
        return bad
    declared = signal_registry(binding)
    if declared is None:
        return fail('invalidRequest', reason='signalRegistry')
    domain, refusal = supported_domain(binding, domain_id)
    if refusal:
        return refusal
    if unit_fs(meta.get('scale', '')) != unit_fs(domain.get('timeUnit', '')) or unit_fs(meta.get('scale', '')) is None:
        return fail('unsupported', reason='timeUnit')
    if isinstance(wave_signals, WaveSignalIndex):
        row = wave_signals.by_id(wave_signal_id)
        if row is None:
            return fail("missing", waveSignalId=wave_signal_id)
        name, width = row
        matching_count = len(wave_signals.by_names([name]).get(name, []))
    else:
        names = {sid: (name, width) for sid, name, width in wave_signals}
        if wave_signal_id not in names:
            return fail("missing", waveSignalId=wave_signal_id)
        name, width = names[wave_signal_id]
        matching_count = sum(1 for _, path, _ in wave_signals if path == name)
    if matching_count != 1:
        return fail("domainOrSignalMismatch", waveSignalId=wave_signal_id)
    owners =[s for s in declared.values() if s.get("wavePath") == name and is_int(s.get('width'), 1) and s['width'] == width
              and s.get("domainId") == domain_id]
    if len(owners) != 1:
        return fail("domainOrSignalMismatch", waveSignalId=wave_signal_id)
    if not is_int(tick) or tick > int(meta.get('end', -1)):
        return fail('outOfRange', tick=tick)
    converted = tick_to_cycle(domain, tick)
    if converted is None:
        return fail("outOfRange", tick=tick)
    return dict(status="ok", signalId=owners[0]["signalId"], cycle=converted[0], exact=converted[1], domainId=domain_id)
