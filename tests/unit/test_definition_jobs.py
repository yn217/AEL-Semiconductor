from pathlib import Path
import sys
from threading import Event
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from definition_jobs import DefinitionJobs


class DefinitionJobsTest(unittest.TestCase):
    def test_shared_lookup_capacity_and_retry(self):
        jobs = DefinitionJobs(workers=1, capacity=1)
        release, started = Event(), Event()
        calls = []
        def compute():
            calls.append(1)
            started.set()
            release.wait(5)
            return {"name": "clk"}
        try:
            self.assertEqual(jobs.lookup("a", compute), ("running", None))
            self.assertTrue(started.wait(2))
            self.assertEqual(jobs.lookup("a", compute), ("running", None))
            self.assertEqual(jobs.lookup("b", compute), ("busy", None))
            release.set()
            deadline = time.monotonic() + 3
            while True:
                result = jobs.lookup("a", compute)
                if result[0] == "ready":
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
            self.assertEqual(result[1], {"name": "clk"})
            self.assertEqual(len(calls), 1)
        finally:
            release.set()
            jobs.close()

    def test_failed_lookup_can_be_retried(self):
        jobs = DefinitionJobs(workers=1, capacity=1)
        def fail():
            raise ValueError("invalid source")
        try:
            deadline = time.monotonic() + 3
            while True:
                try:
                    jobs.lookup("a", fail)
                except ValueError:
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
            self.assertEqual(jobs.lookup("a", lambda: None)[0] in ("running", "ready"), True)
        finally:
            jobs.close()
