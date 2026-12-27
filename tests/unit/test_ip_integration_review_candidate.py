from copy import deepcopy
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from candidates.ip_integration_review import review_integration

FIX = json.loads((ROOT / "tests/contracts/ip-cross-consistency-candidate-cases.json").read_text("utf8"))


class IntegrationCandidateTest(unittest.TestCase):
    def test_domain_and_dependency_are_checked_with_reset(self):
        pair = deepcopy(FIX["endpoints"])
        for endpoint in pair:
            endpoint.update(domainRefs=["clk"], resetRefs=["rst"], resetActiveLow=True, dependencyRefs=[], resolvedRefs=[])
        binding = FIX["binding"]
        result = review_integration(binding, pair)
        self.assertEqual(result["status"], "ok", result)
        pair[1]["domainRefs"] = ["other"]
        self.assertEqual(review_integration(binding, pair)["status"], "mismatch")
        pair[1]["domainRefs"] = ["clk"]
        pair[1]["dependencyRefs"] = ["missing"]
        self.assertEqual(review_integration(binding, pair)["status"], "unknown")
        pair[1]["dependencyRefs"] = []
        pair[1]["resetPolarity"] = "active_high"
        self.assertEqual(review_integration(binding, pair)["status"], "mismatch")
        self.assertFalse(result["approved"])

