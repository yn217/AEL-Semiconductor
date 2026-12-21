from concurrent.futures import Future, ThreadPoolExecutor
from collections import OrderedDict
from pathlib import Path
import sys
from threading import Event, Lock
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model_loader import Model
from source_index import IndexCancelled


class SvUnitSingleFlightTest(unittest.TestCase):
    def test_named_unit_canceled_owner_allows_waiter_retry(self):
        model = self.model()
        model._sv_named_builds = {}
        model._sv_named_cache = {}
        entered, release, cancel = Event(), Event(), Event()
        def scan(source, token):
            if token is cancel:
                entered.set()
                release.wait(5)
                raise IndexCancelled('canceled')
            return {'m': [(1, 2, 1, 1)]}
        with patch('sv_adapter.named_design_units', side_effect=scan) as mocked:
            with ThreadPoolExecutor(max_workers=2) as pool:
                owner = pool.submit(model.sv_named_units, 'RTL', cancel)
                self.assertTrue(entered.wait(2))
                waiter = pool.submit(model.sv_named_units, 'RTL')
                cancel.set()
                release.set()
                with self.assertRaises(IndexCancelled):
                    owner.result(timeout=3)
                self.assertIn('m', waiter.result(timeout=3)[0])
            self.assertEqual(mocked.call_count, 2)
        self.assertFalse(model._sv_named_builds)

    def test_named_unit_scan_shared_by_concurrent_requests(self):
        model = self.model()
        model._sv_named_builds = {}
        model._sv_named_cache = {}
        entered, release = Event(), Event()
        def scan(source, cancel):
            entered.set()
            release.wait(5)
            return {'m': [(1, 2, 1, 1)]}
        with patch('sv_adapter.named_design_units', side_effect=scan) as mocked:
            with ThreadPoolExecutor(max_workers=4) as pool:
                owner = pool.submit(model.sv_named_units, 'RTL')
                self.assertTrue(entered.wait(2))
                waiters = [pool.submit(model.sv_named_units, 'RTL') for _ in range(3)]
                release.set()
                result = owner.result(timeout=3)
                self.assertTrue(all(f.result(timeout=3) is result for f in waiters))
            self.assertEqual(mocked.call_count, 1)

    def model(self):
        model = Model.__new__(Model)
        model.sources = {"RTL": object()}
        model.sv_unit_ranges = {}
        model._sv_unit_builds = {}
        model._sv_unit_lock = Lock()
        model._sv_outlines = {}
        model._sv_fold_units = {}
        model._sv_fold_ends = OrderedDict()
        return model

    def test_fold_window_uses_indexed_boundaries_and_reuses_unit_scan(self):
        model = self.model()
        model.sv_unit_ranges["RTL"] = {"fifo": [(10, 80, 2, 1), (90, 120, 12, 3)],
                                       "ctrl": [(0, 8, 1, 1)]}
        from types import SimpleNamespace
        calls = []
        def coordinate(end):
            calls.append(end)
            return {8: 1, 80: 9, 120: 15}[end], 1
        model.sources["RTL"] = SimpleNamespace(coordinate_at_byte=coordinate)
        self.assertEqual(model.sv_fold_window("RTL", 2, 10), dict(items=[
            dict(name="fifo", line=2, column=1, endLine=9)], overflow=False))
        self.assertEqual(model.sv_fold_window("RTL", 11, 15)["items"][0]["endLine"], 15)
        self.assertEqual(model.sv_fold_window("RTL", 16, 20)["items"], [])
        model.sv_fold_window("RTL", 2, 10)
        self.assertEqual(calls.count(80), 1)
        with self.assertRaises(ValueError):
            model.sv_fold_window("RTL", 1, 193)

    def test_outline_pages_preserve_source_order_and_duplicate_names(self):
        model = self.model()
        model.sv_unit_ranges["RTL"] = {
            "fifo": [(40, 70, 8, 2), (100, 120, 15, 1)],
            "ctrl": [(0, 30, 1, 1)]}
        first = model.sv_outline_page("RTL", 0, 2)
        second = model.sv_outline_page("RTL", 2, 2)
        self.assertEqual(first["total"], 3)
        self.assertEqual([r["name"] for r in first["items"]], ["ctrl", "fifo"])
        self.assertEqual(second["items"], [dict(name="fifo", line=15, column=1)])
        self.assertEqual(model.sv_outline_page("RTL", 10, 2)["items"], [])
        with self.assertRaises(ValueError):
            model.sv_outline_page("RTL", 0, 101)

    def test_concurrent_requests_share_scan(self):
        model = self.model()
        entered, release = Event(), Event()
        units = {"fifo": [(0, 20, 1, 1)]}
        def scan(*args):
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            return units
        with patch("sv_adapter.module_units", side_effect=scan) as scan_mock, ThreadPoolExecutor(2) as pool:
            first = pool.submit(model.sv_units, "RTL")
            self.assertTrue(entered.wait(5))
            second = pool.submit(model.sv_units, "RTL")
            release.set()
            self.assertIs(first.result(5), units)
            self.assertIs(second.result(5), units)
            self.assertEqual(scan_mock.call_count, 1)

    def test_canceled_owner_does_not_publish_partial_index(self):
        model = self.model()
        with patch("sv_adapter.module_units", side_effect=[IndexCancelled(), {"fifo": []}]):
            with self.assertRaises(IndexCancelled):
                model.sv_units("RTL")
            self.assertEqual(model.sv_unit_ranges, {})
            self.assertEqual(model.sv_units("RTL"), {"fifo": []})

    def test_waiter_cancellation_does_not_cancel_owner(self):
        model = self.model()
        entered, release, cancel = Event(), Event(), Event()
        def scan(*args):
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            return {"fifo": []}
        with patch("sv_adapter.module_units", side_effect=scan), ThreadPoolExecutor(2) as pool:
            owner = pool.submit(model.sv_units, "RTL")
            self.assertTrue(entered.wait(5))
            cancel.set()
            try:
                with self.assertRaises(IndexCancelled):
                    model.sv_units("RTL", cancel)
            finally:
                release.set()
            self.assertEqual(owner.result(5), {"fifo": []})

    def test_waiter_retries_after_owner_cancels(self):
        model = self.model()
        entered, waiting, release = Event(), Event(), Event()
        class ObservedFuture(Future):
            def result(self, *args, **kwargs):
                waiting.set()
                return super().result(*args, **kwargs)
        def scan(source, cancel):
            if not entered.is_set():
                entered.set()
                if not release.wait(5):
                    raise TimeoutError()
                raise IndexCancelled()
            return {"fifo": []}
        with (patch("model_loader.Future", ObservedFuture),
              patch("sv_adapter.module_units", side_effect=scan) as scan_mock,
              ThreadPoolExecutor(2) as pool):
            owner = pool.submit(model.sv_units, "RTL")
            self.assertTrue(entered.wait(5))
            waiter = pool.submit(model.sv_units, "RTL")
            try:
                self.assertTrue(waiting.wait(5))
            finally:
                release.set()
            with self.assertRaises(IndexCancelled):
                owner.result(5)
            self.assertEqual(waiter.result(5), {"fifo": []})
            self.assertEqual(scan_mock.call_count, 2)
