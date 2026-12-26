import tempfile
import json
import unittest
from unittest.mock import patch

import run_workbench as rw
from run_ledger import LedgerError


class RunWorkbenchTest(unittest.TestCase):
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
            result = act('submit-output', payload)
            self.assertEqual(len(result['registration']['summary']['committed']), 1)
            self.assertEqual(len(rw.page(root, 'snap', 'profile', 'T')['remaining']), 2)
            diagnostic = next(d for d in preview['diagnostics'] if d['kind'] == 'TRN-008')
            review = act('resolve-output', dict(attempt=lease['attempt'], diagnostic=diagnostic['diagnosticId'],
                                                certainty='DISMISSED'))
            self.assertTrue(any(d['certainty'] == 'DISMISSED' for d in review['diagnostics']))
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
