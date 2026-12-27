import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class FifoToolPreflightTest(unittest.TestCase):
    def test_missing_simulator_is_blocked_before_execution(self):
        result = subprocess.run([sys.executable, str(ROOT / "tests/run_fifo_decisions.py"),
                                 "--verilator", "sael-missing-verilator", "--make", "sael-missing-make"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertFalse(report["passed"])
        self.assertEqual(report["results"], [])
        self.assertEqual(len(report["missingTools"]), 2)
