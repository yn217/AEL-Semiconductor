import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from elaboration_jobs import ElaborationJobs
from source_index import Changed, IndexCancelled


class ElaborationJobTests(unittest.TestCase):
    def wait_for(self, jobs, job, state):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = jobs.get(job['jobId'], job['snapshotId'])
            if result['state'] == state:
                return
            time.sleep(.01)
        self.fail('job did not reach ' + state)

    def test_deduplicate_cancel_and_do_not_publish_partial_result(self):
        entered = threading.Event()
        def run(model, cancel_event):
            entered.set()
            if not cancel_event.wait(3):
                raise AssertionError('cancel missing')
            raise IndexCancelled()
        model = SimpleNamespace(snapshot_id='snapshot')
        jobs = ElaborationJobs(threading.BoundedSemaphore(1))
        with patch('elaboration_jobs.elaboration.run', side_effect=run):
            job = jobs.start(model)
            self.assertTrue(entered.wait(2))
            self.assertEqual(jobs.start(model)['jobId'], job['jobId'])
            with self.assertRaises(RuntimeError):
                jobs.start(SimpleNamespace(snapshot_id='other'))
            with self.assertRaises(Changed):
                jobs.get(job['jobId'], 'other')
            jobs.get(job['jobId'], 'snapshot', cancel=True)
            self.wait_for(jobs, job, 'canceled')
        self.assertFalse(hasattr(model, 'elaboration_result'))

    def test_completed_result_is_reused(self):
        model = SimpleNamespace(snapshot_id='snapshot')
        jobs = ElaborationJobs(threading.BoundedSemaphore(1))
        with patch('elaboration_jobs.elaboration.run', return_value={'items': []}) as run:
            job = jobs.start(model)
            self.wait_for(jobs, job, 'completed')
            self.assertEqual(jobs.start(model)['state'], 'completed')
            self.assertEqual(model.elaboration_result, {'items': []})
            run.assert_called_once()
