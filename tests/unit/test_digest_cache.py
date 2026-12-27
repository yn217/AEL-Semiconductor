import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader as loader


class DigestCacheTest(unittest.TestCase):
    def test_record_hashes_reuse_only_identical_published_objects(self):
        old = {"A": {"id": "A"}, "B": {"id": "B"}}
        hashes = loader.record_hashes(old)
        previous = SimpleNamespace(records=old, record_digests=hashes)
        current = {"A": old["A"], "B": {"id": "B", "title": "changed"}, "C": {"id": "C"}}
        with patch.object(loader, "digest", wraps=loader.digest) as digest:
            actual = loader.record_hashes(current, previous)
        self.assertEqual(digest.call_count, 2)
        self.assertEqual(actual, {key: loader.digest(value) for key, value in current.items()})
        self.assertEqual(loader.snapshot_id({}, "default", current, {}, {}, record_digests=actual),
                         loader.snapshot_id({}, "default", current, {}, {}))

    def test_trace_digest_matches_canonical_contract(self):
        model = loader.load(ROOT / "examples/sync_fifo")
        for trace in model.by_kind["Trace"]:
            deps = [trace["from"]["id"], trace["to"]["id"]]
            deps += [aid for key in deps for aid in model.records.get(key, {}).get("sourceAnchors", [])]
            deps += [a["anchorId"] for a in trace["anchors"]]
            included = set(deps)
            deps.extend(key for key in model.review_dependencies(trace["id"]) if key not in included)
            expected = loader.digest([trace, [model.records.get(k) for k in deps],
                                      model.profiles[model.profile]])
            self.assertEqual(model.target_digest(trace["id"]), expected)
        self.assertTrue(model._digest_cache.parts)

    def test_cache_is_bounded(self):
        cache = loader.CanonicalCache()
        for i in range(4200):
            cache.encode({"id": i})
        self.assertLessEqual(len(cache.parts), 4096)
        self.assertLessEqual(cache.size, 8 * 1024**2)


if __name__ == "__main__":
    unittest.main()
