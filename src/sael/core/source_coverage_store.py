"""SQLite persistence for the SEC-004 source coverage ledger: scope generations, versioned denominator events, audit log.

The database is the source of truth; aggregation stays in source_coverage_ledger (pure) and is recomputed from the loaded
rows. Every write runs in one BEGIN IMMEDIATE transaction; callers may pass expected_version for optimistic concurrency.
Old scope generations and all audit rows are kept (never deleted or overwritten).
"""
import json
import sqlite3
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path

import source_coverage_ledger as ledger

_page_cache = OrderedDict()
_page_cache_lock = threading.Lock()
_page_cache_bytes = 0
_page_cache_budget = 16 * 1024 * 1024
_scope_cache = OrderedDict()
_scope_cache_bytes = 0
_scope_cache_budget = 64 * 1024 * 1024


def _scope_size(value):
    """Estimate retained Python container size, counting shared objects once."""
    seen, stack, size = set(), [value], 0
    while stack:
        item = stack.pop()
        identity = id(item)
        if identity in seen:
            continue
        seen.add(identity)
        size += sys.getsizeof(item)
        if size > _scope_cache_budget:
            break
        if isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, (list, tuple, set, frozenset)):
            stack.extend(item)
    return size


def _scope_view(key):
    with _page_cache_lock:
        entry = _scope_cache.pop(key, None)
        if entry is not None:
            _scope_cache[key] = entry
            return entry[0]
    return None


def _remember_scope(key, value):
    global _scope_cache_bytes
    size = _scope_size(value)
    if size > _scope_cache_budget:
        return
    with _page_cache_lock:
        old = _scope_cache.pop(key, None)
        if old is not None:
            _scope_cache_bytes -= old[1]
        while _scope_cache and (_scope_cache_bytes + size > _scope_cache_budget or len(_scope_cache) >= 4):
            _, (_, evicted) = _scope_cache.popitem(last=False)
            _scope_cache_bytes -= evicted
        _scope_cache[key] = (value, size)
        _scope_cache_bytes += size


def _cached_page(key):
    with _page_cache_lock:
        payload = _page_cache.pop(key, None)
        if payload is not None:
            _page_cache[key] = payload
    return json.loads(payload) if payload is not None else None


def _remember_page(key, page):
    global _page_cache_bytes
    payload = json.dumps(page, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    if len(payload) > _page_cache_budget:
        return
    with _page_cache_lock:
        old = _page_cache.pop(key, None)
        if old is not None:
            _page_cache_bytes -= len(old)
        while _page_cache and (len(_page_cache) >= 32 or _page_cache_bytes + len(payload) > _page_cache_budget):
            _, old = _page_cache.popitem(last=False)
            _page_cache_bytes -= len(old)
        _page_cache[key] = payload
        _page_cache_bytes += len(payload)

SCHEMA = """
CREATE TABLE IF NOT EXISTS scopes(
  scope_id TEXT NOT NULL, generation INTEGER NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL,
  header TEXT NOT NULL, documents TEXT NOT NULL, units TEXT NOT NULL, created_at REAL NOT NULL, superseded_at REAL,
  PRIMARY KEY(scope_id, generation));
CREATE TABLE IF NOT EXISTS entries(
  scope_id TEXT NOT NULL, generation INTEGER NOT NULL, entry_id TEXT NOT NULL, body TEXT NOT NULL,
  PRIMARY KEY(scope_id, generation, entry_id),
  FOREIGN KEY(scope_id, generation) REFERENCES scopes(scope_id, generation));
CREATE TABLE IF NOT EXISTS denominator_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, scope_id TEXT NOT NULL, generation INTEGER NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL, target_type TEXT NOT NULL, ref TEXT NOT NULL, before TEXT, after TEXT,
  actor TEXT NOT NULL, reason TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, scope_id TEXT NOT NULL, generation INTEGER NOT NULL, version INTEGER NOT NULL,
  event TEXT NOT NULL, entry_id TEXT, actor TEXT NOT NULL, reason TEXT NOT NULL, attempt_ref TEXT,
  before TEXT, after TEXT, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS audit_by_entry ON audit_events(scope_id, entry_id);
"""
SCOPE_KEYS = ('projectId', 'snapshotId', 'profileId', 'inventoryDigest', 'decompositionDigest', 'policyVersion')
EDITABLE = ('processingState', 'disposition', 'reviewState', 'attemptRefs', 'requirementRefs', 'unprocessedRanges',
            'inputDigest', 'resultInputDigest', 'contextDigest', 'resultContextDigest', 'resultDigest', 'revisionId',
            'currentRevisionId', 'reason', 'sourcePosition')
ENUMS = dict(processingState=ledger.PROCESSING, disposition=ledger.DISPOSITIONS, reviewState=ledger.REVIEWS)


class Conflict(Exception):
    pass


def workbench_page(root, snapshot, profile, scope_id=None, offset=0, limit=100, *, source_id=None, document_offset=0):
    """Read a scoped, paged Workbench view from the project coverage database."""
    import security_confidentiality
    if (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200
            or type(document_offset) is not int or document_offset < 0 or source_id is not None
            and (not isinstance(source_id, str) or not source_id or len(source_id) > 256)):
        raise ValueError('invalid coverage page')
    if scope_id is None and (source_id is not None or document_offset):
        raise ValueError('document query requires a coverage scope')
    name = '.sael/coverage/source.sqlite3'
    path = security_confidentiality.check_relative_path(root, name)
    for suffix in ('-wal', '-shm'):
        security_confidentiality.check_relative_path(root, name + suffix)
    if not path.exists():
        return dict(available=False, scopes=[])
    store = SourceCoverageStore(path, readonly=True)
    try:
        scopes = store.list_scopes(snapshot, profile)
        if scope_id is None:
            return dict(available=True, scopes=scopes)
        selected = next((s for s in scopes if s['scopeId'] == scope_id), None)
        if selected is None:
            raise KeyError('scope outside current snapshot or profile')
        # Version and generation change on edits. File identity also prevents
        # reuse after a database is replaced at the same path.
        stat = path.stat()
        scope_key = (str(path.resolve()), stat.st_ino, stat.st_mtime_ns, snapshot, profile, scope_id,
                     selected['generation'], selected['version'])
        key = (*scope_key, offset, limit, source_id, document_offset)
        cached = _cached_page(key)
        if cached is not None:
            return dict(cached, scopes=scopes)
        prepared = _scope_view(scope_key)
        if prepared is None:
            scope = store.load_scope(scope_id)
            # A concurrent writer may have replaced the generation after listing.
            if scope['snapshotId'] != snapshot or scope['profileId'] != profile:
                raise KeyError('scope changed')
            view = ledger.current_view(scope)
        else:
            scope, view, summaries = prepared
        if prepared is None:
            summaries = {}
        # Region detail is limited by the requested page size.
        summary = summaries.get(limit)
        if summary is None:
            summary = ledger.aggregate(scope, view=view, compact=True, region_limit=limit)
            # Cached objects are read-only after publication. Avoid mutating a
            # shared dictionary when a second page requests another limit.
            summaries = {**summaries, limit: summary}
        if source_id is not None and not any(d['sourceId'] == source_id for d in scope.get('documents', [])):
            raise KeyError('source outside coverage scope')
        pending = ledger.filter_items(scope, None, offset, limit, view=view, source_id=source_id, include_review=True)
        documents = ledger.document_summaries(scope, view=view, offset=document_offset, limit=limit)
        selected_document = (ledger.document_summaries(scope, view=view, source_id=source_id, limit=1)['items'][0]
                             if source_id is not None else None)
        sources = ledger.reference_sources(scope, {item['ref'] for item in pending['page']})
        pending['page'] = [dict(item, sourceId=sources.get(item['ref'])) for item in pending['page']]
        page = dict(available=True, scopeId=scope_id, generation=scope['generation'],
                    version=scope['storeVersion'], summary=summary, items=pending['page'],
                    documents=documents, selectedDocument=selected_document,
                    sourceId=source_id, filteredCount=pending['matched'],
                    total=pending['matched'], offset=offset,
                    nextOffset=offset + limit if offset + limit < pending['matched'] else None)
        if scope['generation'] == selected['generation'] and scope['storeVersion'] == selected['version']:
            if prepared is None or limit not in prepared[2]:
                _remember_scope(scope_key, (scope, view, summaries))
            _remember_page(key, page)
        return dict(page, scopes=scopes)
    finally:
        store.close()


def _dumps(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


class SourceCoverageStore:
    def __init__(self, path, *, readonly=False):
        target = Path(path).resolve().as_uri() + '?mode=ro' if readonly else str(path)
        self.db = sqlite3.connect(target, uri=readonly, timeout=30, isolation_level=None)
        if readonly:
            self._aggregate_cache = OrderedDict()
            self._aggregate_bytes = 0
            return
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript(SCHEMA)
        self._aggregate_cache = OrderedDict()
        self._aggregate_bytes = 0

    def close(self):
        self.db.close()

    def list_scopes(self, snapshot, profile):
        """List current scopes for the selected snapshot and profile."""
        rows = self.db.execute("SELECT scope_id, generation, version, header FROM scopes "
                               "WHERE status='CURRENT' ORDER BY scope_id")
        return [dict(scopeId=sid, generation=gen, version=version,
                     denominatorState=header.get('denominatorState', 'PROVISIONAL'))
                for sid, gen, version, raw in rows for header in [json.loads(raw)]
                if header.get('snapshotId') == snapshot and header.get('profileId') == profile]

    def _current(self, scope_id):
        row = self.db.execute('SELECT generation, version, header, documents, units FROM scopes '
                              "WHERE scope_id=? AND status='CURRENT'", (scope_id,)).fetchone()
        return row

    def _load(self, scope_id, generation):
        row = self.db.execute('SELECT version, status, header, documents, units FROM scopes WHERE scope_id=? AND generation=?',
                              (scope_id, generation)).fetchone()
        if not row:
            raise KeyError('unknown scope: %s generation %s' % (scope_id, generation))
        header = json.loads(row[2])
        if row[1] == 'SUPERSEDED':
            header['denominatorState'] = 'SUPERSEDED'
        entries = [json.loads(r[0]) for r in self.db.execute(
            'SELECT body FROM entries WHERE scope_id=? AND generation=? ORDER BY entry_id', (scope_id, generation))]
        return dict(header, documents=json.loads(row[3]), units=json.loads(row[4]), entries=entries), row[0]

    def load_scope(self, scope_id, generation=None):
        """Consistent snapshot read (single read transaction); defaults to the current generation."""
        self.db.execute('BEGIN')
        try:
            if generation is None:
                cur = self._current(scope_id)
                if not cur:
                    raise KeyError('unknown scope: ' + scope_id)
                generation = cur[0]
            scope, version = self._load(scope_id, generation)
        finally:
            self.db.execute('COMMIT')
        return dict(scope, storeVersion=version, generation=generation)

    def version(self, scope_id):
        cur = self._current(scope_id)
        return cur[1] if cur else None

    def aggregate(self, scope_id, generation=None):
        # Version and status are read together. Superseding a generation does
        # not change its version, but does change its effective denominator.
        if generation is None:
            row = self.db.execute("SELECT generation, version, status FROM scopes "
                                  "WHERE scope_id=? AND status='CURRENT'", (scope_id,)).fetchone()
        else:
            row = self.db.execute('SELECT generation, version, status FROM scopes '
                                  'WHERE scope_id=? AND generation=?', (scope_id, generation)).fetchone()
        if not row:
            raise KeyError('unknown scope: ' + scope_id)
        key = (scope_id, *row)
        if key in self._aggregate_cache:
            payload = self._aggregate_cache.pop(key)
            self._aggregate_cache[key] = payload
            return json.loads(payload)
        scope = self.load_scope(scope_id, generation)
        result = dict(ledger.aggregate(scope), generation=scope['generation'], storeVersion=scope['storeVersion'])
        # A writer may have advanced or superseded the scope during the read.
        # Cache only under the version and status observed by load_scope.
        superseded = scope.get('denominatorState') == 'SUPERSEDED'
        if (scope['generation'] == row[0] and scope['storeVersion'] == row[1]
                and superseded == (row[2] == 'SUPERSEDED')):
            payload = _dumps(result).encode('utf-8')
            budget = 8 * 1024 * 1024
            if len(payload) <= budget:
                while self._aggregate_cache and (len(self._aggregate_cache) >= 4
                                                 or self._aggregate_bytes + len(payload) > budget):
                    _, old = self._aggregate_cache.popitem(last=False)
                    self._aggregate_bytes -= len(old)
                self._aggregate_cache[key] = payload
                self._aggregate_bytes += len(payload)
        return result

    def save_scope(self, scope, actor, reason=None, expected_version=None, now=None):
        """Store a scope. Digest/profile/policy/snapshot change => new generation, old one kept as SUPERSEDED history.
        Denominator additions, removals and changes are recorded as versioned events; removals need a reason."""
        ledger.validate_scope(scope)
        if not (isinstance(actor, str) and actor):
            raise ValueError('actor required')
        now = time.time() if now is None else now
        sid = scope['coverageScopeId']
        header = {k: v for k, v in scope.items() if k not in ('documents', 'units', 'entries', 'storeVersion', 'generation')}
        db = self.db
        db.execute('BEGIN IMMEDIATE')
        try:
            cur = self._current(sid)
            if expected_version is not None and (cur[1] if cur else None) != expected_version:
                raise Conflict('scope version changed: expected %s, found %s' % (expected_version, cur[1] if cur else None))
            old = self._load(sid, cur[0])[0] if cur else dict(documents=[], units=[], entries=[])
            gen_changed = bool(cur) and any(json.loads(cur[2]).get(k) != header.get(k) for k in SCOPE_KEYS)
            generation = (cur[0] + 1) if gen_changed else (cur[0] if cur else 1)
            version = (cur[1] + 1) if cur else 1
            events = []
            for kind, key, old_items, new_items in (('document', 'sourceId', old['documents'], scope['documents']),
                                                    ('unit', 'unitRef', old['units'], scope['units']),
                                                    ('entry', 'entryId', old['entries'], scope['entries'])):
                before = {i[key]: i for i in old_items if kind != 'entry' or i.get('processingRole') == 'PRIMARY'}
                after = {i[key]: i for i in new_items if kind != 'entry' or i.get('processingRole') == 'PRIMARY'}
                for ref in sorted(set(before) | set(after)):
                    if ref not in before:
                        events.append(('ADDED', kind, ref, None, after[ref]))
                    elif ref not in after:
                        events.append(('REMOVED', kind, ref, before[ref], None))
                    elif before[ref] != after[ref]:
                        events.append(('CHANGED', kind, ref, before[ref], after[ref]))
            if any(e[0] == 'REMOVED' for e in events) and not (isinstance(reason, str) and reason):
                raise ValueError('removing denominator items requires a reason')
            if gen_changed:
                db.execute("UPDATE scopes SET status='SUPERSEDED', superseded_at=? WHERE scope_id=? AND generation=?",
                           (now, sid, cur[0]))
            if cur and not gen_changed:
                db.execute('UPDATE scopes SET version=?, header=?, documents=?, units=? WHERE scope_id=? AND generation=?',
                           (version, _dumps(header), _dumps(scope['documents']), _dumps(scope['units']), sid, generation))
                db.execute('DELETE FROM entries WHERE scope_id=? AND generation=?', (sid, generation))
            else:
                db.execute("INSERT INTO scopes VALUES(?,?,?,'CURRENT',?,?,?,?,NULL)",
                           (sid, generation, version, _dumps(header), _dumps(scope['documents']), _dumps(scope['units']), now))
            db.executemany('INSERT INTO entries VALUES(?,?,?,?)',
                           [(sid, generation, e['entryId'], _dumps(e)) for e in scope['entries']])
            db.executemany('INSERT INTO denominator_events(scope_id,generation,version,kind,target_type,ref,before,after,actor,reason,at) '
                           'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                           [(sid, generation, version, k, t, r, _dumps(b) if b else None, _dumps(a) if a else None, actor, reason, now)
                            for k, t, r, b, a in events])
            db.execute('INSERT INTO audit_events(scope_id,generation,version,event,actor,reason,before,after,at) VALUES(?,?,?,?,?,?,?,?,?)',
                       (sid, generation, version, 'SCOPE_GENERATION' if gen_changed or not cur else 'SCOPE_REVISED', actor,
                        reason or 'initial scope' if not cur else reason or 'revised',
                        _dumps({k: json.loads(cur[2]).get(k) for k in SCOPE_KEYS}) if cur else None,
                        _dumps({k: header.get(k) for k in SCOPE_KEYS}), now))
            db.execute('COMMIT')
        except BaseException:
            db.execute('ROLLBACK')
            raise
        return dict(generation=generation, version=version, events=len(events), newGeneration=gen_changed)

    def update_entry(self, scope_id, entry_id, changes, actor, reason, attempt_ref=None, expected_version=None, now=None):
        """Change one entry (processing, review, cancel, retry ...). attempt_ref is appended, so earlier attempts survive."""
        if not (isinstance(actor, str) and actor and isinstance(reason, str) and reason):
            raise ValueError('actor and reason required')
        bad = set(changes) - set(EDITABLE)
        if bad:
            raise ValueError('not editable: ' + ', '.join(sorted(bad)))
        for key, allowed in ENUMS.items():
            if key in changes and changes[key] not in allowed:
                raise ValueError('invalid %s: %r' % (key, changes[key]))
        now = time.time() if now is None else now
        db = self.db
        db.execute('BEGIN IMMEDIATE')
        try:
            cur = self._current(scope_id)
            if not cur:
                raise KeyError('unknown scope: ' + scope_id)
            if expected_version is not None and cur[1] != expected_version:
                raise Conflict('scope version changed: expected %s, found %s' % (expected_version, cur[1]))
            row = db.execute('SELECT body FROM entries WHERE scope_id=? AND generation=? AND entry_id=?',
                             (scope_id, cur[0], entry_id)).fetchone()
            if not row:
                raise KeyError('unknown entry: ' + entry_id)
            before = json.loads(row[0])
            after = dict(before, **changes)
            if attempt_ref is not None:
                after['attemptRefs'] = list(after.get('attemptRefs', [])) + ([attempt_ref] if attempt_ref not in after.get('attemptRefs', []) else [])
            version = cur[1] + 1
            db.execute('UPDATE entries SET body=? WHERE scope_id=? AND generation=? AND entry_id=?',
                       (_dumps(after), scope_id, cur[0], entry_id))
            db.execute('UPDATE scopes SET version=? WHERE scope_id=? AND generation=?', (version, scope_id, cur[0]))
            db.execute('INSERT INTO audit_events(scope_id,generation,version,event,entry_id,actor,reason,attempt_ref,before,after,at) '
                       'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (scope_id, cur[0], version, 'ENTRY_CHANGED', entry_id, actor, reason, attempt_ref,
                        _dumps({k: before.get(k) for k in set(changes) | {'attemptRefs'}}),
                        _dumps({k: after.get(k) for k in set(changes) | {'attemptRefs'}}), now))
            db.execute('COMMIT')
        except BaseException:
            db.execute('ROLLBACK')
            raise
        return version

    def denominator_events(self, scope_id):
        return [dict(generation=r[0], version=r[1], kind=r[2], targetType=r[3], ref=r[4], before=json.loads(r[5]) if r[5] else None,
                     after=json.loads(r[6]) if r[6] else None, actor=r[7], reason=r[8], at=r[9])
                for r in self.db.execute('SELECT generation,version,kind,target_type,ref,before,after,actor,reason,at '
                                         'FROM denominator_events WHERE scope_id=? ORDER BY id', (scope_id,))]

    def audit(self, scope_id, entry_id=None):
        sql = 'SELECT generation,version,event,entry_id,actor,reason,attempt_ref,before,after,at FROM audit_events WHERE scope_id=?'
        args = [scope_id]
        if entry_id is not None:
            sql += ' AND entry_id=?'
            args.append(entry_id)
        return [dict(generation=r[0], version=r[1], event=r[2], entryId=r[3], actor=r[4], reason=r[5], attemptRef=r[6],
                     before=json.loads(r[7]) if r[7] else None, after=json.loads(r[8]) if r[8] else None, at=r[9])
                for r in self.db.execute(sql + ' ORDER BY id', args)]

    def history(self, scope_id):
        return [dict(generation=r[0], version=r[1], status=r[2], header=json.loads(r[3]), createdAt=r[4], supersededAt=r[5])
                for r in self.db.execute('SELECT generation,version,status,header,created_at,superseded_at FROM scopes '
                                         'WHERE scope_id=? ORDER BY generation', (scope_id,))]


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Import a source coverage scope into the local ledger.')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('scope', type=Path, help='JSON scope with source-side expected units and entries')
    parser.add_argument('--actor', required=True)
    parser.add_argument('--reason', required=True)
    parser.add_argument('--expected-version', type=int)
    args = parser.parse_args()
    scope = json.loads(args.scope.read_text(encoding='utf8'))
    ledger.validate_scope(scope)
    args.db.parent.mkdir(parents=True, exist_ok=True)
    store = SourceCoverageStore(args.db)
    try:
        print(json.dumps(store.save_scope(scope, args.actor, args.reason, args.expected_version)))
    finally:
        store.close()


if __name__ == '__main__':
    main()
