import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.ai.ai_judgment_source_freshness import pin_judgment, preview_judgment_freshness


class JudgmentSourceFreshnessTest(unittest.TestCase):
    def setUp(self):
        self.versions = {("spec", "R1"): "s1", ("rtl", "M1"): "r1",
                         ("pattern", "T1"): "p1", ("spec", "unrelated"): "u1"}
        self.refs = [("spec", "R1"), ("rtl", "M1"), ("pattern", "T1")]
        self.record = pin_judgment("J1", "S1", self.refs, self.versions)

    def test_current_and_unrelated_change(self):
        versions = dict(self.versions)
        versions[("spec", "unrelated")] = "u2"
        result = preview_judgment_freshness(self.record, versions)
        self.assertEqual(result["freshness"]["state"], "fresh")
        self.assertIsNone(result["reask"])
        self.assertNotIn("unrelated", str(self.record))

    def test_each_source_change_is_stale_with_unsent_draft(self):
        for ref in self.refs:
            with self.subTest(ref=ref):
                versions = dict(self.versions)
                versions[ref] += "-new"
                result = preview_judgment_freshness(self.record, versions)
                self.assertEqual(result["freshness"]["state"], "stale")
                self.assertEqual(result["reask"]["previousJudgmentRef"], "J1")
                self.assertFalse(result["sent"])
                self.assertFalse(result["reask"]["sent"])
                self.assertFalse(result["reask"]["approved"])

    def test_missing_and_unsupported_are_not_fresh(self):
        versions = dict(self.versions)
        del versions[self.refs[0]]
        self.assertEqual(preview_judgment_freshness(self.record, versions)["freshness"]["state"], "unknown")
        missing = pin_judgment("J2", "S1", [("rule", "missing")], self.versions)
        self.assertEqual(preview_judgment_freshness(missing, self.versions)["freshness"]["state"], "unknown")
        with self.assertRaises(ValueError):
            pin_judgment("J3", "S1", [("layout", "pane")], self.versions)


if __name__ == "__main__":
    unittest.main()
