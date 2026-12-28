from io import StringIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from unittest_evidence import main, result_exit_code


class UnittestEvidenceExitTest(unittest.TestCase):
    def test_incomplete_runs_do_not_exit_successfully(self):
        class Fixture(unittest.TestCase):
            def test_pass(self):
                pass

            @unittest.skip("unavailable")
            def test_skip(self):
                pass

            @unittest.expectedFailure
            def test_expected(self):
                self.fail("known")

            def test_fail(self):
                self.fail("failed")

        for names, expected in (([], 2), (["test_pass"], 0), (["test_skip"], 2),
                                (["test_pass", "test_skip"], 2), (["test_expected"], 2),
                                (["test_fail"], 1)):
            suite = unittest.TestSuite(Fixture(name) for name in names)
            result = unittest.TextTestRunner(stream=StringIO()).run(suite)
            self.assertEqual(result_exit_code(result), expected, names)

    def test_duplicate_selectors_are_rejected_before_execution(self):
        with patch.object(sys, "argv", ["runner", "test_x.py", "X.test_one", "X.test_one"]):
            with self.assertRaises(ValueError):
                main()
