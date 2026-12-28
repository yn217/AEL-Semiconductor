import hashlib
import json
import math
import unittest

from sael.analysis.performance_scale import combination_page, index_digest, resource_decision, stress_count


class ScaleBoundaryTests(unittest.TestCase):
    def test_streaming_digest_matches_canonical_encoding(self):
        entries = {"b": {"z": 2, "a": 1}, "a": "日本語"}
        expected = json.dumps(sorted(entries.items()), sort_keys=True, separators=(",", ":"))
        self.assertEqual(index_digest(entries), hashlib.sha256(expected.encode()).hexdigest())

    def test_invalid_budget_and_page_are_not_success(self):
        self.assertEqual(resource_decision({"limit": 10}, math.nan)["state"], "unknown")
        self.assertEqual(resource_decision({"limit": -1}, 0)["state"], "unknown")
        with self.assertRaises(ValueError):
            stress_count(lambda: iter(range(3)), page=0)
        page = combination_page(iter([1000, 1000]), 999999, 1)
        self.assertEqual(page["items"], [(999, 999)])
        self.assertIsNone(page["nextCursor"])
