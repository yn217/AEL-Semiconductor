from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gap_journal import GapJournal
from gap_review import GapConflict, GapState


class GapJournalTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'journal.sqlite'
        self.journal = GapJournal(self.path)
        self.initial = GapState('G', 1, 'digest', 'profile', ('output',), ('unit',), ('missing',))
        self.journal.initialize(self.initial)

    def action(self, identity):
        return dict(id=identity, gapRef='G', gapRevision=1, gapDigest='digest',
                    profileId='profile', previousActionId=None, action='confirm',
                    reason='Inspected limited scope', relatedRefs=[],
                    recheckSnapshotId=None, evaluationDigest=None)

    def submit(self, action, approved):
        def verify(record, *, limited_scope_required):
            self.assertEqual(limited_scope_required, record['action'] == 'confirm')
            return approved
        return GapJournal(self.path).submit(action, verify_review=verify,
            references={}, snapshot_id='S', rechecks={}, basis=dict(approvable=True))

    def test_pending_restart_and_idempotent_approval(self):
        action = self.action('A')
        self.assertFalse(self.submit(action, False)[1])
        self.assertEqual(GapJournal(self.path).read('G'), self.initial)
        state, applied = self.submit(action, True)
        self.assertTrue(applied)
        self.assertEqual(state.head, 'A')
        self.assertEqual(self.submit(action, False), (state, True))
        with self.assertRaises(GapConflict):
            self.submit(dict(action, reason='Changed'), True)
        self.assertEqual(GapJournal(self.path).read('G'), state)

    def test_pending_attempts_are_appended_without_rewriting_earlier_rows(self):
        action = self.action('A')
        self.submit(action, False)
        self.submit(action, False)
        self.submit(action, True)
        self.assertEqual([(e['applied'], e['reviewAfter']) for e in self.journal.history('G')],
                         [(False, 'candidate'), (True, 'confirmed')])

    def test_history_pages_keep_pending_and_applied_entries_in_order(self):
        action = self.action('A')
        self.submit(action, False)
        self.submit(action, True)
        self.submit(dict(self.action('B'), previousActionId='A', action='accept_risk'), True)
        first, cursor = self.journal.history_page('G', limit=1)
        self.assertIsNotNone(cursor)
        rest, end = self.journal.history_page('G', after=cursor, limit=2)
        self.assertIsNone(end)
        self.assertEqual(first + rest, self.journal.history('G'))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TABLE gap_log')
        legacy, cursor = self.journal.history_page('G', limit=1)
        self.assertIsNotNone(cursor)
        legacy_rest, end = self.journal.history_page('G', after=cursor, limit=2)
        self.assertIsNone(end)
        self.assertEqual(legacy + legacy_rest, self.journal.history('G'))

    def test_retry_after_later_action_returns_current_head_without_rewriting_history(self):
        first = self.action('A')
        self.submit(first, True)
        later = dict(self.action('B'), previousActionId='A', action='accept_risk')
        current, applied = self.submit(later, True)
        self.assertTrue(applied)
        history = self.journal.history('G')
        self.assertEqual(self.submit(first, False), (current, True))
        self.assertEqual(self.journal.read('G').head, 'B')
        self.assertEqual(self.journal.history('G'), history)

    def test_history_is_rebuilt_from_rows_stored_before_the_log(self):
        self.submit(self.action('A'), True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TABLE gap_log')
        [rebuilt] = self.journal.history('G')
        self.assertEqual((rebuilt['actionId'], rebuilt['applied'], rebuilt['headAfter'], rebuilt['at'],
                          rebuilt['previousState']), ('A', True, 'A', None, None))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='gap_log'").fetchone())

    def test_missing_journal_reads_do_not_create_a_database(self):
        missing = Path(self.temp.name) / 'missing.sqlite'
        journal = GapJournal(missing)
        self.assertEqual(journal.history('G'), [])
        for read in (lambda: journal.read('G'), lambda: journal.read_version('G', 1),
                     lambda: journal.basis('G', 1)):
            with self.assertRaises(KeyError):
                read()
        self.assertFalse(missing.exists())

    def test_empty_legacy_database_reads_do_not_initialize_tables(self):
        empty = Path(self.temp.name) / 'empty.sqlite'
        sqlite3.connect(empty).close()
        journal = GapJournal(empty)
        for read in (lambda: journal.read('G'), lambda: journal.read_version('G', 1),
                     lambda: journal.basis('G', 1)):
            with self.assertRaises(KeyError):
                read()
        with closing(sqlite3.connect(empty)) as db:
            self.assertEqual(db.execute('SELECT name FROM sqlite_master').fetchall(), [])

    def test_concurrent_heads_do_not_branch(self):
        def attempt(identity):
            try:
                return self.submit(self.action(identity), True)[1]
            except GapConflict:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ('A', 'B')))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(len(self.journal.read('G').history), 1)

    def test_invalid_action_rolls_back_and_registration_cannot_overwrite(self):
        with self.assertRaises(ValueError):
            self.submit(dict(self.action('A'), action='resolve'), True)
        self.assertEqual(self.journal.read('G'), self.initial)
        self.assertTrue(self.submit(self.action('A'), True)[1])
        from dataclasses import replace
        with self.assertRaises(GapConflict):
            self.journal.initialize(replace(self.initial, revision=2))

    def test_new_semantic_version_preserves_old_chain_and_rejects_stale_actions(self):
        from dataclasses import replace
        old, _ = self.submit(self.action('A'), True)
        candidate = replace(self.initial, revision=2, digest='new-digest')
        self.journal.advance_version(candidate, expected_revision=1, expected_digest='digest', expected_head='A')
        self.assertEqual(GapJournal(self.path).read_version('G', 1), old)
        self.assertEqual(self.journal.read('G'), candidate)
        with self.assertRaises(GapConflict):
            self.submit(self.action('B'), True)
        with self.assertRaises(GapConflict):
            self.submit(self.action('A'), True)
        with self.assertRaises(GapConflict):
            self.journal.advance_version(candidate, expected_revision=1, expected_digest='digest', expected_head='A')
