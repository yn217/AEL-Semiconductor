from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import State


class ImpactReportConcurrency(unittest.TestCase):
    def test_failed_report_can_be_retried(self):
        state = State.__new__(State)
        state.impact_report_lock = threading.Lock()
        state.impact_reports, state.impact_builds = OrderedDict(), {}
        state.impact_build_slots = threading.BoundedSemaphore(2)
        old = SimpleNamespace(root='p', profile='default', snapshot_id='old')
        new = SimpleNamespace(root='p', profile='default', snapshot_id='new')
        with patch('change_impact.compare', side_effect=[ValueError('failed'), ['ok']]):
            with self.assertRaises(ValueError):
                state.impact_report(old, new)
            self.assertFalse(state.impact_builds)
            self.assertEqual(state.impact_report(old, new), ['ok'])

    def test_inflight_reports_are_not_evicted(self):
        state = State.__new__(State)
        state.impact_report_lock = threading.Lock()
        state.impact_reports = OrderedDict()
        state.impact_builds = {}
        state.impact_build_slots = threading.BoundedSemaphore(2)
        entered, release = threading.Event(), threading.Event()
        lock, calls = threading.Lock(), Counter()
        def compare(old, current):
            with lock:
                calls[current.snapshot_id] += 1
                if len(calls) == 2:
                    entered.set()
            if not release.wait(5):
                raise TimeoutError('test release')
            return [current.snapshot_id]
        def model(id):
            return SimpleNamespace(root='p', profile='default', snapshot_id=id)
        old = model('old')
        with patch('change_impact.compare', side_effect=compare), ThreadPoolExecutor(4) as pool:
            a = pool.submit(state.impact_report, old, model('a'))
            b = pool.submit(state.impact_report, old, model('b'))
            try:
                self.assertTrue(entered.wait(3))
                c = pool.submit(state.impact_report, old, model('c'))
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    with state.impact_report_lock:
                        if len(state.impact_builds) == 3:
                            break
                    time.sleep(.01)
                else:
                    self.fail('third report was not registered')
                with state.impact_report_lock:
                    pending = next(f for key, f in state.impact_builds.items() if key[-1] == 'a')
                joined = threading.Event()
                original_result = pending.result
                def wait_for_report(*args, **kwargs):
                    joined.set()
                    return original_result(*args, **kwargs)
                with patch.object(pending, 'result', side_effect=wait_for_report):
                    duplicate = pool.submit(state.impact_report, old, model('a'))
                    self.assertTrue(joined.wait(3))
            finally:
                release.set()
            self.assertIs(a.result(3), duplicate.result(3))
            b.result(3)
            c.result(3)
        self.assertEqual(calls, Counter(a=1, b=1, c=1))
        self.assertLessEqual(len(state.impact_reports), 2)
