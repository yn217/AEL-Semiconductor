import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sael.ai.ai_provider_adapter import policy_from_dict
from sael.ai.ai_task_planner import digest
from sael.ai.subscription_execution_journal import SubscriptionJournal


def package(attempt='A', generation=1, task='T'):
    p = dict(taskId=task, inputDigest='input', shardDigest='shard', passId='pass',
             contractHeader=dict(scopeDigest='scope'), attempt=attempt, generation=generation,
             primary=[dict(occurrenceId='S')], supplementary=[])
    return dict(p, packageDigest=digest(p))


def result(p, failure=None):
    raw = b'raw response'
    return dict(attempt=p['attempt'], generation=p['generation'], packageDigest=p['packageDigest'],
                raw=raw, rawDigest=hashlib.sha256(raw).hexdigest(), exitCode=0,
                failureReason=failure, semanticReview='PENDING')


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'journal.sqlite3'
        self.journal = SubscriptionJournal(self.path)
        self.profile = dict(providerId='fixture')
        self.policy = policy_from_dict(dict(id='policy'))
        self.manifest = [dict(artifactId='S', classification='public')]

    def register(self, p, **kw):
        return self.journal.register(p, self.profile, self.policy, self.manifest, **kw)

    def run_attempt(self, p):
        return self.journal.run(p, self.profile, self.policy, self.manifest, None, lease_current=lambda _: True)

    def test_work_history_page_is_readonly_and_scoped(self):
        import sqlite3
        from contextlib import closing
        self.register(package())
        with closing(sqlite3.connect(self.path)) as db:
            work = db.execute('SELECT work_digest FROM attempts WHERE id=?', ('A',)).fetchone()[0]
        page = SubscriptionJournal.work_history_page(self.path, work, 0, 1)
        self.assertEqual(page['total'], 1)
        self.assertEqual(page['items'][0]['attempt'], 'A')
        self.assertEqual(SubscriptionJournal.work_history_page(self.path, work, 1, 1)['items'], [])
        self.assertEqual(SubscriptionJournal.work_history_page(self.path, 'other')['total'], 0)
        with self.assertRaises(ValueError):
            SubscriptionJournal.work_history_page(self.path, work, -1)

    def test_staged_output_survives_restart_and_cannot_redispatch(self):
        p = package()
        self.register(p)
        with patch('sael.ai.subscription_execution_journal.harness.execute', return_value=result(p)) as execute:
            self.assertEqual(self.run_attempt(p)['state'], 'pending_validation')
            self.journal = SubscriptionJournal(self.path)
            self.assertEqual(self.journal.raw_result('A')[0], b'raw response')
            with self.assertRaisesRegex(ValueError, 'not pending'):
                self.run_attempt(p)
            execute.assert_called_once()

    def test_quota_hold_persists_until_explicit_release(self):
        first, second = package(), package('B', 1, 'other')
        self.register(first)
        with patch('sael.ai.subscription_execution_journal.harness.execute',
                   return_value=result(first, 'QUOTA_EXHAUSTED')):
            self.assertEqual(self.run_attempt(first)['state'], 'failed')
        self.journal = SubscriptionJournal(self.path)
        hold = self.journal.provider_hold('fixture')
        self.assertEqual(hold['reason'], 'QUOTA_EXHAUSTED')
        identity = self.register(first)
        scoped = SubscriptionJournal.work_holds(self.path, identity['workDigest'])
        self.assertEqual(scoped[0]['token'], hold['token'])
        self.assertEqual(SubscriptionJournal.work_holds(self.path, 'unrelated'), [])
        second_identity = self.register(second)
        with patch('sael.ai.subscription_execution_journal.harness.execute') as execute:
            self.assertEqual(self.run_attempt(second)['state'], 'provider_hold')
            execute.assert_not_called()
        self.assertEqual(SubscriptionJournal.work_holds(self.path, second_identity['workDigest'])[0]['token'], hold['token'])
        with self.assertRaises(ValueError):
            self.journal.release_provider('fixture', 'stale', actor='reviewer', reason='restored')
        self.journal.release_provider('fixture', hold['token'], actor='reviewer', reason='restored')
        self.assertIsNone(self.journal.provider_hold('fixture'))
        self.assertEqual(SubscriptionJournal.work_holds(self.path, second_identity['workDigest']), [])

    def test_uncertain_retry_requires_authority_new_generation_and_same_work(self):
        p = package()
        self.register(p)
        with patch('sael.ai.subscription_execution_journal.harness.execute', side_effect=RuntimeError()):
            with self.assertRaises(RuntimeError):
                self.run_attempt(p)
        self.assertEqual(self.journal.status('A')['state'], 'uncertain')
        for new, opts in ((package('B', 2), {}), (package('B', 1), dict(authorized=True, reason='retry')),
                          (package('B', 2, 'other'), dict(authorized=True, reason='retry'))):
            with self.assertRaises(ValueError):
                self.register(new, retry_of='A', **opts)
        self.register(package('B', 2), retry_of='A', authorized=True, reason='retry')
        self.assertEqual(self.journal.status('A')['state'], 'superseded')
        self.assertEqual(self.journal.status('B')['state'], 'pending')

    def test_recovery_fences_inflight_result(self):
        p = package()
        self.register(p)
        def interrupted(*args, **kwargs):
            self.assertTrue(args[-1](p))
            self.journal.mark_uncertain('A', authorized=True, reason='worker lost')
            self.assertFalse(args[-1](p))
            return result(p)
        with patch('sael.ai.subscription_execution_journal.harness.execute', side_effect=interrupted):
            with self.assertRaisesRegex(ValueError, 'stale'):
                self.run_attempt(p)
        self.assertEqual(self.journal.status('A')['state'], 'uncertain')
        with self.assertRaises(ValueError):
            self.journal.raw_result('A')

    def test_requested_cancel_fences_output_and_records_stop(self):
        p = package()
        self.register(p)
        live = [True]
        def stop_worker(*args, **kwargs):
            self.assertTrue(self.journal.request_cancel(p, actor='operator', reason='stop'))
            live[0] = False
            self.assertTrue(kwargs['cancelled']())
            self.assertFalse(args[-1](p))
            return result(p, 'USER_CANCELLED')
        with patch('sael.ai.subscription_execution_journal.harness.execute', side_effect=stop_worker):
            state = self.journal.run(p, self.profile, self.policy, self.manifest, None,
                                     lease_current=lambda _: live[0])
        self.assertEqual(state['state'], 'cancelled')
        with self.assertRaises(ValueError):
            self.journal.raw_result('A')

    def test_policy_change_and_corrupt_result_rejected(self):
        p = package()
        self.register(p)
        self.profile['providerId'] = 'different'
        with self.assertRaisesRegex(ValueError, 'identity'):
            self.run_attempt(p)
        self.profile['providerId'] = 'fixture'
        with patch('sael.ai.subscription_execution_journal.harness.execute', return_value=dict(result(p), raw=b'changed')):
            with self.assertRaisesRegex(ValueError, 'digest'):
                self.run_attempt(p)
        self.assertEqual(self.journal.status('A')['state'], 'uncertain')

    def test_unlinked_repeat_and_expired_host_lease_never_dispatch(self):
        p = package()
        self.register(p)
        with self.assertRaisesRegex(ValueError, 'explicit retry'):
            self.register(package('B', 2))
        with patch('sael.ai.subscription_execution_journal.harness.execute') as execute:
            with self.assertRaisesRegex(ValueError, 'host lease'):
                self.journal.run(p, self.profile, self.policy, self.manifest, None, lease_current=lambda _: False)
            execute.assert_not_called()


if __name__ == '__main__':
    unittest.main()
