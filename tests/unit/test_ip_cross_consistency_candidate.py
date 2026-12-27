"""Fixed EXT-106 candidate controls. No product records are changed."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from candidates.ip_cross_consistency import compare_pair

CASES = json.loads((ROOT / "tests/contracts/ip-cross-consistency-candidate-cases.json").read_text("utf8"))


class IpCrossConsistencyCandidateTest(unittest.TestCase):
    def test_fixed_pairs(self):
        for case in CASES["cases"]:
            with self.subTest(case=case["id"]):
                binding = deepcopy(CASES["binding"])
                endpoints = deepcopy(CASES["endpoints"])
                binding.update(case.get("binding", {}))
                endpoints[1].update(case.get("consumer", {}))
                if case.get("missingConsumer"):
                    endpoints.pop()
                before = deepcopy((binding, endpoints))
                result = compare_pair(binding, endpoints)
                self.assertEqual((binding, endpoints), before)
                self.assertEqual(result["status"], case["status"])
                if "checks" in case:
                    self.assertEqual([f["check"] for f in result["findings"]], ["direction", "width", "reset"])
                    self.assertEqual([f["status"] for f in result["findings"]], case["checks"])
                    for side, endpoint in zip(("producer", "consumer"), endpoints):
                        self.assertEqual(result["sources"][side]["sourceText"], endpoint["sourceText"])
                        self.assertEqual(result["sources"][side]["sourceAnchors"], endpoint["sourceAnchors"])
                else:
                    self.assertEqual(result["reason"], case["reason"])
                    self.assertEqual(result["findings"], [])

    def test_duplicate_endpoint_is_ambiguous(self):
        endpoints = deepcopy(CASES["endpoints"])
        endpoints.append(dict(endpoints[1], instanceRef="top.other", width=16))
        result = compare_pair(CASES["binding"], endpoints)
        self.assertEqual((result["status"], result["reason"]),
                         ("unknown", "endpoint_unresolved_or_ambiguous"))
        self.assertIsNone(result["sources"]["consumer"])
        self.assertEqual(result["findings"], [])

    def test_missing_field_is_not_a_conflict(self):
        endpoints = deepcopy(CASES["endpoints"])
        del endpoints[1]["resetPolarity"]
        result = compare_pair(CASES["binding"], endpoints)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["findings"][-1]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
