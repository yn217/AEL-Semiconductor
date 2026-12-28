from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from formal_report import normalize_report


class FormalDuplicateResultsTest(unittest.TestCase):
    def normalize(self, *results):
        return normalize_report(dict(kind="formal", snapshotId="S", profileId="P", results=results and list(results)),
                                "S", "P")

    def result(self):
        return dict(taskRef="T", propertyRef="P1", method="induction", toolStatus="proven", provenance="tool",
                    vacuous=False, coverReached=True, assumptions=[dict(id="A", satisfiable=True)])

    def test_identical_claims_count_once(self):
        result = self.result()
        out = self.normalize(result, dict(result))
        self.assertEqual(out["counts"], {"proven": 1})
        self.assertEqual([r["countable"] for r in out["results"]], [True, False])
        self.assertIn("duplicate_result", out["results"][1]["diagnostics"])

    def test_conflicting_claims_are_preserved_but_neither_counts(self):
        result = self.result()
        out = self.normalize(result, dict(result, toolStatus="falsified"))
        self.assertEqual(out["counts"], {})
        self.assertEqual([r["toolStatus"] for r in out["results"]], ["proven", "falsified"])
        self.assertTrue(all("conflicting_result" in r["diagnostics"] for r in out["results"]))

    def test_different_methods_or_depths_remain_separate(self):
        result = self.result()
        out = self.normalize(result, dict(result, method="bmc", depth=4), dict(result, method="bmc", depth=8))
        self.assertEqual(sum(out["counts"].values()), 3)
