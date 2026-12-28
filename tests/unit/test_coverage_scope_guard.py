import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests" / "unit"), str(ROOT)]
from sael.verification import code_coverage as code, functional_coverage as functional
from test_code_coverage import run, reg


class CoverageScopeTest(unittest.TestCase):
    def test_incomplete_measurement_never_reports_final_percentage(self):
        data = run("a", [reg("x", hit=1), reg("y", hit=None)])
        result = code.summarize(data["regions"])["line"]
        self.assertEqual((result["covered"], result["unmeasured"]), (1, 1))
        self.assertIsNone(result["percent"])
        self.assertFalse(result["complete"])

    def test_unscoped_approval_is_not_current(self):
        link = dict(id="L1", profileId="P", definitionDigest="D")
        self.assertEqual(functional.link_state(link, dict(decision="approved"),
                                               profile="P", definition_digest="D"), "stale")


if __name__ == "__main__":
    unittest.main()
