import sys
import threading
import time
import unittest
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from elaboration_jobs import ElaborationJobs
import elaboration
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
        publishable = {'status': 'elaborated', 'items': [
            dict(path='top', parent=None, artifactId='ART-RTL', line=1)]}
        with patch('elaboration_jobs.elaboration.run', return_value=publishable) as run:
            job = jobs.start(model)
            self.wait_for(jobs, job, 'completed')
            self.assertEqual(jobs.start(model)['state'], 'completed')
            self.assertEqual(model.elaboration_result, publishable)
            run.assert_called_once()

    def test_unpublishable_result_is_not_current(self):
        model = SimpleNamespace(snapshot_id='snapshot')
        jobs = ElaborationJobs(threading.BoundedSemaphore(1))
        with patch('elaboration_jobs.elaboration.run', return_value={'status': 'error', 'items': []}):
            job = jobs.start(model)
            self.wait_for(jobs, job, 'failed')
        self.assertFalse(hasattr(model, 'elaboration_result'))
        self.assertFalse(model.elaboration_publication['published'])
        self.assertEqual(jobs.get(job['jobId'], 'snapshot')['errorCode'], 'not_publishable')

    def test_cancel_stops_real_worker_process(self):
        cancel = threading.Event()
        processes = []
        popen = subprocess.Popen

        def slow_worker(_command, **kwargs):
            process = popen([sys.executable, '-c', 'import sys,time; sys.stdin.read(); time.sleep(10)'], **kwargs)
            processes.append(process)
            timer = threading.Timer(.3, cancel.set)
            timer.start()
            return process

        with patch.object(elaboration, 'payload', return_value={}), \
             patch.object(elaboration.subprocess, 'Popen', side_effect=slow_worker):
            with self.assertRaises(IndexCancelled):
                elaboration.run(SimpleNamespace(), cancel_event=cancel)
        self.assertEqual(len(processes), 1)
        self.assertIsNotNone(processes[0].poll())

    def test_failure_is_actionable_and_never_published(self):
        model = SimpleNamespace(snapshot_id='snapshot')
        jobs = ElaborationJobs(threading.BoundedSemaphore(1))
        with patch('elaboration_jobs.elaboration.run', side_effect=subprocess.TimeoutExpired('worker', 20)):
            job = jobs.start(model)
            self.wait_for(jobs, job, 'failed')
        result = jobs.get(job['jobId'], 'snapshot')
        self.assertEqual(result['errorCode'], 'timeout')
        self.assertFalse(hasattr(model, 'elaboration_result'))
