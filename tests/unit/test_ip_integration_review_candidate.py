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
    def pair(self):
        pair = deepcopy(FIX["endpoints"])
        for endpoint in pair:
            endpoint.update(domainRefs=["clk"], resetRefs=["rst"], resetActiveLow=True,
                            dependencyRefs=[], resolvedRefs=[])
        return pair

    def test_each_direct_contract_has_matching_and_conflicting_controls(self):
        pair = self.pair()
        result = review_integration(FIX["binding"], pair)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["checksComplete"])
        self.assertFalse(result["integrationVerified"])
        for field, value, check in (("direction", "out", "direction"), ("width", 16, "width"),
                                    ("domainRefs", ["other"], "domain"),
                                    ("resetPolarity", "active_high", "reset")):
            with self.subTest(check=check):
                changed = deepcopy(pair)
                changed[1][field] = value
                if field == "resetPolarity":
                    changed[1]["resetActiveLow"] = False
                result = review_integration(FIX["binding"], changed)
                self.assertEqual(result["status"], "mismatch", result)
                finding = next(f for f in result["findings"] if f["check"] == check)
                self.assertEqual(finding["status"], "mismatch")
                self.assertTrue(finding["sourceAnchors"]["producer"])

    def test_missing_endpoint_inventory_and_contradictory_reset_are_unknown(self):
        pair = self.pair()
        pair[0].update(dependencyRefs=["DEP"], resolvedRefs=["DEP"])
        pair[1].update(dependencyRefs=["DEP"], resolvedRefs=[])
        result = review_integration(FIX["binding"], pair)
        self.assertEqual(result["status"], "unknown")
        pair[1].pop("dependencyRefs")
        self.assertEqual(review_integration(FIX["binding"], pair)["status"], "unknown")
        pair = self.pair()
        pair[1]["resetActiveLow"] = False
        result = review_integration(FIX["binding"], pair)
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["checksComplete"])
        self.assertEqual(next(f for f in result["findings"] if f["check"] == "reset")["reason"], "reset_metadata_conflict")

    def test_unresolved_scope_never_becomes_verified(self):
        pair = self.pair()
        pair[1]["snapshot"] = "other"
        result = review_integration(FIX["binding"], pair)
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["approved"])
        self.assertFalse(result["integrationVerified"])

    def test_declared_resolution_requires_scoped_dependency_contract(self):
        pair = self.pair()
        pair[0].update(dependencyRefs=["DEP"], resolvedRefs=["DEP"])
        binding = FIX["binding"]
        self.assertEqual(review_integration(binding, pair)["status"], "unknown")
        dep = dict(id="DEP", snapshot=binding["snapshot"], profile=binding["profile"],
                   revision="1", sourceAnchors=["spec#dep"])
        self.assertEqual(review_integration(binding, pair, [dep])["status"], "ok")
        self.assertEqual(review_integration(binding, pair, [dict(dep, revision=None)])["status"], "unknown")
        self.assertEqual(review_integration(binding, pair, [dep, dep])["status"], "unknown")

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
        pair[1]["resetActiveLow"] = False
        self.assertEqual(review_integration(binding, pair)["status"], "mismatch")
        self.assertFalse(result["approved"])

