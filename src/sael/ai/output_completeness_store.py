"""Persistence of SEC-012 output contracts/diagnostics and SEC-011 commit link (candidate; no schema/API change).

Raw output is stored verbatim and never rewritten; a second save for the same attempt with different bytes is
rejected instead of overwriting. Values the provider did not report (finish reason, usage) are stored as NULL.
"""
import json
import sqlite3
from hashlib import sha256

from output_completeness import key_id, resolve_diagnostic

SCHEMA = """
CREATE TABLE IF NOT EXISTS output_contracts(task_id TEXT NOT NULL, attempt_id TEXT NOT NULL, contract_version TEXT NOT NULL,
  scope_digest TEXT NOT NULL, input_digest TEXT NOT NULL, raw_output TEXT NOT NULL, raw_digest TEXT NOT NULL,
  finish TEXT, usage TEXT, artifact_digest TEXT NOT NULL, checker_version TEXT NOT NULL, input_result_digest TEXT NOT NULL,
  PRIMARY KEY(task_id, attempt_id));
CREATE TABLE IF NOT EXISTS output_diagnostics(task_id TEXT NOT NULL, attempt_id TEXT NOT NULL, diagnostic_id TEXT NOT NULL,
  kind TEXT NOT NULL, certainty TEXT NOT NULL, obligation_key TEXT, evidence TEXT NOT NULL, action TEXT NOT NULL,
  resolution_state TEXT NOT NULL, checker_version TEXT NOT NULL, input_result_digest TEXT NOT NULL,
  PRIMARY KEY(task_id, attempt_id, diagnostic_id));
CREATE TABLE IF NOT EXISTS diagnostic_resolutions(id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  attempt_id TEXT NOT NULL, diagnostic_id TEXT NOT NULL, from_certainty TEXT NOT NULL, to_certainty TEXT NOT NULL,
  actor TEXT NOT NULL, note TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS output_commits(task_id TEXT NOT NULL, attempt_id TEXT NOT NULL, summary TEXT NOT NULL,
  PRIMARY KEY(task_id, attempt_id));
CREATE TABLE IF NOT EXISTS key_attempts(task_id TEXT NOT NULL, key TEXT NOT NULL, attempts INTEGER NOT NULL,
  PRIMARY KEY(task_id, key));
"""


class StoreError(ValueError):
    pass


def digest_of(text):
    return sha256(text.encode('utf-8')).hexdigest()


class OutputStore:
    def __init__(self, path=':memory:'):
        self.db = sqlite3.connect(str(path), isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def save_check(self, manifest, raw_output, finish, result, contract_version, usage=None):
        """Persist contract + diagnostics once per attempt. Returns 'SAVED' or 'UNCHANGED'."""
        tid, att = manifest['taskId'], manifest['attemptId']
        raw_digest = digest_of(raw_output)
        row = self.db.execute('SELECT * FROM output_contracts WHERE task_id=? AND attempt_id=?',
                              (tid, att)).fetchone()
        if row is not None:
            if (row['raw_digest'] != raw_digest or row['contract_version'] != contract_version or
                row['input_digest'] != manifest.get('inputDigest', row['input_digest']) or
                row['scope_digest'] != manifest.get('scopeDigest', row['scope_digest']) or
                row['finish'] != (None if finish is None else json.dumps(finish, sort_keys=True)) or
                row['usage'] != (None if usage is None else json.dumps(usage, sort_keys=True))):
                raise StoreError('attempt %s already stored with different raw output' % att)
            return 'UNCHANGED'
        keys = sorted(json.dumps([e.get(f) for f in ('sourceOccurrenceId', 'perspectiveId', 'version', 'passId')])
                      for e in manifest['expected'])
        scope_digest = manifest.get('scopeDigest') or digest_of(json.dumps([tid, keys]))
        input_digest = manifest.get('inputDigest') or digest_of(json.dumps(keys))
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('INSERT INTO output_contracts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                            (tid, att, contract_version, scope_digest, input_digest, raw_output, raw_digest,
                             None if finish is None else json.dumps(finish, sort_keys=True),
                             None if usage is None else json.dumps(usage, sort_keys=True),
                             result['acceptedDigest'], result['checkerVersion'], result['inputResultDigest']))
            for d in result['diagnostics']:
                self.db.execute('INSERT INTO output_diagnostics VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                                (tid, att, d['diagnosticId'], d['kind'], d['certainty'],
                                 None if d['obligationKey'] is None else key_id(d['obligationKey']),
                                 json.dumps(d['evidence'], sort_keys=True, ensure_ascii=False), d['action'],
                                 d['resolutionState'], d['checkerVersion'], d['inputResultDigest']))
            for k in result['remainingKeys']:
                self.db.execute('INSERT INTO key_attempts VALUES(?,?,1) ON CONFLICT(task_id,key) '
                                'DO UPDATE SET attempts=attempts+1', (tid, key_id(k)))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        return 'SAVED'

    def contract(self, task_id, attempt_id):
        r = self.db.execute('SELECT * FROM output_contracts WHERE task_id=? AND attempt_id=?',
                            (task_id, attempt_id)).fetchone()
        return None if r is None else dict(r)

    def diagnostics(self, task_id, attempt_id):
        return [dict(r) for r in self.db.execute(
            'SELECT * FROM output_diagnostics WHERE task_id=? AND attempt_id=? ORDER BY diagnostic_id',
            (task_id, attempt_id))]

    def history(self, task_id, attempt_id, diagnostic_id):
        return [dict(r) for r in self.db.execute(
            'SELECT * FROM diagnostic_resolutions WHERE task_id=? AND attempt_id=? AND diagnostic_id=? ORDER BY id',
            (task_id, attempt_id, diagnostic_id))]

    def attempts_by_key(self, task_id):
        return {r['key']: r['attempts'] for r in self.db.execute(
            'SELECT key, attempts FROM key_attempts WHERE task_id=?', (task_id,))}

    def resolve(self, result, diagnostic_id, certainty, actor, note=None, at=None):
        """Validate with resolve_diagnostic, then persist the new certainty and the history row."""
        new = resolve_diagnostic(result, diagnostic_id, certainty, actor, note, at)
        tid, att = new['diagnostics'][0]['taskId'], new['diagnostics'][0]['attemptId']
        d = next(x for x in new['diagnostics'] if x['diagnosticId'] == diagnostic_id)
        h = d['resolutionHistory'][-1]
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('UPDATE output_diagnostics SET certainty=?, resolution_state=? '
                            'WHERE task_id=? AND attempt_id=? AND diagnostic_id=?',
                            (d['certainty'], d['resolutionState'], tid, att, diagnostic_id))
            self.db.execute('INSERT INTO diagnostic_resolutions(task_id,attempt_id,diagnostic_id,from_certainty,'
                            'to_certainty,actor,note,at) VALUES(?,?,?,?,?,?,?,?)',
                            (tid, att, diagnostic_id, h['from'], h['to'], h['actor'], h['note'], h['at']))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        return new

    def commit_valid_part(self, ledger, manifest, result, generation, now=0.0):
        """Commit only structurally valid records through the SEC-011 ledger. Idempotent per attempt; the ledger
        keeps old results (a differing digest is recorded as a conflict, not overwritten) and rejects stale attempts.
        Remaining and review obligations are reported separately."""
        from run_ledger import LedgerError
        tid, att = manifest['taskId'], manifest['attemptId']
        if result.get('status') == 'BLOCKED':
            return {'status': 'BLOCKED', 'committed': [], 'remaining': None}
        # A receipt from a prior lease cannot authorize a delayed result after
        # the task has moved to a newer attempt, even if its payload matches.
        owner = ledger.db.execute('SELECT t.attempt_id,t.lease_gen,a.generation,a.task_id '
                                  'FROM attempts a JOIN tasks t USING(task_id) WHERE a.attempt_id=?',
                                  (att,)).fetchone()
        if (not owner or owner['task_id'] != tid or owner['attempt_id'] != att or
                owner['lease_gen'] != generation or owner['generation'] != generation):
            return {'status': 'ISOLATED', 'error': 'stale lease generation', 'committed': [],
                    'remaining': ledger.remaining(tid),
                    'reviewObligations': [key_id(k) for k in result.get('reviewKeys', [])]}
        prior = self.db.execute('SELECT summary FROM output_commits WHERE task_id=? AND attempt_id=?',
                                (tid, att)).fetchone()
        if prior is not None:
            return dict(json.loads(prior['summary']), idempotentReplay=True)
        payloads = {k: json.dumps(r, sort_keys=True, ensure_ascii=False) for k, r in result['acceptedRecords'].items()}
        try:
            ledger.stage_result(att, payloads)
            summary = ledger.commit_result(att, generation, now, valid_keys=set(payloads))
        except LedgerError as exc:
            out = {'status': 'ISOLATED', 'error': str(exc), 'committed': [], 'remaining': ledger.remaining(tid),
                   'reviewObligations': [key_id(k) for k in result['reviewKeys']]}
            self.db.execute('INSERT OR REPLACE INTO output_commits VALUES(?,?,?)', (tid, att, json.dumps(out)))
            return out
        out = {'status': 'COMMITTED', **summary, 'remaining': ledger.remaining(tid),
               'reviewObligations': [key_id(k) for k in result['reviewKeys']],
               'diagnosticCount': result['counts']['diagnostics'],
               'missingObligationCount': len(ledger.remaining(tid))}
        self.db.execute('INSERT OR REPLACE INTO output_commits VALUES(?,?,?)', (tid, att, json.dumps(out)))
        return out
