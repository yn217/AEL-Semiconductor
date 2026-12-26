import tempfile
import unittest
from unittest.mock import patch

import run_workbench as rw
from run_ledger import LedgerError


class RunWorkbenchTest(unittest.TestCase):
    def test_partial_replay_and_resume(self):
        entry = lambda oid: dict(occurrenceId=oid, perspectiveId='P', perspectiveRevision=1)
        task = dict(taskId='T', status='PLANNED', inputDigest='input', primary=[entry('A'), entry('B')],
                    supplementary=[], dependencies=[], passId='primary')
        shard = dict(plan=dict(planId='plan', scopeDigest='scope', projectId='project', snapshotId='snap',
                               profileId='profile', tasks=[task]),
                     occurrenceRefs={'A': dict(digest='a'), 'B': dict(digest='b')})
        with tempfile.TemporaryDirectory() as root, patch('run_workbench.load', return_value=('digest', shard)):
            act = lambda op, payload=None: rw.action(root, 'snap', 'profile', 'T', op, 'worker', 'test', 'digest', payload)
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
