import tempfile
import json
import unittest
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import run_workbench as rw
from run_ledger import LedgerError


class RunWorkbenchTest(unittest.TestCase):
    def test_event_pages_exclude_sensitive_details_and_other_tasks(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        db.execute('CREATE TABLE events(seq INTEGER, ts REAL, task_id TEXT, kind TEXT, detail TEXT)')
        db.executemany('INSERT INTO events VALUES(?,?,?,?,?)', [
            (1, 1, 'T', 'start', 'secret'), (2, 2, 'T', 'finish', 'secret'), (3, 3, 'U', 'other', 'secret')])
        page = rw.detail_rows(SimpleNamespace(db=db), 'T', 'events', limit=1)
        self.assertEqual(page['items'], [dict(seq=2, ts=2, kind='finish')])
        self.assertEqual((page['total'], page['nextOffset']), (2, 1))
        first = rw.event_cursor_page(SimpleNamespace(db=db), 'T', limit=1)
        second = rw.event_cursor_page(SimpleNamespace(db=db), 'T', first['nextBefore'], limit=1)
        self.assertEqual(first['items'], page['items'])
        self.assertEqual(second['items'], [dict(seq=1, ts=1, kind='start')])
        self.assertIsNone(second['nextBefore'])
        with self.assertRaises(ValueError):
            rw.event_cursor_page(SimpleNamespace(db=db), 'T', before=-1)

    def test_lease_observation_does_not_claim_worker_liveness(self):
        self.assertEqual(rw.lease_observation('RUNNING', 10, 11), 'EXPIRED')
        self.assertEqual(rw.lease_observation('LEASED', 12, 11), 'WITHIN_DEADLINE')
        self.assertEqual(rw.lease_observation('PAUSE_REQUESTED', None, 11), 'UNKNOWN')
        self.assertEqual(rw.lease_observation('COMPLETE', 12, 11), 'NOT_APPLICABLE')

    def test_priority_preview_apply_requires_current_queue(self):
        entry = dict(occurrenceId='A', perspectiveId='P', perspectiveRevision=1)
        tasks = [dict(taskId=t, status='PLANNED', inputDigest='input', primary=[entry],
                      supplementary=[], dependencies=[], passId='primary') for t in ('T1', 'T2')]
        shard = dict(plan=dict(planId='plan', scopeDigest='scope', projectId='project', snapshotId='snap',
                               profileId='profile', tasks=tasks), occurrenceRefs={'A': dict(digest='a')})
        with tempfile.TemporaryDirectory() as root, patch('run_workbench.load', return_value=('digest', shard)):
            def act(task, op, payload=None):
                return rw.action(root, 'snap', 'profile', task, op, 'worker', 'test', 'digest', payload)
            act('T1', 'initialize')
            metrics = rw.queue_page(root, 'snap', 'profile', 'T1')['metrics']
            self.assertEqual((metrics['expected'], metrics['committed'], metrics['remaining']), (2, 0, 2))
            self.assertIsNone(metrics['approved'])
            preview = act('T2', 'priority-preview', dict(priority=-10))
            self.assertEqual((preview['oldPosition'], preview['newPosition']), (2, 1))
            act('T2', 'priority-apply', dict(priority=-10, digest=preview['digest']))
            act('T2', 'claim')
            with self.assertRaises(LedgerError):
                act('T2', 'priority-apply', dict(priority=-10, digest=preview['digest']))
            self.assertEqual(act('T1', 'plan-pause')['planState'], 'PAUSED')
            self.assertEqual(rw.page(root, 'snap', 'profile', 'T2')['state'], 'RUNNING')
            with self.assertRaises(ValueError):
                act('T1', 'claim')
            with self.assertRaises(LedgerError):
                act('T1', 'plan-pause')
            self.assertEqual(act('T1', 'plan-resume')['planState'], 'ACTIVE')
            self.assertEqual(act('T1', 'claim')['state'], 'RUNNING')

    def test_cancel_requires_current_state_and_exact_stop_confirmation(self):
        entry = dict(occurrenceId='A', perspectiveId='P', perspectiveRevision=1)
        task = dict(taskId='T', status='PLANNED', inputDigest='input', primary=[entry],
                    supplementary=[], dependencies=[], passId='primary')
        shard = dict(plan=dict(planId='plan', scopeDigest='scope', projectId='project', snapshotId='snap',
                               profileId='profile', tasks=[task]), occurrenceRefs={'A': dict(digest='a')})
        with tempfile.TemporaryDirectory() as root, patch('run_workbench.load', return_value=('digest', shard)):
            def act(op, payload=None):
                return rw.action(root, 'snap', 'profile', 'T', op, 'worker', 'test', 'digest', payload)
            act('initialize')
            lease = act('claim')
            impact = act('cancel-preview')
            with self.assertRaises(LedgerError):
                act('cancel', dict(state='READY', generation=lease['generation'], impactDigest=impact['impactDigest']))
            with self.assertRaises(ValueError):
                act('cancel', dict(state='RUNNING', generation=lease['generation']))
            state = act('cancel', dict(state='RUNNING', generation=lease['generation'], impactDigest=impact['impactDigest']))
            self.assertEqual(state['state'], 'CANCEL_REQUESTED')
            with self.assertRaises(ValueError):
                act('confirm-cancel', dict(attempt=lease['attempt'], generation=lease['generation'], stopped=False))
            state = act('confirm-cancel', dict(attempt=lease['attempt'], generation=lease['generation'], stopped=True))
            self.assertEqual(state['state'], 'CANCELLED')
            self.assertEqual(len(state['remaining']), 1)

    def test_structured_contract_gates_registration(self):
        entry = dict(occurrenceId='A', perspectiveId='P', perspectiveRevision=1)
        task = dict(taskId='T', status='PLANNED', inputDigest='input', primary=[entry],
                    supplementary=[], dependencies=[], passId='primary')
        shard = dict(plan=dict(planId='plan', scopeDigest='scope', projectId='project', snapshotId='snap',
                               profileId='profile', tasks=[task], passes=[dict(passId='primary')]), occurrenceRefs={'A': dict(digest='a')})
        def manifest(root, shard, task, attempt):
            return dict(contractVersion='candidate-1', taskId='T', attemptId=attempt, scopeDigest='scope',
                inputDigest='input', passId='primary', requireScopeEvidence=True,
                expected={rw.key(entry): entry}, occurrences={'A': dict(locators={'L': 'Reset holds'})})
        with tempfile.TemporaryDirectory() as root, patch('run_workbench.load', return_value=('digest', shard)), \
                patch('run_workbench.structured_manifest', side_effect=manifest):
            act = lambda op, payload=None: rw.action(root, 'snap', 'profile', 'T', op, 'worker', 'test',
                                                     'digest', payload)
            act('initialize')
            lease = act('claim')
            ident = dict(contractVersion='candidate-1', taskId='T', attemptId=lease['attempt'],
                         scopeDigest='scope', inputDigest='input', passId='primary')
            record = dict(type='obligation', **ident, obligationId=rw.key(entry), **entry,
                disposition='EXTRACTED', findings=[], unprocessedRanges=[], requirements=[dict(
                    localDraftId='D', origin='EXPLICIT', statement='Reset holds',
                    unformalized=dict(text='Reset holds', reason='no symbols'),
                    evidence=[dict(occurrenceId='A', locatorRef='L', quote='Reset holds')], unresolvedFields=[])])
            raw = '\n'.join(map(json.dumps, [dict(type='header', **ident), record,
                                             dict(type='trailer', returnedCount=1)])) + '\n'
            payload = dict(attempt=lease['attempt'], generation=lease['generation'], raw=raw)
            self.assertTrue(act('preview-contract', payload)['headerValid'])
            array_preview = act('preview-contract', dict(payload, raw=json.dumps([record]), format='json-array'))
            self.assertTrue(array_preview['headerValid'])
            self.assertEqual(array_preview['adapterLog'][0]['code'], 'ARRAY_CONVERTED')
            result = act('submit-contract', payload)
            self.assertEqual(len(result['registration']['summary']['committed']), 1)
            with self.assertRaises(ValueError):
                act('submit-contract', dict(payload, raw=raw + ' '))

    def test_checked_jsonl_quarantines_duplicate_and_commits_valid(self):
        entries = [dict(occurrenceId=o, perspectiveId='P', perspectiveRevision=1) for o in 'ABC']
        task = dict(taskId='T', status='PLANNED', inputDigest='input', primary=entries,
                    supplementary=[], dependencies=[], passId='primary')
        shard = dict(plan=dict(planId='plan', scopeDigest='scope', projectId='project', snapshotId='snap',
                               profileId='profile', tasks=[task]),
                     occurrenceRefs={o: dict(digest=o.lower()) for o in 'ABC'})
        with tempfile.TemporaryDirectory() as root, patch('run_workbench.load', return_value=('digest', shard)):
            act = lambda op, payload=None: rw.action(root, 'snap', 'profile', 'T', op, 'worker', 'test',
                                                     'digest', payload)
            act('initialize')
            lease = act('claim')
            def record(o):
                return dict(taskId='T', attemptId=lease['attempt'], sourceOccurrenceId=o, perspectiveId='P',
                    version='1', passId='primary', inputDigest='input', result='REQUIREMENTS',
                    requirements=['rule'], evidence=[dict(occurrenceId=o, digest=o.lower())])
            raw = '\n'.join(json.dumps(r) for r in [record('A'), record('A'),
                dict(record('B'), requirements=['representative rule'])]) + '\n{"broken":'
            payload = dict(attempt=lease['attempt'], generation=lease['generation'], raw=raw,
                           finish=dict(finishReason='length', completionMarker=True), usage=None)
            preview = act('preview-output', payload)
            self.assertEqual(preview['termination'], 'TRUNCATED')
            self.assertEqual(preview['acceptedCount'], 1)
            with self.assertRaises(ValueError):
                act('submit-output', payload)
            with self.assertRaises(ValueError):
                act('submit-output', dict(payload, raw=raw + ' '))
            with self.assertRaises(ValueError):
                act('submit', {})

    def test_partial_replay_and_resume(self):
        entry = lambda oid: dict(occurrenceId=oid, perspectiveId='P', perspectiveRevision=1)
        task = dict(taskId='T', status='PLANNED', inputDigest='input', primary=[entry('A'), entry('B')],
                    supplementary=[], dependencies=[], passId='primary')
        shard = dict(plan=dict(planId='plan', scopeDigest='scope', projectId='project', snapshotId='snap',
                               profileId='profile', tasks=[task]),
                     occurrenceRefs={'A': dict(digest='a'), 'B': dict(digest='b')})
        with tempfile.TemporaryDirectory() as root, patch('run_workbench.load', return_value=('digest', shard)):
            act = lambda op, payload=None: rw.action(root, 'snap', 'profile', 'T', op, 'worker', 'test', 'digest',
                                                     payload, _checked=True)
            act('initialize')
            lease = act('claim')
            a, b = rw.key(entry('A')), rw.key(entry('B'))
            result = dict(obligationId=a, inputDigest='input', evidence=[dict(occurrenceId='A', digest='a')])
            payload = dict(attempt=lease['attempt'], generation=lease['generation'], inputDigest='input', results={a: result})
            self.assertEqual(act('submit', payload)['summary']['committed'], [a])
            self.assertTrue(act('submit', payload)['replayed'])
            self.assertEqual(rw.page(root, 'snap', 'profile', 'T')['remaining'], [b])
            act('resume')
            new = act('claim')
            self.assertGreater(new['generation'], lease['generation'])
            bad = dict(payload, attempt=new['attempt'], generation=new['generation'],
                       results={b: dict(result, obligationId=b)})
            with self.assertRaises(ValueError):
                act('submit', bad)
            result_b = dict(obligationId=b, inputDigest='input', evidence=[dict(occurrenceId='B', digest='b')])
            act('submit', dict(bad, results={b: result_b}))
            self.assertEqual(rw.page(root, 'snap', 'profile', 'T')['state'], 'COMPLETE')
