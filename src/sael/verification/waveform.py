"""Streaming VCD index and bounded signal-window queries."""
from contextlib import closing
from collections import OrderedDict
from heapq import merge
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading

MAX_TOKEN_LINE = 1024**2
MAX_SIGNALS = 100000
MAX_EVENTS = 5000
MAX_WINDOW_BYTES = 2 * 1024**2
# Bound input size while retaining exact ticks well beyond SQLite INTEGER.
TIME_DIGITS = 128
MAX_TIME = 10**TIME_DIGITS - 1
SQL_INTEGER_MAX = 2**63 - 1


def _sql_tick(tick):
    """SQLite sorts INTEGER before TEXT. Fixed-width text preserves big tick order."""
    return tick if tick <= SQL_INTEGER_MAX else str(tick).zfill(TIME_DIGITS)


class Canceled(Exception):
    pass


def tokens(stream, cancel):
    while True:
        if cancel and cancel.is_set():
            raise Canceled()
        line = stream.readline(MAX_TOKEN_LINE + 1)
        if not line:
            return
        if len(line) > MAX_TOKEN_LINE:
            raise ValueError("VCD line exceeds 1 MiB")
        yield from line.decode("ascii").split()


def directive(iterator):
    words = []
    for word in iterator:
        if word == "$end":
            return words
        words.append(word)
        if len(words) > 65536:
            raise ValueError("VCD directive too large")
    raise ValueError("Unterminated VCD directive")


def build(source, destination, cancel=None):
    """Publish a complete index atomically. Source identity is checked twice."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=destination.parent, suffix=".sqlite")
    os.close(fd)
    try:
        with closing(sqlite3.connect(tmp)) as db, source.path.open("rb") as stream:
            if cancel is not None:
                db.set_progress_handler(lambda: int(cancel.is_set()), 10000)
            source.check(stream)
            db.executescript("""
                CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE signals(id INTEGER PRIMARY KEY, code TEXT, name TEXT, width INTEGER, type TEXT);
                CREATE TABLE changes(code TEXT, t BLOB, value TEXT, epoch INTEGER);
                CREATE TABLE epochs(epoch INTEGER PRIMARY KEY, t BLOB, enabled INTEGER);
                INSERT INTO epochs VALUES(0,0,1);
            """)
            it = iter(tokens(stream, cancel))
            scope, codes, count, scale, scale_raw = [], set(), 0, "unknown", ""
            for token in it:
                if token == "$scope":
                    parts = directive(it)
                    if len(parts) != 2:
                        raise ValueError("Invalid VCD scope")
                    if len(parts[1]) > 256:
                        raise ValueError("VCD scope name exceeds limit")
                    scope.append(parts[1])
                    if len(scope) > 128:
                        raise ValueError("VCD scope depth exceeded")
                elif token == "$upscope":
                    directive(it)
                    if not scope:
                        raise ValueError("Invalid VCD scope")
                    scope.pop()
                elif token == "$var":
                    parts = directive(it)
                    if len(parts) < 4 or not parts[1].isdigit():
                        raise ValueError("Invalid VCD variable")
                    kind, width, code, name = parts[:4]
                    if len(parts) > 4:
                        suffix = "".join(parts[4:])
                        if not re.fullmatch(r"\[-?\d{1,9}(?::-?\d{1,9})?\]", suffix):
                            raise ValueError("Invalid VCD variable range")
                        name += suffix
                        if len(name) > 1024:
                            raise ValueError("VCD identifier exceeds limit")
                    if len(code) > 128 or len(name) > 1024:
                        raise ValueError("VCD identifier exceeds limit")
                    width = int(width)
                    if not 1 <= width <= 65536:
                        raise ValueError("VCD width exceeds limit")
                    count += 1
                    if count > MAX_SIGNALS:
                        raise ValueError("VCD signal count exceeds limit")
                    codes.add(code)
                    db.execute("INSERT INTO signals VALUES(?,?,?,?,?)",
                               (count, code, ".".join([*scope, name]), width, kind))
                elif token == "$timescale":
                    scale_raw = " ".join(directive(it))
                    match = re.fullmatch(r"([0-9]{1,12})\s*(fs|ps|ns|us|ms|s)", scale_raw)
                    scale = (str(int(match[1])) + match[2]) if match and int(match[1]) else "unknown"
                elif token == "$enddefinitions":
                    directive(it)
                    break
                elif token.startswith("$"):
                    directive(it)
                else:
                    raise ValueError("Invalid VCD header")
            else:
                raise ValueError("Missing VCD enddefinitions")
            time, batch, epoch, enabled = 0, [], 0, True
            for token in it:
                if token.startswith("#"):
                    if not re.fullmatch(r"#[0-9]{1,%d}" % TIME_DIGITS, token):
                        raise ValueError("Invalid VCD time")
                    new_time = int(token[1:])
                    if not time <= new_time <= MAX_TIME:
                        raise ValueError("VCD time out of range or unordered")
                    time = new_time
                elif token in ("$dumpon", "$dumpoff"):
                    enabled = token == "$dumpon"
                    epoch += 1
                    db.execute("INSERT INTO epochs VALUES(?,?,?)", (epoch, _sql_tick(time), int(enabled)))
                elif token in ("$dumpvars", "$dumpall", "$end"):
                    continue
                elif token.startswith("$"):
                    directive(it)
                else:
                    if token[0] in "01xXzZ":
                        value, code = token[0].lower(), token[1:]
                    elif token[0] in "bB":
                        value, code = token[1:].lower(), next(it, "")
                        if not re.fullmatch("[01xz]+", value):
                            raise ValueError("Invalid VCD vector")
                    elif token[0] in "rR":
                        number = token[1:]
                        code = next(it, "")
                        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", number):
                            raise ValueError("Invalid VCD real value")
                        # Preserve the exact source representation for display.
                        value = "r:" + number
                    elif token[0] in "sS":
                        # Preserve the raw string value; it is not a logic value and is shown as unknown.
                        value, code = "s:" + token[1:], next(it, "")
                    else:
                        raise ValueError("Unsupported VCD value")
                    if code not in codes:
                        raise ValueError("Unknown VCD identifier")
                    if len(value) > 65536:
                        raise ValueError("VCD value exceeds limit")
                    if not enabled:
                        continue
                    batch.append((code, _sql_tick(time), value, epoch))
                    if len(batch) >= 8192:
                        db.executemany("INSERT INTO changes VALUES(?,?,?,?)", batch)
                        batch.clear()
            db.executemany("INSERT INTO changes VALUES(?,?,?,?)", batch)
            db.execute("CREATE INDEX change_lookup ON changes(code,t)")
            db.execute("CREATE INDEX change_epoch_lookup ON changes(code,epoch,t)")
            db.execute("CREATE INDEX epoch_time ON epochs(t,epoch)")
            db.execute("CREATE INDEX signal_name ON signals(name)")
            # Trigram lookup narrows substring searches while LIKE retains
            # literal matching rules. Older SQLite builds may lack it.
            search_index = False
            try:
                db.execute("CREATE VIRTUAL TABLE signal_search USING fts5(name, content='signals', "
                           "content_rowid='id', tokenize='trigram')")
            except sqlite3.OperationalError as exc:
                if not any(message in str(exc).lower() for message in ("no such module", "no such tokenizer")):
                    raise
            else:
                db.execute("INSERT INTO signal_search(signal_search) VALUES('rebuild')")
                search_index = True
            db.executemany("INSERT INTO meta VALUES(?,?)",
                           [("hash", source.hash), ("scale", scale), ("scaleRaw", scale_raw), ("end", str(time)),
                            ("signalSearchIndex", "trigram" if search_index else "like")])
            source.check(stream)
            if cancel and cancel.is_set():
                raise Canceled()
            db.commit()
        os.replace(tmp, destination)
    except sqlite3.OperationalError as exc:
        if cancel is not None and cancel.is_set():
            raise Canceled() from exc
        raise
    finally:
        Path(tmp).unlink(missing_ok=True)


def adjacent(path, signals, tick, direction):
    """Seek the nearest recorded transition using the per-code indexes."""
    if (not 1 <= len(signals) <= 32 or len(set(signals)) != len(signals)
            or any(type(s) is not int or not 1 <= s <= MAX_SIGNALS for s in signals)
            or type(tick) is not int or not -1 <= tick <= MAX_TIME + 1 or direction not in (-1, 1)):
        raise ValueError("Invalid waveform seek")
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        codes = set()
        for sid in signals:
            row = db.execute("SELECT code FROM signals WHERE id=?", (sid,)).fetchone()
            if row is None:
                raise ValueError("Unknown signal")
            codes.add(row[0])
        # The cursors outside the recorded range have no adjacent event.
        if direction > 0 and tick >= MAX_TIME or direction < 0 and tick <= 0:
            return None
        bound = _sql_tick(min(MAX_TIME, max(-1, tick)) if direction > 0 else min(MAX_TIME, tick - 1))
        op, order = (">", "ASC") if direction > 0 else ("<=", "DESC")
        candidates = []
        for code in codes:
            row = db.execute(f"SELECT t FROM changes WHERE code=? AND t{op}? ORDER BY t {order} LIMIT 1",
                             (code, bound)).fetchone()
            if row:
                candidates.append(int(row[0]))
        row = db.execute(f"SELECT t FROM epochs WHERE epoch>0 AND t{op}? ORDER BY t {order} LIMIT 1",
                         (bound,)).fetchone()
        if row:
            candidates.append(int(row[0]))
        return (min(candidates) if direction > 0 else max(candidates)) if candidates else None


def query(path, *, search="", offset=0, after=None, signals=(), start=0, end=0, half_open=False):
    # Default window is closed [start,end] (the viewer API contract, point queries use start==end).
    # half_open=True gives the spec's [start,end): a change at tick `end` is excluded.
    if (not 0 <= offset <= MAX_SIGNALS or len(search) > 256 or len(signals) > 32
            or after is not None and (type(after) is not int or not 0 <= after <= MAX_SIGNALS or offset != 0)
            or len(set(signals)) != len(signals) or any(not 1 <= s <= MAX_SIGNALS for s in signals)
            or not 0 <= start <= end <= MAX_TIME):
        raise ValueError("Invalid waveform window")
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        meta = dict(db.execute("SELECT key,value FROM meta"))
        record_end = int(meta["end"])
        if not signals:
            # Escape LIKE metacharacters in user input.
            pattern = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            indexed = meta.get("signalSearchIndex") == "trigram" and bool(re.fullmatch(r"[A-Za-z0-9_.$]{3,256}", search))
            source = ("signal_search JOIN signals ON signals.id=signal_search.rowid "
                      "WHERE signal_search MATCH ? AND signals.name LIKE ? ESCAPE '\\'"
                      if indexed else "signals WHERE signals.name LIKE ? ESCAPE '\\'")
            params = ('"' + search + '"', pattern) if indexed else (pattern,)
            select = "SELECT signals.id,signals.name,width,type FROM " + source
            # Ordering by the FTS rowid lets SQLite stream the first page
            # without sorting every matching signal in a broad search.
            key = "signal_search.rowid" if indexed else "signals.id"
            if after is None:
                rows = db.execute(select + " ORDER BY " + key + " LIMIT 101 OFFSET ?", (*params, offset)).fetchall()
            else:
                rows = db.execute(select + " AND " + key + ">? ORDER BY " + key + " LIMIT 101", (*params, after)).fetchall()
            return dict(meta=meta, signals=[dict(id=r[0], name=r[1], width=r[2], type=r[3]) for r in rows[:100]],
                        nextOffset=offset + 100 if len(rows) > 100 and after is None else None,
                        nextAfter=rows[99][0] if len(rows) > 100 else None)
        result, remaining, budget, truncated = [], MAX_EVENTS, MAX_WINDOW_BYTES, False
        # Reset epochs are shared by all lanes. Read them once and replay lazily;
        # a window can consume at most MAX_EVENTS events plus one cutoff event.
        lower = _sql_tick(start)
        upper = _sql_tick(end - 1 if half_open else end)
        prior_epoch = db.execute("SELECT epoch FROM epochs WHERE t<? ORDER BY t DESC,epoch DESC LIMIT 1",
                                 (lower,)).fetchone()
        prior_epoch = prior_epoch[0] if prior_epoch else 0
        epoch_rows = db.execute("""SELECT t,NULL,epoch,0,0 FROM epochs
            WHERE epoch>0 AND t>=? AND t<=? ORDER BY t,epoch LIMIT ?""", (lower, upper, MAX_EVENTS + 1))
        epoch_cache = []
        # VCD declarations can alias the same identifier code. Reuse a complete
        # scan for aliases when it fits their remaining share of the window.
        # Budget accounting remains per displayed lane.
        code_windows = {}
        def shared_epochs():
            i = 0
            while True:
                if i == len(epoch_cache):
                    item = epoch_rows.fetchone()
                    if item is None:
                        return
                    epoch_cache.append(item)
                yield epoch_cache[i]
                i += 1
        for position, sid in enumerate(signals):
            # Reserve a share for every remaining lane. Unused capacity is
            # carried forward, so a dense early signal cannot starve later ones.
            lanes_left = len(signals) - position
            lane_events = remaining // lanes_left
            lane_bytes = budget // lanes_left
            starting_lane_bytes = lane_bytes
            row = db.execute("SELECT code,name,width FROM signals WHERE id=?", (sid,)).fetchone()
            if row is None:
                raise ValueError("Unknown signal")
            code, name, width = row
            cached = code_windows.get(code)
            if cached is not None:
                initial, changes, size = cached
                if len(changes) <= lane_events and size <= lane_bytes:
                    remaining -= len(changes)
                    budget -= size
                    unobserved_from = max(start, record_end + 1) if (end - 1 if half_open else end) > record_end else None
                    result.append(dict(id=sid, name=name, width=width, initial=initial,
                                       changes=changes, validBefore=None, unobservedFrom=unobserved_from))
                    continue
            prior = db.execute("""SELECT value FROM changes INDEXED BY change_epoch_lookup
                WHERE code=? AND epoch=? AND t<? ORDER BY t DESC,rowid DESC LIMIT 1""",
                (code, prior_epoch, lower)).fetchone()
            initial = prior[0] if prior and start <= record_end else None
            initial_dropped = False
            if initial:
                if len(initial) > lane_bytes:
                    initial, truncated, initial_dropped = None, True, True
                else:
                    budget -= len(initial)
                    lane_bytes -= len(initial)
            changes, valid_before = [], None
            # Stream two indexed scans. Sorting a UNION before LIMIT would
            # materialize the entire window even when only a few events fit.
            # Within a timestamp epochs increase in source insertion order.
            changes_cursor = db.execute("""SELECT t,value,epoch,1,rowid FROM changes
                WHERE code=? AND t>=? AND t<=? ORDER BY t,rowid""", (code, lower, upper))
            order = lambda row: (int(row[0]), row[2], row[3], row[4])
            for time, value, _, _, _ in merge(changes_cursor, shared_epochs(), key=order):
                time = int(time)
                size = len(value) if value is not None else 0
                if len(changes) >= lane_events or size > lane_bytes:
                    truncated = True
                    # The omitted event may share a tick with a returned
                    # event. No value at or after this tick is authoritative.
                    valid_before = time
                    break
                changes.append((time, value))
                budget -= size
                lane_bytes -= size
            remaining -= len(changes)
            if valid_before is None and not initial_dropped:
                size = starting_lane_bytes - lane_bytes
                code_windows[code] = initial, changes, size
            unobserved_from = max(start, record_end + 1) if (end - 1 if half_open else end) > record_end else None
            result.append(dict(id=sid, name=name, width=width, initial=initial,
                               changes=changes, validBefore=valid_before, unobservedFrom=unobserved_from))
        return dict(meta=meta, signals=result, start=start, end=end, truncated=truncated, recordEnd=record_end)


class Jobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = OrderedDict()

    def start(self, source, folder, retry=False):
        key = str(Path(folder) / ("wave-v5-" + source.hash + ".sqlite"))
        with self.lock:
            if Path(key).is_file():
                return "ready", Path(key)
            job = self.jobs.get(key)
            if job and job["state"] == "running":
                return "running", None
            if job and job["state"] in ("failed", "canceled") and not retry:
                return job["state"], None
            if any(j["state"] == "running" for j in self.jobs.values()):
                return "busy", None
            job = {"state": "running", "cancel": threading.Event()}
            self.jobs[key] = job
            self.jobs.move_to_end(key)
            while len(self.jobs) > 8:
                self.jobs.popitem(last=False)
            def worker():
                try:
                    build(source, key, job["cancel"])
                    state = "ready"
                except Canceled:
                    state = "canceled"
                except Exception:
                    # SQLite progress cancellation raises OperationalError.
                    state = "canceled" if job["cancel"].is_set() else "failed"
                with self.lock:
                    job["state"] = state
            threading.Thread(target=worker, daemon=True, name="sael-vcd-index").start()
            return "running", None

    def status(self, source, folder):
        key = str(Path(folder) / ("wave-v5-" + source.hash + ".sqlite"))
        with self.lock:
            return self.jobs.get(key, {}).get("state", "missing")

    def cancel(self, source, folder):
        key = str(Path(folder) / ("wave-v5-" + source.hash + ".sqlite"))
        with self.lock:
            job = self.jobs.get(key)
            if not job or job["state"] != "running":
                raise ValueError("Waveform index is not running")
            job["cancel"].set()


jobs = Jobs()
