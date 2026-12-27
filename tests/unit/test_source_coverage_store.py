from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from source_coverage_ledger import aggregate
from source_coverage_store import Conflict, SourceCoverageStore
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_source_coverage_ledger import entry, scope, unit


def base_scope(**kw):
    return scope([unit('P1'), unit('P2')], [entry('E1', 'P1'), entry('E2', 'P2', state='PENDING', disp='UNKNOWN')],
                 denominatorState='PROVISIONAL', projectId='FIFO', **kw)


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'ledger.db'
        self.store = SourceCoverageStore(self.path)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(lambda: self.store.close())


class DenominatorEventTests(StoreCase):
    def test_initial_save_records_added_events_with_version(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        events = self.store.denominator_events('COV')
        self.assertEqual({(e['kind'], e['targetType']) for e in events}, {('ADDED', 'document'), ('ADDED', 'unit'), ('ADDED', 'entry')})
        self.assertEqual({e['version'] for e in events}, {1})
        self.assertEqual(len(events), 1 + 2 + 2)

    def test_add_change_remove_are_versioned_and_removal_needs_reason(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        s = base_scope()
        s['units'] = [unit('P1'), unit('P2', 'PARTIAL'), unit('P3')]
        self.store.save_scope(s, 'bob', 'decomposition progressed')
        v2 = [e for e in self.store.denominator_events('COV') if e['version'] == 2]
        self.assertEqual({(e['kind'], e['ref']) for e in v2}, {('CHANGED', 'P2'), ('ADDED', 'P3')})
        changed = next(e for e in v2 if e['kind'] == 'CHANGED')
        self.assertEqual((changed['before']['decomposition'], changed['after']['decomposition'], changed['actor']),
                         ('COMPLETE', 'PARTIAL', 'bob'))
        shrunk = base_scope()
        shrunk['units'] = [unit('P1')]
        shrunk['entries'] = [entry('E1', 'P1')]
        with self.assertRaises(ValueError):
            self.store.save_scope(shrunk, 'bob')
        self.assertEqual(self.store.version('COV'), 2)
        self.store.save_scope(shrunk, 'bob', 'page out of scope per policy')
        removed = [e for e in self.store.denominator_events('COV') if e['kind'] == 'REMOVED']
        self.assertEqual(sorted(e['ref'] for e in removed), ['E2', 'P2', 'P3'])
        self.assertTrue(all(e['reason'] and e['version'] == 3 for e in removed))

    def test_missing_actor_is_rejected(self):
        with self.assertRaises(ValueError):
            self.store.save_scope(base_scope(), '', 'x')


class PersistenceTests(StoreCase):
    def test_workbench_view_is_scoped_and_readonly(self):
        import sqlite3
        from source_coverage_store import workbench_page
        root = Path(self.tmp.name)
        self.assertFalse(workbench_page(root, 'S', 'p')['available'])
        path = root / '.sael' / 'coverage' / 'source.sqlite3'
        path.parent.mkdir(parents=True)
        store = SourceCoverageStore(path)
        store.save_scope(base_scope(), 'alice', 'import')
        store.close()
        self.assertEqual(workbench_page(root, 'S', 'p')['scopes'][0]['scopeId'], 'COV')
        self.assertEqual(workbench_page(root, 'S', 'p', 'COV')['scopeId'], 'COV')
        with self.assertRaises(KeyError):
            workbench_page(root, 'other', 'p', 'COV')
        reader = SourceCoverageStore(path, readonly=True)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                reader.db.execute("DELETE FROM scopes")
        finally:
            reader.close()

    def test_aggregate_cache_is_versioned_and_returns_independent_values(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        with patch('source_coverage_store.ledger.aggregate', wraps=aggregate) as compute:
            first = self.store.aggregate('COV')
            first['sourceProcessing']['numerator'] = -1
            second = self.store.aggregate('COV')
            self.assertNotEqual(second['sourceProcessing']['numerator'], -1)
            self.assertEqual(compute.call_count, 1)
            self.store.update_entry('COV', 'E2', dict(processingState='RUNNING'), 'alice', 'start')
            self.store.aggregate('COV')
            self.assertEqual(compute.call_count, 2)

    def test_restart_reproduces_ledger_and_aggregate(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        self.store.update_entry('COV', 'E2', dict(processingState='RUNNING'), 'alice', 'start', attempt_ref='ATT-1')
        before = self.store.aggregate('COV')
        self.store.close()
        self.store = SourceCoverageStore(self.path)
        after = self.store.aggregate('COV')
        self.assertEqual(before, after)
        self.assertEqual(after['sourceProcessing']['byState']['RUNNING'], 1)
        self.assertEqual(after['sourceProcessing']['numerator'], 1)

    def test_loaded_scope_matches_saved_scope_aggregate(self):
        s = base_scope()
        self.store.save_scope(s, 'alice', 'import')
        self.assertEqual(aggregate(s)['details'], self.store.aggregate('COV')['details'])

    def test_cancel_and_retry_keep_attempt_history_and_counts(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        self.store.update_entry('COV', 'E2', dict(processingState='RUNNING'), 'w', 'start', attempt_ref='ATT-1')
        self.store.update_entry('COV', 'E2', dict(processingState='CANCELLED'), 'alice', 'user cancelled', attempt_ref='ATT-1')
        self.assertEqual(self.store.aggregate('COV')['sourceProcessing']['byState']['CANCELLED'], 1)
        self.store.update_entry('COV', 'E2', dict(processingState='QUEUED'), 'alice', 'retry', attempt_ref='ATT-2')
        self.store.update_entry('COV', 'E2', dict(processingState='COMPLETE', disposition='EXTRACTED', requirementRefs=['R1']),
                                'w', 'done', attempt_ref='ATT-2')
        got = self.store.aggregate('COV')
        self.assertEqual((got['sourceProcessing']['numerator'], got['sourceProcessing']['denominator']), (2, 2))
        self.assertEqual(self.store.load_scope('COV')['entries'][1]['attemptRefs'], ['A-E2', 'ATT-1', 'ATT-2'])
        log = self.store.audit('COV', 'E2')
        self.assertEqual([a['after']['processingState'] for a in log], ['RUNNING', 'CANCELLED', 'QUEUED', 'COMPLETE'])
        self.assertEqual(log[1]['before']['processingState'], 'RUNNING')
        self.assertEqual([a['attemptRef'] for a in log], ['ATT-1', 'ATT-1', 'ATT-2', 'ATT-2'])

    def test_invalid_updates_are_rejected_and_leave_state(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        for args in (('E2', dict(processingState='DONE'), 'a', 'r'), ('E2', dict(sourceId='Z'), 'a', 'r'),
                     ('E2', dict(reviewState='APPROVED'), '', 'r'), ('E2', dict(reviewState='APPROVED'), 'a', '')):
            with self.assertRaises(ValueError):
                self.store.update_entry('COV', *args)
        with self.assertRaises(KeyError):
            self.store.update_entry('COV', 'NOPE', dict(reviewState='APPROVED'), 'a', 'r')
        self.assertEqual(self.store.version('COV'), 1)
        self.assertEqual(self.store.audit('COV', 'E2'), [])

    def test_concurrent_updates_with_stale_version_conflict(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        other = SourceCoverageStore(self.path)
        self.addCleanup(other.close)
        other.update_entry('COV', 'E1', dict(reviewState='IN_REVIEW'), 'bob', 'start review', expected_version=1)
        with self.assertRaises(Conflict):
            self.store.update_entry('COV', 'E1', dict(reviewState='APPROVED'), 'alice', 'approve', expected_version=1)
        self.assertEqual(self.store.load_scope('COV')['entries'][0]['reviewState'], 'IN_REVIEW')

    def test_threaded_writers_are_serialised_and_audit_matches(self):
        scope_ = scope([unit('P1')], [entry('E%d' % i) for i in range(8)], denominatorState='PROVISIONAL')
        self.store.save_scope(scope_, 'alice', 'import')
        errors = []

        def work(i):
            store = SourceCoverageStore(self.path)
            try:
                for n in range(5):
                    store.update_entry('COV', 'E%d' % i, dict(reviewState='IN_REVIEW' if n % 2 == 0 else 'PENDING'), 'w%d' % i, 'n%d' % n)
            except Exception as exc:
                errors.append(exc)
            finally:
                store.close()

        threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.store.version('COV'), 1 + 40)
        self.assertEqual(len([a for a in self.store.audit('COV') if a['event'] == 'ENTRY_CHANGED']), 40)
        final = self.store.aggregate('COV')
        self.assertEqual(final['sourceProcessing']['denominator'], 8)
        self.assertEqual(final['storeVersion'], 41)

    def test_reader_never_sees_partial_scope_update(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        s = base_scope()
        s['entries'] = [entry('E1', 'P1'), entry('E2', 'P2'), entry('E3', 'P2')]
        self.store.save_scope(s, 'alice', 'added element')
        got = self.store.aggregate('COV')
        self.assertEqual((got['sourceProcessing']['denominator'], got['storeVersion']), (3, 2))

    def test_failed_save_rolls_back(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        bad = base_scope()
        bad['entries'] = [entry('E1', 'NOPE')]
        with self.assertRaises(ValueError):
            self.store.save_scope(bad, 'alice', 'x')
        with self.assertRaises(Conflict):
            self.store.save_scope(base_scope(), 'alice', 'x', expected_version=99)
        self.assertEqual(self.store.version('COV'), 1)
        self.assertEqual(self.store.aggregate('COV')['sourceProcessing']['denominator'], 2)


class AuditAndGenerationTests(StoreCase):
    def test_approval_withdrawal_keeps_prior_history(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        reason = dict(reason='page header', sourcePosition='p1')
        self.store.update_entry('COV', 'E1', dict(disposition='NOT_APPLICABLE', reviewState='APPROVED', **reason), 'alice', 'approve exclusion',
                                attempt_ref='ATT-9', now=100.0)
        self.store.update_entry('COV', 'E1', dict(reviewState='PENDING'), 'carol', 'approval withdrawn', now=200.0)
        log = self.store.audit('COV', 'E1')
        self.assertEqual([(a['actor'], a['at'], a['reason']) for a in log],
                         [('alice', 100.0, 'approve exclusion'), ('carol', 200.0, 'approval withdrawn')])
        self.assertEqual((log[1]['before']['reviewState'], log[1]['after']['reviewState']), ('APPROVED', 'PENDING'))
        self.assertEqual(log[0]['attemptRef'], 'ATT-9')
        self.assertEqual(self.store.load_scope('COV')['entries'][0]['reviewState'], 'PENDING')
        self.assertEqual(self.store.aggregate('COV')['sourceReview']['numerator'], 0)

    def test_source_parser_policy_profile_changes_create_new_generation_and_keep_old(self):
        self.store.save_scope(base_scope(), 'alice', 'import', now=1.0)
        for n, change in enumerate((dict(inventoryDigest='i2'), dict(decompositionDigest='d2'), dict(policyVersion='c2'),
                                    dict(profileId='p2')), start=2):
            result = self.store.save_scope(base_scope(**change), 'alice', 'version change %d' % n, now=float(n))
            self.assertTrue(result['newGeneration'])
            self.assertEqual(result['generation'], n)
            again = self.store.save_scope(base_scope(**change), 'alice', 'unchanged')
            self.assertEqual((again['newGeneration'], again['generation']), (False, n))
        hist = self.store.history('COV')
        self.assertEqual([h['status'] for h in hist], ['SUPERSEDED'] * 4 + ['CURRENT'])
        self.assertEqual(hist[0]['header']['inventoryDigest'], 'i')
        self.assertEqual(hist[1]['header']['inventoryDigest'], 'i2')
        self.assertEqual(hist[0]['supersededAt'], 2.0)

    def test_old_generation_stays_readable_and_is_superseded(self):
        self.store.save_scope(base_scope(), 'alice', 'import')
        self.store.update_entry('COV', 'E2', dict(processingState='FAILED'), 'w', 'failed', attempt_ref='ATT-1')
        self.store.save_scope(base_scope(policyVersion='c2'), 'alice', 'policy changed')
        old = self.store.load_scope('COV', generation=1)
        self.assertEqual(old['denominatorState'], 'SUPERSEDED')
        self.assertEqual(old['entries'][1]['processingState'], 'FAILED')
        self.assertEqual(self.store.aggregate('COV', generation=1)['scope']['denominatorState'], 'SUPERSEDED')
        self.assertEqual(self.store.aggregate('COV')['scope']['denominatorState'], 'PROVISIONAL')
        self.assertEqual(self.store.audit('COV', 'E2')[0]['generation'], 1)
        gen_events = [a for a in self.store.audit('COV') if a['event'] == 'SCOPE_GENERATION']
        self.assertEqual(len(gen_events), 2)
        self.assertEqual((gen_events[1]['before']['policyVersion'], gen_events[1]['after']['policyVersion']), ('c1', 'c2'))
        with self.assertRaises(KeyError):
            self.store.load_scope('COV', generation=7)


if __name__ == '__main__':
    unittest.main()
