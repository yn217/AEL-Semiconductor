from pathlib import Path
from contextlib import closing
import tempfile
import sqlite3
import unittest

from sec036_benchmark import coordinates, measure, run


class BenchmarkTest(unittest.TestCase):
    def test_checkpoint_and_exact_counts(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "bench.sqlite3"
            partial = run(path, 10, batch=5000, interrupt_at=1)
            self.assertEqual(partial["state"], "CHECKPOINTED")
            result = run(path, 10, batch=5000)
            self.assertEqual(result["resumedFrom"], 5000)
            self.assertEqual(result["correctness"], "PASS")
            self.assertEqual(result["manifest"]["expected"], 15300)
            self.assertEqual(result["processedAfter"], result["processedBefore"] - result["changed"])
            self.assertIsNotNone(result["recoveryMs"])

    def test_coordinates_preserve_all_dimensions(self):
        self.assertEqual(coordinates(0), (0, 0, 0, 0))
        self.assertEqual(coordinates(3), (0, 0, 1, 0))
        self.assertEqual(coordinates(90), (0, 1, 0, 0))
        self.assertEqual(coordinates(1530), (1, 0, 0, 0))
        self.assertEqual(len({coordinates(i) for i in range(15300)}), 15300)

    def test_corrupt_checkpoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "bench.sqlite3"
            run(path, 10, batch=100, interrupt_at=1)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("DELETE FROM obligations WHERE id=25")
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                run(path, 10)

    def test_measure_records_failures(self):
        report = measure(11)
        self.assertEqual(report["failedCount"], 1)
        self.assertEqual(report["samples"][0]["state"], "FAILED")
        self.assertIsNone(report["successfulWallMs"]["p95"])
        with self.assertRaises(ValueError):
            measure(10, samples=0)
