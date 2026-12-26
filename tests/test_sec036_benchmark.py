from pathlib import Path
import tempfile
import unittest

from sec036_benchmark import run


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
