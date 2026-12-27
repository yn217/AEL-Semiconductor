import subprocess
import unittest
from unittest.mock import patch

from tools import regression_suite as runner


class RegressionSuitePathTest(unittest.TestCase):
    def test_moved_test_uses_its_current_directory(self):
        args = runner.unittest_file("test_import_boundary.py")
        self.assertEqual(args[-4:], ["-s", "tests/integration", "-p", "test_import_boundary.py"])

    def test_empty_discovery_is_a_failure(self):
        result = subprocess.CompletedProcess([], 0, "", "Ran 0 tests in 0.001s\nOK")
        with patch.object(runner.subprocess, "run", return_value=result):
            report = runner.run_stage("missing", "unit", runner.unittest_file("test_missing.py"), None, 5)
        self.assertEqual(report["status"], "fail")
