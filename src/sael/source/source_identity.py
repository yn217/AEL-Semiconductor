"""Persistent Source IDs and deterministic cross-revision correspondence (SEC-003).

Matching never uses AI or similarity scores to confirm identity. Anything that is not
a unique exact/keyed match with consistent context stays PROPOSED/AMBIGUOUS/UNRESOLVED.
"""
import hashlib
import json
import re
import sqlite3
import sys
import time
import tracemalloc
import uuid

ALGORITHM = "candidate-1"
MAX_CANDIDATES = 1000
RELATIONS = ("UNCHANGED", "MOVED", "MODIFIED", "ADDED", "DELETED", "SPLIT", "MERGED", "AMBIGUOUS", "UNRESOLVED")
START, END, UNKNOWN = "<start>", "<end>", "<unknown>"

SCHEMA = """
CREATE TABLE IF NOT EXISTS revisions(
  document_id TEXT NOT NULL, revision_id TEXT NOT NULL, manifest_digest TEXT NOT NULL,
  source_hash TEXT NOT NULL, parser_digest TEXT NOT NULL, committed_at REAL NOT NULL,
  PRIMARY KEY(document_id, revision_id, manifest_digest));
CREATE TABLE IF NOT EXISTS sources(
  source_id TEXT PRIMARY KEY, document_id TEXT NOT NULL, kind TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('ACTIVE','TOMBSTONE','SPLIT','MERGED')),
  created_revision TEXT NOT NULL, closed_revision TEXT);
CREATE TABLE IF NOT EXISTS occurrences(
  occurrence_id TEXT PRIMARY KEY, document_id TEXT NOT NULL, revision_id TEXT NOT NULL,
  manifest_digest TEXT NOT NULL, local_id TEXT NOT NULL, source_id TEXT REFERENCES sources(source_id),
  kind TEXT NOT NULL, locator TEXT NOT NULL, content_hash TEXT NOT NULL, norm_hash TEXT NOT NULL,
  parent_local TEXT, prev_local TEXT, next_local TEXT, key TEXT, context_hash TEXT, text TEXT,
  UNIQUE(document_id, revision_id, manifest_digest, local_id));
CREATE INDEX IF NOT EXISTS occ_source ON occurrences(source_id);
CREATE INDEX IF NOT EXISTS occ_source_revision ON occurrences(source_id,revision_id,manifest_digest);
CREATE INDEX IF NOT EXISTS occ_revision ON occurrences(document_id,revision_id,manifest_digest);
CREATE TABLE IF NOT EXISTS occurrence_media(
  occurrence_id TEXT PRIMARY KEY REFERENCES occurrences(occurrence_id), image_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lineage(
  lineage_id INTEGER PRIMARY KEY AUTOINCREMENT, document_id TEXT NOT NULL,
  from_occurrence TEXT, to_occurrence TEXT, relation TEXT NOT NULL, decision TEXT NOT NULL,
  algorithm_version TEXT NOT NULL, evidence TEXT NOT NULL, decided_by TEXT NOT NULL,
  decided_at REAL NOT NULL, supersedes INTEGER);
CREATE INDEX IF NOT EXISTS lineage_from ON lineage(from_occurrence);
CREATE INDEX IF NOT EXISTS lineage_to ON lineage(to_occurrence,decision);
CREATE INDEX IF NOT EXISTS lineage_supersedes ON lineage(supersedes);
CREATE TABLE IF NOT EXISTS lineage_targets(
  lineage_id INTEGER PRIMARY KEY REFERENCES lineage(lineage_id), document_id TEXT NOT NULL,
  revision_id TEXT NOT NULL, manifest_digest TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS lineage_target_revision ON lineage_targets(document_id,revision_id,manifest_digest);
CREATE TABLE IF NOT EXISTS anchor_links(
  anchor_id TEXT NOT NULL, occurrence_id TEXT NOT NULL REFERENCES occurrences(occurrence_id),
  PRIMARY KEY(anchor_id, occurrence_id));
CREATE TABLE IF NOT EXISTS anchor_ranges(
  anchor_id TEXT NOT NULL, occurrence_id TEXT NOT NULL, span_json TEXT NOT NULL,
  relative_start INTEGER NOT NULL, relative_end INTEGER NOT NULL, text_hash TEXT NOT NULL,
  element_raw_hash TEXT NOT NULL,
  PRIMARY KEY(anchor_id, occurrence_id),
  FOREIGN KEY(anchor_id, occurrence_id) REFERENCES anchor_links(anchor_id, occurrence_id));
"""


class Conflict(Exception):
    pass


def normalize_text(text):
    return re.sub(r"\s+", " ", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def hash_text(text):
    raw = hashlib.sha256(text.encode("utf-8")).hexdigest()
    norm = hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()
    return raw, norm


def element(local_id, kind, text, locator, parent=None, prev=None, next=None, key=None, context=None, content_hash=None, span=None):
    """Build an element record. Non-text content (figures) passes its own content_hash.
    span: optional (rowspan, colspan) of a table cell; a change is a context change needing review."""
    raw, norm = hash_text(text)
    if content_hash is not None:
        raw = norm = content_hash
    ctx = None
    if context or span is not None:
        ctx = hash_text(json.dumps([context or "", list(span) if span is not None else None]))[0]
    return dict(local_id=local_id, kind=kind, locator=locator, content_hash=raw, norm_hash=norm, parent=parent,
                prev=prev, next=next, key=key, context_hash=ctx, text=text)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def bind_lineage(db, cursor, document_id, revision):
    db.execute('INSERT INTO lineage_targets VALUES(?,?,?,?)', (cursor.lastrowid, document_id, *revision))


def manifest_digest(elements, *, legacy=False):
    # A parser can move an anchor without changing its text. Include location
    # and correspondence inputs so that a cached occurrence cannot be reused
    # for a different structural manifest.
    structure = ["structure-v2", [[e["local_id"], e["kind"], e["content_hash"], e["parent"],
                                     e["locator"], e["prev"], e["next"], e["key"], e["context_hash"]]
                                    for e in elements]]
    bindings = {e.get("parser_binding") for e in elements}
    if not legacy and bindings - {None}:
        if len(bindings) != 1 or None in bindings:
            raise Conflict("mixed parser bindings")
        structure.extend(["parser-binding-v1", bindings.pop()])
    return _digest(structure)


def _depths(elements):
    by_id = {e["local_id"]: e for e in elements}
    depth = {}
    for e in elements:
        chain, visiting, cur = [], set(), e
        while cur is not None and cur["local_id"] not in depth:
            if cur["local_id"] in visiting:
                raise Conflict("parent cycle at " + cur["local_id"])
            chain.append(cur["local_id"])
            visiting.add(cur["local_id"])
            cur = by_id.get(cur["parent"])
        base = depth[cur["local_id"]] if cur is not None else -1
        for lid in reversed(chain):
            base += 1
            depth[lid] = base
    return depth


def _validate(elements, label):
    seen = set()
    for e in elements:
        if e["local_id"] in seen:
            raise Conflict("duplicate local id in %s: %s" % (label, e["local_id"]))
        seen.add(e["local_id"])
    for e in elements:
        if e["parent"] is not None and e["parent"] not in seen:
            raise Conflict("dangling parent in %s: %s" % (label, e["parent"]))
        for side in ("prev", "next"):
            if e[side] is not None and e[side] not in seen:
                raise Conflict("dangling %s in %s: %s" % (side, label, e[side]))
    by_id = {e["local_id"]: e for e in elements}
    for side in ("prev", "next"):
        finished = set()
        for e in elements:
            visiting, current = set(), e["local_id"]
            while current is not None and current not in finished:
                if current in visiting:
                    raise Conflict("%s cycle in %s: %s" % (side, label, current))
                visiting.add(current)
                current = by_id[current][side]
            finished.update(visiting)


def match_revisions(old, new, max_candidates=MAX_CANDIDATES):
    """Return one entry per correspondence; every old and new element appears in exactly one entry."""
    _validate(old, "old")
    _validate(new, "new")
    old_by = {e["local_id"]: e for e in old}
    new_by = {e["local_id"]: e for e in new}
    old_depth, new_depth = _depths(old), _depths(new)
    fwd, back = {}, {}
    entries = []
    done_old, done_new = set(), set()

    def emit(relation, decision, frm, to, evidence, **extra):
        for f in frm:
            done_old.add(f)
        for t in to:
            done_new.add(t)
        entries.append(dict(relation=relation, decision=decision, **{"from": list(frm), "to": list(to)},
                            evidence=list(evidence), **extra))

    def pair(o, n, decision, evidence, relation=None):
        same_raw = o["content_hash"] == n["content_hash"]
        same_norm = o["norm_hash"] == n["norm_hash"]
        ev = list(evidence)
        if same_raw:
            rel = "MOVED" if o["locator"] != n["locator"] else "UNCHANGED"
        elif same_norm:
            rel = "MOVED" if o["locator"] != n["locator"] else "UNCHANGED"
            ev.append("normalized_only_difference")
        else:
            rel = "MODIFIED"
        if relation:
            rel = relation
        review = (not same_norm) or o["context_hash"] != n["context_hash"]
        if o["context_hash"] != n["context_hash"]:
            ev.append("context_changed")
        # Proposed correspondences cannot serve as identity anchors for their
        # descendants or neighbors until a reviewer confirms them.
        if decision == "AUTO_CONFIRMED":
            fwd[o["local_id"]] = n["local_id"]
            back[n["local_id"]] = o["local_id"]
        emit(rel, decision, [o["local_id"]], [n["local_id"]], ev, rawChanged=not same_raw, meaningReview=review)

    def ambiguous(os_, ns_, evidence, relation="AMBIGUOUS"):
        emit(relation, "PROPOSED", [o["local_id"] for o in os_], [n["local_id"] for n in ns_], evidence,
             rawChanged=True, meaningReview=True)

    def neighbor_ok(o, n):
        def side(x, y):
            if x is None and y is None:
                return True
            if x is None or y is None:
                return None
            return old_by[x]["norm_hash"] == new_by[y]["norm_hash"]
        results = [side(o["prev"], n["prev"]), side(o["next"], n["next"])]
        return any(r is True for r in results) or not any(r is False for r in results)

    def parent_context_ok(o, n):
        a, b = o["parent"], n["parent"]
        while a is not None and b is not None:
            if fwd.get(a) != b:
                return False
            x, y = old_by[a], new_by[b]
            if x["kind"] != y["kind"] or not (x["norm_hash"] == y["norm_hash"]
                    or x["key"] is not None and x["key"] == y["key"]):
                return False
            a, b = x["parent"], y["parent"]
        return a is None and b is None

    # 1. explicit keys (stable IDs, table row keys, figure titles)
    keyed_old, keyed_new = {}, {}
    for e in old:
        if e["key"] is not None:
            keyed_old.setdefault(e["key"], []).append(e)
    for e in new:
        if e["key"] is not None:
            keyed_new.setdefault(e["key"], []).append(e)
    def key_depth(key):
        return (min(old_depth[e["local_id"]] for e in keyed_old[key]), key)

    for key in sorted(set(keyed_old) & set(keyed_new), key=key_depth):
        os_, ns_ = keyed_old[key], keyed_new[key]
        if len(os_) == 1 and len(ns_) == 1 and os_[0]["kind"] == ns_[0]["kind"]:
            o, n = os_[0], ns_[0]
            same = o["content_hash"] == n["content_hash"] or o["norm_hash"] == n["norm_hash"]
            context_ok = (parent_context_ok(o, n) and neighbor_ok(o, n)
                          and o["context_hash"] == n["context_hash"])
            pair(o, n, "AUTO_CONFIRMED" if same and context_ok else "PROPOSED",
                 ["explicit_key"] + ([] if context_ok else ["context_changed"]))
        elif len(os_) * len(ns_) > max_candidates:
            ambiguous(os_, ns_, ["TRUNCATED", "key_conflict"], "UNRESOLVED")
        else:
            reason = "kind_mismatch" if len({e["kind"] for e in os_ + ns_}) > 1 and len(os_) == len(ns_) == 1 else "duplicate_key"
            ambiguous(os_, ns_, ["key_conflict", reason])

    # 2. exact content, parents first
    # Bucket once: scanning both manifests at every depth becomes expensive
    # for deeply nested specifications.
    old_levels, new_levels = {}, {}
    for e in old:
        if e["local_id"] not in done_old:
            old_levels.setdefault(old_depth[e["local_id"]], []).append(e)
    for e in new:
        if e["local_id"] not in done_new:
            new_levels.setdefault(new_depth[e["local_id"]], []).append(e)
    for depth in sorted(old_levels.keys() | new_levels.keys()):
        groups = {}
        for e in old_levels.get(depth, ()):
            if e["local_id"] not in done_old:
                groups.setdefault((e["kind"], e["norm_hash"]), ([], []))[0].append(e)
        for e in new_levels.get(depth, ()):
            if e["local_id"] not in done_new:
                groups.setdefault((e["kind"], e["norm_hash"]), ([], []))[1].append(e)
        for gkey in sorted(groups):
            os_, ns_ = groups[gkey]
            if not os_ or not ns_:
                continue
            if len(os_) > max_candidates or len(ns_) > max_candidates:
                ambiguous(os_, ns_, ["TRUNCATED", "candidate_limit"], "UNRESOLVED")
                continue
            sub = {}
            for o in os_:
                p = o["parent"]
                sub.setdefault(None if p is None else fwd.get(p, UNKNOWN), ([], []))[0].append(o)
            for n in ns_:
                sub.setdefault(n["parent"], ([], []))[1].append(n)
            for skey in sorted(sub, key=lambda s: (s is not None, str(s))):
                so, sn = sub[skey]
                if not so or not sn:
                    continue
                if skey == UNKNOWN:
                    ambiguous(so, sn, ["parent_unmatched"])
                elif len(so) == 1 and len(sn) == 1:
                    ok = neighbor_ok(so[0], sn[0])
                    ev = ["unique_exact_content"] + (["matched_parent"] if skey is not None else [])
                    if ok:
                        pair(so[0], sn[0], "AUTO_CONFIRMED", ev + ["matched_neighbors"])
                    else:
                        pair(so[0], sn[0], "PROPOSED", ev + ["neighbors_differ"])
                else:
                    ambiguous(so, sn, ["duplicate_content", "context_not_distinguishing"])

    # 3. cross-depth unique exact content: reparented, never auto-confirmed
    rest_old = {}
    rest_new = {}
    for e in old:
        if e["local_id"] not in done_old:
            rest_old.setdefault((e["kind"], e["norm_hash"]), []).append(e)
    for e in new:
        if e["local_id"] not in done_new:
            rest_new.setdefault((e["kind"], e["norm_hash"]), []).append(e)
    for gkey in sorted(set(rest_old) & set(rest_new)):
        os_, ns_ = rest_old[gkey], rest_new[gkey]
        if len(os_) == 1 and len(ns_) == 1:
            pair(os_[0], ns_[0], "PROPOSED", ["unique_exact_content", "parent_changed"], "MOVED")
        else:
            ambiguous(os_, ns_, ["duplicate_content", "parent_changed"])

    # 4. structural slots for changed content
    # Matches are fixed while slots are constructed. Cache the nearest matched
    # neighbor along each chain so long runs of edits do not cause quadratic walks.
    anchor_cache = {}

    def nearest(element, step, side, elements, matched):
        cur = element[step]
        walked = []
        while cur is not None and cur not in matched:
            key = (side, step, cur)
            if key in anchor_cache:
                value = anchor_cache[key]
                break
            walked.append(key)
            cur = elements[cur][step]
        else:
            value = (END if step == "next" else START) if cur is None else (matched[cur] if side == "old" else cur)
        for key in walked:
            anchor_cache[key] = value
        return value

    def old_anchor(o, step):
        return nearest(o, step, "old", old_by, fwd)

    def new_anchor(n, step):
        return nearest(n, step, "new", new_by, back)

    def old_slot(o):
        p = o["parent"]
        return (o["kind"], None if p is None else fwd.get(p, UNKNOWN), old_anchor(o, "prev"), old_anchor(o, "next"))

    def new_slot(n):
        return (n["kind"], n["parent"], new_anchor(n, "prev"), new_anchor(n, "next"))

    slots = {}
    for e in old:
        if e["local_id"] not in done_old:
            slots.setdefault(old_slot(e), ([], []))[0].append(e)
    for e in new:
        if e["local_id"] not in done_new:
            slots.setdefault(new_slot(e), ([], []))[1].append(e)
    for skey in sorted(slots, key=str):
        os_, ns_ = slots[skey]
        if not os_ or not ns_ or any(e["local_id"] in done_old for e in os_) or any(e["local_id"] in done_new for e in ns_):
            continue
        if len(os_) > max_candidates or len(ns_) > max_candidates:
            ambiguous(os_, ns_, ["TRUNCATED", "candidate_limit"], "UNRESOLVED")
        elif len(os_) == 1 and len(ns_) == 1 and skey[1] != UNKNOWN:
            pair(os_[0], ns_[0], "PROPOSED", ["same_structural_slot"])
        elif len(os_) == 1 and len(ns_) > 1 and _squash(os_[0]) == "".join(_squash(n) for n in ns_) and _squash(os_[0]):
            emit("SPLIT", "PROPOSED", [os_[0]["local_id"]], [n["local_id"] for n in ns_], ["concatenated_text_equal"],
                 rawChanged=True, meaningReview=True)
        elif len(ns_) == 1 and len(os_) > 1 and _squash(ns_[0]) == "".join(_squash(o) for o in os_) and _squash(ns_[0]):
            emit("MERGED", "PROPOSED", [o["local_id"] for o in os_], [ns_[0]["local_id"]], ["concatenated_text_equal"],
                 rawChanged=True, meaningReview=True)
        else:
            ambiguous(os_, ns_, ["same_structural_slot", "not_one_to_one"])

    for e in old:
        if e["local_id"] not in done_old:
            emit("DELETED", "AUTO_CONFIRMED", [e["local_id"]], [], ["no_counterpart"], rawChanged=True, meaningReview=True)
    for e in new:
        if e["local_id"] not in done_new:
            emit("ADDED", "AUTO_CONFIRMED", [], [e["local_id"]], ["no_counterpart"], rawChanged=True, meaningReview=True)
    check_mapping(old, new, entries)
    return entries


def _squash(e):
    return re.sub(r"\s+", "", e["text"] or "")


def check_mapping(old, new, entries):
    """Every element accounted for once; confirmed correspondences are one-to-one."""
    seen_old, seen_new = {}, {}
    for i, entry in enumerate(entries):
        if entry["relation"] not in RELATIONS:
            raise Conflict("unknown relation " + entry["relation"])
        for side, seen in (("from", seen_old), ("to", seen_new)):
            for lid in entry[side]:
                if lid in seen:
                    raise Conflict("element %s mapped twice" % lid)
                seen[lid] = i
    if set(seen_old) != {e["local_id"] for e in old} or set(seen_new) != {e["local_id"] for e in new}:
        raise Conflict("unaccounted elements in mapping")


def summarize(entries):
    counts = {}
    for e in entries:
        counts[e["relation"]] = counts.get(e["relation"], 0) + 1
    pending = sum(1 for e in entries if e["decision"] == "PROPOSED")
    return dict(relations=counts, pending=pending, total=len(entries))


def measure(old, new):
    tracemalloc.start()
    t = time.perf_counter()
    entries = match_revisions(old, new)
    elapsed = time.perf_counter() - t
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    s = summarize(entries)
    s.update(seconds=elapsed, peakPythonBytes=peak, oldCount=len(old), newCount=len(new), candidateCount=s["pending"],
             peakRssBytes=peak_rss_bytes())
    return s


def peak_rss_bytes():
    """Process peak resident set size, or None when the OS gives no way to read it."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            c = Counters()
            c.cb = ctypes.sizeof(c)
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return None
            return int(c.PeakWorkingSetSize)
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(peak if sys.platform == "darwin" else peak * 1024)
    except Exception:
        return None


def score(entries, truth):
    """truth: {old_local: new_local, None (deleted) or "HOLD" (correct answer is to keep pending)}. Confirmed pairs only count toward error."""
    confirmed = {}
    for e in entries:
        if e["decision"] in ("AUTO_CONFIRMED", "HUMAN_CONFIRMED") and len(e["from"]) == 1 and len(e["to"]) == 1:
            confirmed[e["from"][0]] = e["to"][0]
    wrong = sum(1 for o, n in confirmed.items() if truth.get(o) != n)
    expected = {o for o, n in truth.items() if n is not None and n != "HOLD"}
    right = sum(1 for o in expected if confirmed.get(o) == truth[o])
    unresolved = sum(1 for e in entries if e["decision"] == "PROPOSED")
    return dict(wrongCorrespondences=wrong, recall=right / len(expected) if expected else 1.0, unresolved=unresolved,
                errorRate=wrong / len(confirmed) if confirmed else 0.0)


def group_plan(db, document_id, revision, occurrence_id):
    """Build a revision-bound split/merge review without changing the ledger."""
    def rows(sql, args):
        return [dict(r) for r in db.execute(sql, args)]
    base = (document_id, *revision)
    query = ("SELECT l.lineage_id,l.from_occurrence,l.to_occurrence,l.relation,"
             "f.source_id,f.kind AS from_kind,f.content_hash AS from_hash,f.context_hash AS from_context,"
             "t.kind,t.content_hash AS to_hash,t.context_hash AS to_context,t.source_id AS to_source,"
             "substr(f.text,1,4001) AS from_text,substr(t.text,1,4001) AS to_text,s.status AS source_status "
             "FROM lineage l JOIN occurrences f ON f.occurrence_id=l.from_occurrence "
             "JOIN occurrences t ON t.occurrence_id=l.to_occurrence LEFT JOIN sources s ON s.source_id=f.source_id "
             "WHERE l.document_id=? AND t.revision_id=? AND t.manifest_digest=? AND l.decision='PROPOSED' "
             "AND NOT EXISTS (SELECT 1 FROM lineage n WHERE n.supersedes=l.lineage_id) ")
    selected = rows(query + 'AND t.occurrence_id=? AND l.relation IN (\'SPLIT\',\'MERGED\')', (*base, occurrence_id))
    if not selected or len({r['relation'] for r in selected}) != 1:
        raise Conflict('No unambiguous pending group')
    relation = selected[0]['relation']
    if relation == 'SPLIT':
        if len({r['from_occurrence'] for r in selected}) != 1:
            raise Conflict('Ambiguous split source')
        group = rows(query + "AND l.from_occurrence=? AND l.relation='SPLIT' ORDER BY l.lineage_id LIMIT 101",
                     (*base, selected[0]['from_occurrence']))
    else:
        group = rows(query + "AND l.to_occurrence=? AND l.relation='MERGED' ORDER BY l.lineage_id LIMIT 101",
                     (*base, occurrence_id))
    from_ids = {r['from_occurrence'] for r in group}
    to_ids = {r['to_occurrence'] for r in group}
    if (len(group) > 100 or len(group) < 2 or
            (relation == 'SPLIT' and (len(from_ids) != 1 or len(to_ids) != len(group))) or
            (relation == 'MERGED' and (len(to_ids) != 1 or len(from_ids) != len(group))) or
            any(r['to_source'] is not None or not r['source_id'] or r['source_status'] != 'ACTIVE' for r in group)):
        raise Conflict('Group is incomplete, ambiguous or already resolved')
    placeholders = ','.join('?' for _ in to_ids)
    competing = db.execute(f"SELECT 1 FROM lineage l WHERE l.to_occurrence IN ({placeholders}) "
        "AND l.decision='PROPOSED' AND NOT EXISTS (SELECT 1 FROM lineage n WHERE n.supersedes=l.lineage_id) "
        "AND l.relation<>? LIMIT 1", (*to_ids, relation)).fetchone()
    if competing:
        raise Conflict('Group has competing correspondence candidates')
    sources, targets = {}, {}
    for r in group:
        sources[r['from_occurrence']] = dict(occurrenceId=r['from_occurrence'], sourceId=r['source_id'],
            kind=r['from_kind'], text=(r['from_text'] or '')[:4000], textTruncated=len(r['from_text'] or '') > 4000)
        targets[r['to_occurrence']] = dict(occurrenceId=r['to_occurrence'], kind=r['kind'],
            text=(r['to_text'] or '')[:4000], textTruncated=len(r['to_text'] or '') > 4000)
    edges = [dict(lineageId=r['lineage_id'], **{'from': r['from_occurrence'], 'to': r['to_occurrence']}) for r in group]
    digest = _digest([document_id, revision, relation, group])
    return dict(relation=relation, sources=list(sources.values()), targets=list(targets.values()), edges=edges, digest=digest)


class SourceLedger:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path), timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def _new_id(self, prefix, table, column, reserved=None):
        while True:
            value = prefix + uuid.uuid4().hex
            if (not reserved or value not in reserved) and not self.db.execute(
                    "SELECT 1 FROM %s WHERE %s=?" % (table, column), (value,)).fetchone():
                return value

    def revision(self, document_id, revision_id, manifest):
        return self.db.execute("SELECT * FROM revisions WHERE document_id=? AND revision_id=? AND manifest_digest=?",
                               (document_id, revision_id, manifest)).fetchone()

    def elements(self, document_id, revision_id, manifest):
        rows = self.db.execute("SELECT * FROM occurrences WHERE document_id=? AND revision_id=? AND manifest_digest=? ORDER BY rowid",
                               (document_id, revision_id, manifest)).fetchall()
        return [dict(local_id=r["local_id"], kind=r["kind"], locator=json.loads(r["locator"]), content_hash=r["content_hash"],
                     norm_hash=r["norm_hash"], parent=r["parent_local"], prev=r["prev_local"], next=r["next_local"],
                     key=r["key"], context_hash=r["context_hash"], text=r["text"], source_id=r["source_id"]) for r in rows]

    def _tombstones(self, document_id):
        rows = self.db.execute(
            "SELECT s.source_id, s.kind, o.norm_hash FROM sources s JOIN occurrences o ON o.source_id=s.source_id "
            "WHERE s.document_id=? AND s.status IN ('TOMBSTONE','SPLIT','MERGED')", (document_id,)).fetchall()
        found = {}
        for r in rows:
            found.setdefault((r["kind"], r["norm_hash"]), set()).add(r["source_id"])
        return found

    def preview(self, document_id, new_revision, new_elements, source_hash, old_revision=None, max_candidates=MAX_CANDIDATES):
        """Compute a correspondence preview without writing. old_revision/new_revision = (revision_id, manifest_digest)."""
        old = []
        if old_revision is not None:
            if not self.revision(document_id, *old_revision):
                raise Conflict("old revision not committed")
            old = self.elements(document_id, *old_revision)
            if any(e["source_id"] is None for e in old):
                raise Conflict("old revision has unresolved occurrences; resolve them first")
        if manifest_digest(new_elements) != new_revision[1]:
            raise Conflict("new manifest digest does not match elements")
        entries = match_revisions(old, new_elements, max_candidates)
        tomb = self._tombstones(document_id)
        new_by = {e["local_id"]: e for e in new_elements}
        for entry in entries:
            if entry["relation"] == "ADDED":
                n = new_by[entry["to"][0]]
                candidates = sorted(tomb.get((n["kind"], n["norm_hash"]), ()))
                if candidates:
                    entry.update(relation="UNRESOLVED", decision="PROPOSED", evidence=["resurrection_candidate"],
                                 reviveCandidates=candidates)
        for i, entry in enumerate(entries):
            entry["index"] = i
        element_digest = _digest(new_elements)
        digest = _digest([old_revision, new_revision, source_hash, element_digest,
                          [[e["relation"], e["decision"], e["from"], e["to"]] for e in entries]])
        return dict(documentId=document_id, oldRevision=old_revision, newRevision=new_revision, newSourceHash=source_hash,
                    entries=entries, summary=summarize(entries), elementDigest=element_digest, digest=digest)

    def commit(self, preview, new_elements, current_source_hash, parser_digest="", decisions=None, actor="system", now=None,
               max_candidates=MAX_CANDIDATES):
        """Apply a preview atomically. A hash callback rechecks the source immediately before commit."""
        decisions = decisions or {}
        now = time.time() if now is None else now
        doc, new_rev, old_rev = preview["documentId"], tuple(preview["newRevision"]), preview["oldRevision"]
        old_rev = tuple(old_rev) if old_rev else None
        if not callable(current_source_hash) and current_source_hash != preview["newSourceHash"]:
            raise Conflict("source changed since preview; re-preview")
        db = self.db
        db.execute("BEGIN IMMEDIATE")
        try:
            hashes = db.execute("SELECT DISTINCT source_hash FROM revisions WHERE document_id=? AND revision_id=?",
                                (doc, new_rev[0])).fetchall()
            if any(r[0] != preview["newSourceHash"] for r in hashes):
                raise Conflict("revision already registered with a different source hash")
            existing = self.revision(doc, *new_rev)
            if existing:
                if (existing["source_hash"] != preview["newSourceHash"]
                        or manifest_digest(new_elements) != new_rev[1]
                        or parser_digest and existing["parser_digest"] != parser_digest):
                    raise Conflict("revision already committed with a different source hash")
                if callable(current_source_hash) and current_source_hash() != existing["source_hash"]:
                    raise Conflict("source changed since preview; re-preview")
                db.execute("ROLLBACK")
                return dict(reused=True)
            fresh = self.preview(doc, new_rev, new_elements, preview["newSourceHash"], old_rev, max_candidates)
            if _digest(fresh) != _digest(preview):
                raise Conflict("revision state changed since preview; re-preview")
            old_by = {e["local_id"]: e for e in self.elements(doc, *old_rev)} if old_rev else {}
            new_by = {e["local_id"]: e for e in new_elements}
            occ, reserved = {}, set()
            for e in new_elements:
                oid = self._new_id("OCC-", "occurrences", "occurrence_id", reserved)
                reserved.add(oid)
                occ[e["local_id"]] = oid
            old_occ = dict(self.db.execute(
                "SELECT local_id, occurrence_id FROM occurrences "
                "WHERE document_id=? AND revision_id=? AND manifest_digest=?", (doc, *old_rev))) if old_rev else {}
            source_of = {}

            def new_source(local):
                sid = self._new_id("SRC-", "sources", "source_id")
                db.execute("INSERT INTO sources VALUES(?,?,?,?,?,NULL)", (sid, doc, new_by[local]["kind"], "ACTIVE", new_rev[0]))
                return sid

            def lineage(frm, to, relation, decision, evidence, by=actor):
                cursor = db.execute("INSERT INTO lineage(document_id,from_occurrence,to_occurrence,relation,decision,algorithm_version,"
                           "evidence,decided_by,decided_at) VALUES(?,?,?,?,?,?,?,?,?)",
                           (doc, frm, to, relation, decision, ALGORITHM, json.dumps(evidence), by, now))
                bind_lineage(db, cursor, doc, new_rev)

            def close(sid, status):
                db.execute("UPDATE sources SET status=?, closed_revision=? WHERE source_id=?", (status, new_rev[0], sid))

            for entry in preview["entries"]:
                rel, dec, frm, to, ev = entry["relation"], entry["decision"], entry["from"], entry["to"], entry["evidence"]
                action = decisions.get(entry["index"])
                confirmed = dec == "AUTO_CONFIRMED" or action == "confirm"
                by = "system" if dec == "AUTO_CONFIRMED" else actor
                final = dec if dec == "AUTO_CONFIRMED" else "HUMAN_CONFIRMED"
                revive = action[7:] if isinstance(action, str) and action.startswith("revive:") else None
                if revive is not None and revive not in entry.get("reviveCandidates", ()):
                    raise Conflict("revive target is not a candidate")
                if rel in ("ADDED", "UNRESOLVED") and not frm and len(to) == 1:
                    local = to[0]
                    if revive:
                        source_of[local] = revive
                        db.execute("UPDATE sources SET status='ACTIVE', closed_revision=NULL WHERE source_id=?", (revive,))
                        lineage(None, occ[local], "ADDED", "HUMAN_CONFIRMED", ["revived_by_human"], actor)
                    elif dec == "AUTO_CONFIRMED" or action == "register_new":
                        source_of[local] = new_source(local)
                        lineage(None, occ[local], "ADDED", final, ev, by)
                    else:
                        lineage(None, occ[local], rel, "PROPOSED", ev)
                elif rel == "DELETED":
                    sid = old_by[frm[0]]["source_id"]
                    close(sid, "TOMBSTONE")
                    lineage(old_occ[frm[0]], None, "DELETED", "AUTO_CONFIRMED", ev, "system")
                elif action == "register_new":
                    for local in to:
                        source_of[local] = new_source(local)
                        lineage(None, occ[local], "ADDED", "HUMAN_CONFIRMED", ["registered_as_new"], actor)
                    for f in frm:
                        close(old_by[f]["source_id"], "TOMBSTONE")
                        lineage(old_occ[f], None, "DELETED", "HUMAN_CONFIRMED", ["registered_as_new"], actor)
                        lineage(old_occ[f], None, rel, "REJECTED", ev, actor)
                elif confirmed and rel in ("UNCHANGED", "MOVED", "MODIFIED") and len(frm) == 1 and len(to) == 1:
                    source_of[to[0]] = old_by[frm[0]]["source_id"]
                    lineage(old_occ[frm[0]], occ[to[0]], rel, final, ev, by)
                elif confirmed and rel == "SPLIT":
                    close(old_by[frm[0]]["source_id"], "SPLIT")
                    for local in to:
                        source_of[local] = new_source(local)
                        lineage(old_occ[frm[0]], occ[local], "SPLIT", final, ev, by)
                elif confirmed and rel == "MERGED":
                    sid_new = new_source(to[0])
                    source_of[to[0]] = sid_new
                    for f in frm:
                        close(old_by[f]["source_id"], "MERGED")
                        lineage(old_occ[f], occ[to[0]], "MERGED", final, ev, by)
                else:
                    for f in frm:
                        for local in to or [None]:
                            lineage(old_occ[f], occ[local] if local else None, rel, "PROPOSED", ev)
                    for local in to:
                        if not frm:
                            lineage(None, occ[local], rel, "PROPOSED", ev)
            db.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?)", (doc, new_rev[0], new_rev[1], preview["newSourceHash"], parser_digest, now))
            for e in new_elements:
                db.execute("INSERT INTO occurrences VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (occ[e["local_id"]], doc, new_rev[0], new_rev[1], e["local_id"], source_of.get(e["local_id"]), e["kind"],
                            json.dumps(e["locator"], sort_keys=True), e["content_hash"], e["norm_hash"], e["parent"], e["prev"],
                            e["next"], e["key"], e["context_hash"], e["text"]))
                if e.get("media_hash"):
                    if (e["kind"] != "FIGURE" or e["media_hash"] != e["content_hash"]
                            or not re.fullmatch(r"[0-9a-f]{64}", e["media_hash"])):
                        raise Conflict("invalid figure media hash")
                    db.execute("INSERT INTO occurrence_media VALUES(?,?)", (occ[e["local_id"]], e["media_hash"]))
            if callable(current_source_hash) and current_source_hash() != preview["newSourceHash"]:
                raise Conflict("source changed since preview; re-preview")
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        return dict(reused=False, summary=preview["summary"])

    def resolve_pending(self, document_id, revision, local_id, source_id=None, actor="human", now=None,
                        *, expected_occurrence=None, source_hash=None, reason=None):
        """Assign a Source ID to an unresolved occurrence: an existing one (HUMAN_CONFIRMED) or a new one."""
        now = time.time() if now is None else now
        db = self.db
        db.execute("BEGIN IMMEDIATE")
        try:
            row = db.execute("SELECT * FROM occurrences WHERE document_id=? AND revision_id=? AND manifest_digest=? AND local_id=?",
                             (document_id, revision[0], revision[1], local_id)).fetchone()
            if row is None or row["source_id"] is not None:
                raise Conflict("occurrence is not pending")
            if expected_occurrence is not None and row["occurrence_id"] != expected_occurrence:
                raise Conflict("occurrence changed; re-preview")
            rev = self.revision(document_id, *revision)
            if source_hash is not None and not rev:
                raise Conflict("revision unavailable; re-preview")
            prior = db.execute("SELECT l.*, f.source_id AS from_source FROM lineage l LEFT JOIN occurrences f "
                               "ON f.occurrence_id=l.from_occurrence WHERE l.to_occurrence=? AND l.decision='PROPOSED' "
                               "AND NOT EXISTS (SELECT 1 FROM lineage n WHERE n.supersedes=l.lineage_id) ORDER BY l.lineage_id",
                               (row["occurrence_id"],)).fetchall()
            if any(p["relation"] in ("SPLIT", "MERGED") for p in prior):
                raise Conflict("split or merge requires a group decision")
            chosen = None
            if source_id is None:
                source_id = self._new_id("SRC-", "sources", "source_id")
                db.execute("INSERT INTO sources VALUES(?,?,?,'ACTIVE',?,NULL)", (source_id, document_id, row["kind"], revision[0]))
            else:
                src = db.execute("SELECT * FROM sources WHERE source_id=? AND document_id=?", (source_id, document_id)).fetchone()
                if src is None or src["kind"] != row["kind"] or src["status"] != "ACTIVE":
                    raise Conflict("source id unknown, closed or kind mismatch")
                chosen = next((p for p in prior if p["from_source"] == source_id and
                               p["relation"] in ("UNCHANGED", "MOVED", "MODIFIED", "AMBIGUOUS", "UNRESOLVED")), None)
                if chosen is None:
                    raise Conflict("source id is not a pending correspondence candidate")
                if db.execute("SELECT 1 FROM occurrences WHERE source_id=? AND revision_id=? AND manifest_digest=?",
                              (source_id, revision[0], revision[1])).fetchone():
                    raise Conflict("source already has an occurrence in this revision")
                db.execute("UPDATE sources SET status='ACTIVE', closed_revision=NULL WHERE source_id=?", (source_id,))
            db.execute("UPDATE occurrences SET source_id=? WHERE occurrence_id=?", (source_id, row["occurrence_id"]))
            for p in prior:
                if chosen is not None and p["lineage_id"] == chosen["lineage_id"]:
                    continue
                cursor = db.execute("INSERT INTO lineage(document_id,from_occurrence,to_occurrence,relation,decision,algorithm_version,evidence,"
                           "decided_by,decided_at,supersedes) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (document_id, p["from_occurrence"], row["occurrence_id"], p["relation"], "REJECTED", ALGORITHM,
                            json.dumps(["resolved_by_human"]), actor, now, p["lineage_id"]))
                bind_lineage(db, cursor, document_id, revision)
            cursor = db.execute("INSERT INTO lineage(document_id,from_occurrence,to_occurrence,relation,decision,algorithm_version,evidence,"
                       "decided_by,decided_at,supersedes) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (document_id, chosen["from_occurrence"] if chosen else None, row["occurrence_id"],
                        chosen["relation"] if chosen else "ADDED", "HUMAN_CONFIRMED", ALGORITHM,
                        json.dumps(["resolved_by_human"] + ([reason] if reason else [])), actor, now,
                        chosen["lineage_id"] if chosen else None))
            bind_lineage(db, cursor, document_id, revision)
            if source_hash is not None and source_hash() != rev["source_hash"]:
                raise Conflict("source changed since preview; re-preview")
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        return source_id

    def group_plan(self, document_id, revision, occurrence_id):
        return group_plan(self.db, document_id, revision, occurrence_id)

    def resolve_group(self, document_id, revision, occurrence_id, expected_digest, source_hash, actor, reason):
        """Confirm a complete split/merge group in one transaction, allocating fresh IDs."""
        db = self.db
        db.execute("BEGIN IMMEDIATE")
        try:
            plan = self.group_plan(document_id, revision, occurrence_id)
            if plan['digest'] != expected_digest:
                raise Conflict('group changed; re-preview')
            rev = self.revision(document_id, *revision)
            ids = {}
            for target in plan['targets']:
                sid = self._new_id('SRC-', 'sources', 'source_id')
                db.execute("INSERT INTO sources VALUES(?,?,?,'ACTIVE',?,NULL)",
                           (sid, document_id, target['kind'], revision[0]))
                db.execute('UPDATE occurrences SET source_id=? WHERE occurrence_id=? AND source_id IS NULL',
                           (sid, target['occurrenceId']))
                ids[target['occurrenceId']] = sid
            for source in plan['sources']:
                db.execute('UPDATE sources SET status=?,closed_revision=? WHERE source_id=?',
                           (plan['relation'], revision[0], source['sourceId']))
            for edge in plan['edges']:
                cursor = db.execute('INSERT INTO lineage(document_id,from_occurrence,to_occurrence,relation,decision,algorithm_version,'
                           'evidence,decided_by,decided_at,supersedes) VALUES(?,?,?,?,?,?,?,?,?,?)',
                           (document_id, edge['from'], edge['to'], plan['relation'], 'HUMAN_CONFIRMED', ALGORITHM,
                            json.dumps(['group_confirmed', reason]), actor, time.time(), edge['lineageId']))
                bind_lineage(db, cursor, document_id, revision)
            if not rev or source_hash() != rev['source_hash']:
                raise Conflict('source changed since preview; re-preview')
            db.execute('COMMIT')
            return ids
        except BaseException:
            if db.in_transaction:
                db.execute('ROLLBACK')
            raise

    def occurrence(self, source_id, revision_id, manifest):
        """Explicit-revision lookup. Returns the occurrence row dict or None."""
        r = self.db.execute("SELECT o.*, p.source_id AS parent_source_id FROM occurrences o LEFT JOIN occurrences p ON "
                            "p.document_id=o.document_id AND p.revision_id=o.revision_id AND p.manifest_digest=o.manifest_digest "
                            "AND p.local_id=o.parent_local WHERE o.source_id=? AND o.revision_id=? AND o.manifest_digest=?",
                            (source_id, revision_id, manifest)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["locator"] = json.loads(d["locator"])
        return d

    def link_anchor(self, anchor_id, occurrence_id):
        self.db.execute("INSERT OR IGNORE INTO anchor_links VALUES(?,?)", (anchor_id, occurrence_id))

    def resolve_anchor(self, anchor_id, target_revision=None, *, origin_revision=None):
        """Old revision text stays reproducible; moving to a target revision is explicit and may return candidates."""
        sql = "SELECT o.* FROM anchor_links a JOIN occurrences o ON o.occurrence_id=a.occurrence_id WHERE a.anchor_id=?"
        args = [anchor_id]
        if origin_revision is not None:
            sql += " AND o.revision_id=? AND o.manifest_digest=?"
            args.extend(origin_revision)
        rows = self.db.execute(sql + " ORDER BY o.revision_id,o.manifest_digest,o.occurrence_id", args).fetchall()
        if not rows:
            raise KeyError(anchor_id)
        def describe(row):
            return dict(occurrenceId=row["occurrence_id"], revisionId=row["revision_id"],
                        manifestDigest=row["manifest_digest"], locator=json.loads(row["locator"]),
                        contentHash=row["content_hash"])
        if len(rows) != 1:
            return dict(anchorId=anchor_id, status="AMBIGUOUS_ORIGIN", originCandidates=[describe(r) for r in rows],
                        inheritsVerification=False)
        origin = rows[0]
        result = dict(anchorId=anchor_id, origin=describe(origin), sourceId=origin["source_id"])
        if target_revision is None:
            return result
        if origin["source_id"] is None:
            return dict(result, status="UNRESOLVED", candidates=[])
        hits = self.db.execute("SELECT * FROM occurrences WHERE source_id=? AND revision_id=? AND manifest_digest=?",
                               (origin["source_id"], target_revision[0], target_revision[1])).fetchall()
        if len(hits) == 1:
            h = hits[0]
            changed = h["content_hash"] != origin["content_hash"] or h["context_hash"] != origin["context_hash"]
            return dict(result, status="RESOLVED", current=dict(occurrenceId=h["occurrence_id"], locator=json.loads(h["locator"])),
                        needsReevaluation=changed, inheritsVerification=False)
        pend = self.db.execute("SELECT DISTINCT l.to_occurrence FROM lineage l JOIN occurrences t ON t.occurrence_id=l.to_occurrence "
                               "WHERE l.from_occurrence=? AND t.revision_id=? AND t.manifest_digest=? "
                               "AND l.decision IN ('PROPOSED','AUTO_CONFIRMED','HUMAN_CONFIRMED') "
                               "AND NOT EXISTS (SELECT 1 FROM lineage n WHERE n.supersedes=l.lineage_id) ORDER BY l.to_occurrence",
                               (origin["occurrence_id"], *target_revision)).fetchall()
        cands = [r["to_occurrence"] for r in pend]
        return dict(result, status="UNRESOLVED", candidates=cands, inheritsVerification=False)

    def reevaluation_targets(self, document_id, revision):
        """Source IDs whose content/context changed versus their lineage predecessor (handoff list for SEC-028)."""
        rows = self.db.execute(
            "SELECT DISTINCT t.source_id FROM lineage l JOIN occurrences f ON f.occurrence_id=l.from_occurrence "
            "JOIN occurrences t ON t.occurrence_id=l.to_occurrence WHERE l.document_id=? AND t.revision_id=? AND t.manifest_digest=? "
            "AND l.decision IN ('AUTO_CONFIRMED','HUMAN_CONFIRMED') "
            "AND NOT EXISTS (SELECT 1 FROM lineage n WHERE n.supersedes=l.lineage_id) AND t.source_id IS NOT NULL "
            "AND (f.content_hash<>t.content_hash OR IFNULL(f.context_hash,'')<>IFNULL(t.context_hash,'') OR l.relation IN ('SPLIT','MERGED'))",
            (document_id, revision[0], revision[1])).fetchall()
        return sorted(r["source_id"] for r in rows)

    def lineage_for(self, document_id):
        return [dict(r) for r in self.db.execute("SELECT * FROM lineage WHERE document_id=? ORDER BY lineage_id", (document_id,))]
