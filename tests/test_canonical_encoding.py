import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model_loader import canonical_bytes


class CanonicalEncodingTest(unittest.TestCase):
    def test_matches_existing_wire_format_with_concurrent_readers(self):
        values = [{"日本語": [None, True, 1, 1.25, "\n\\\""], "a": {"z": 0}},
                  [], {"x": "😀"}, "text"] * 32
        expected = [json.dumps(v, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False, allow_nan=False).encode("utf-8") for v in values]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(canonical_bytes, values)), expected)

    def test_non_finite_values_are_rejected(self):
        for value in (float("nan"), float("inf"), -float("inf")):
            with self.assertRaises(ValueError):
                canonical_bytes({"value": value})
