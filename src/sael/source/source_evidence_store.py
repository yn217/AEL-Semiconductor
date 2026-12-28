"""SEC-014 candidate: transactional store, history and manual-edit diff preview for evidence links."""

import hashlib
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS evidence_link(link_id TEXT PRIMARY KEY, body TEXT NOT NULL,
  requirement_id TEXT, field_path TEXT, revision_id TEXT, occurrence_id TEXT, loc_start INTEGER, loc_end INTEGER,
  location_status TEXT, quote_status TEXT, review_status TEXT);
CREATE INDEX IF NOT EXISTS ix_link_field ON evidence_link(requirement_id, field_path);
CREATE INDEX IF NOT EXISTS ix_link_span ON evidence_link(revision_id, occurrence_id, loc_start);
CREATE TABLE IF NOT EXISTS diagnostic(link_id TEXT NOT NULL, code TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS review_obligation(obligation_id TEXT PRIMARY KEY, link_id TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history(seq INTEGER PRIMARY KEY AUTOINCREMENT, version INTEGER NOT NULL, actor TEXT NOT NULL,
  action TEXT NOT NULL, diff TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(version INTEGER PRIMARY KEY, digest TEXT NOT NULL, body TEXT NOT NULL);
"""


class VersionConflict(ValueError):
    pass


class PreviewMismatch(ValueError):
    pass


def _canon(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def preview_edit(current_links, new_links):
    """Pure diff of a manual link edit; nothing is written. Returns the diff and its digest."""
    current_links, new_links = list(current_links), list(new_links)
    for links in (current_links, new_links):
        ids = [l.get('linkId') for l in links]
        if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
            raise ValueError('unique link ids required')
    old = {l['linkId']: l for l in current_links}
    new = {l['linkId']: l for l in new_links}
    changed = {}
    for lid in old.keys() & new.keys():
        delta = {k: [old[lid].get(k), new[lid].get(k)] for k in old[lid].keys() | new[lid].keys()
                 if old[lid].get(k) != new[lid].get(k)}
        if delta:
            changed[lid] = delta
    diff = dict(added=sorted(new.keys() - old.keys()), removed=sorted(old.keys() - new.keys()), changed=changed)
    diff['digest'] = hashlib.sha256(_canon([diff, old, new]).encode('utf-8')).hexdigest()
    return diff


class EvidenceStore:
    def __init__(self, path=':memory:'):
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)
        self.db.execute("INSERT OR IGNORE INTO meta VALUES('version', 0)")
        self.db.commit()

    def close(self):
        self.db.close()

    def version(self):
        return self.db.execute("SELECT v FROM meta WHERE k='version'").fetchone()[0]

    def links(self):
        return [json.loads(b) for (b,) in self.db.execute('SELECT body FROM evidence_link ORDER BY link_id')]

    def links_for_requirements(self, requirement_ids):
        ids = sorted(set(requirement_ids))
        links = []
        for start in range(0, len(ids), 500):
            part = ids[start:start + 500]
            marks = ','.join('?' for _ in part)
            links.extend(json.loads(row[0]) for row in self.db.execute(
                f'SELECT body FROM evidence_link WHERE requirement_id IN ({marks}) ORDER BY link_id', part))
        return links

    def _links_by_ids(self, ids):
        ids = sorted(set(ids))
        links = []
        for start in range(0, len(ids), 500):
            part = ids[start:start + 500]
            marks = ','.join('?' for _ in part)
            links.extend(json.loads(row[0]) for row in self.db.execute(
                f'SELECT body FROM evidence_link WHERE link_id IN ({marks}) ORDER BY link_id', part))
        return links

    def history(self):
        return [dict(seq=s, version=v, actor=a, action=ac, diff=json.loads(d))
                for s, v, a, ac, d in self.db.execute('SELECT seq, version, actor, action, diff FROM history ORDER BY seq')]

    def snapshot(self, version):
        row = self.db.execute('SELECT body FROM snapshots WHERE version=?', (version,)).fetchone()
        return json.loads(row[0]) if row else None

    def commit(self, links, ledger, actor, action, expected_version, confirmed_diff_digest=None, *, scope_link_ids=None):
        """Links, diagnostics, obligations and history are written in one transaction or not at all.

        Edits to an already-populated store require the digest of a previewed diff.
        """
        old_links = self.links() if scope_link_ids is None else self._links_by_ids(scope_link_ids)
        diff = preview_edit(old_links, links)
        if self.version() != expected_version:
            raise VersionConflict(f'store version {self.version()} != expected {expected_version}')
        if self.version() > 0 and confirmed_diff_digest != diff['digest']:
            raise PreviewMismatch('diff preview digest missing or stale')
        missing = [l.get('linkId') for l in links if not l.get('linkId')]
        if missing:
            raise ValueError('every link needs a linkId assigned by the caller, not by AI')
        self.db.execute('BEGIN IMMEDIATE')
        with self.db:
            if self.version() != expected_version:
                raise VersionConflict('store changed during preview')
            if scope_link_ids is None:
                self.db.execute('DELETE FROM evidence_link')
                self.db.execute('DELETE FROM diagnostic')
                self.db.execute('DELETE FROM review_obligation')
            else:
                for link in old_links:
                    lid = link['linkId']
                    self.db.execute('DELETE FROM evidence_link WHERE link_id=?', (lid,))
                    self.db.execute('DELETE FROM diagnostic WHERE link_id=?', (lid,))
                    self.db.execute('DELETE FROM review_obligation WHERE link_id=?', (lid,))
            for l in links:
                r = ledger['linkResults'][l['linkId']]
                loc = l.get('locator') or {}
                self.db.execute('INSERT INTO evidence_link VALUES(?,?,?,?,?,?,?,?,?,?,?)', (
                    l['linkId'], _canon(l), l.get('requirementDraftId'), l.get('fieldPath'), l.get('documentRevisionId'),
                    l.get('occurrenceId'), loc.get('start'), loc.get('end'),
                    r['locationStatus'], r['quoteStatus'], r['reviewStatus']))
                self.db.executemany('INSERT INTO diagnostic VALUES(?,?)', [(l['linkId'], d) for d in r['diagnostics']])
            for o in ledger['reviewObligations']:
                self.db.execute('INSERT INTO review_obligation VALUES(?,?,?)', (o['obligationId'], o['linkId'], _canon(o)))
            version = expected_version + 1
            self.db.execute("UPDATE meta SET v=? WHERE k='version'", (version,))
            self.db.execute('INSERT INTO history(version, actor, action, diff) VALUES(?,?,?,?)',
                            (version, actor, action, _canon(diff)))
            body = _canon(dict(links=links, ledger=ledger))
            self.db.execute('INSERT INTO snapshots VALUES(?,?,?)',
                            (version, hashlib.sha256(body.encode('utf-8')).hexdigest(), body))
        return version

    def links_for_field(self, requirement_id, field_path):
        return [r[0] for r in self.db.execute(
            'SELECT link_id FROM evidence_link WHERE requirement_id=? AND field_path=? ORDER BY link_id',
            (requirement_id, field_path))]

    def links_overlapping(self, revision_id, occurrence_id, start, end, max_len):
        """Spans overlapping [start, end); max_len bounds how far back a start can lie."""
        return [r[0] for r in self.db.execute(
            'SELECT link_id FROM evidence_link WHERE revision_id=? AND occurrence_id=? AND loc_start>=? AND loc_start<? '
            'AND loc_end>? ORDER BY loc_start', (revision_id, occurrence_id, start - max_len, end, start))]

    def obligations(self):
        return [json.loads(b) for (b,) in self.db.execute('SELECT body FROM review_obligation ORDER BY obligation_id')]
