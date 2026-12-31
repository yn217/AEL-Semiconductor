from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

from sael.analysis import high_order_exploration as high, high_order_jobs as jobs


class HighOrderJobsTests(unittest.TestCase):
    def test_budget_stop_and_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            model = SimpleNamespace(root=Path(directory), snapshot_id='S', profile='P')
            record = high.build_record('S', ['a', 'b'], 'simultaneous_k', 4, 5)
            manager = jobs.HighOrderJobs()

            def finish(jid):
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    status = manager.status(jid, model)
                    if status['state'] != 'RUNNING':
                        return status
                    time.sleep(.01)
                self.fail('Worker did not finish')

            stopped = finish(manager.start(model, record, expected_next=0, budget=2))
            self.assertEqual((stopped['state'], stopped['next']), ('STOPPED', '2'))
            done = finish(manager.start(model, record, expected_next=2, budget=5))
            self.assertEqual((done['state'], done['next']), ('COMPLETED', '5'))
