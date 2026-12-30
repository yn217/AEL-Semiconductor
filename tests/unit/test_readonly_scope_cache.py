import unittest
from unittest.mock import patch

import readonly_scope_cache as cache


class ScopeCacheTest(unittest.TestCase):
    def test_alternating_scopes_reuses_bounded_versions(self):
        class Store:
            loads = []
            def __init__(self, *args, **kwargs): pass
            def list_scopes(self, *args):
                return [dict(scopeId=s, generation=1, version=1) for s in ("a", "b")]
            def load_scope(self, scope_id):
                self.loads.append(scope_id)
                return dict(snapshotId="snap", profileId="p", generation=1, storeVersion=1)
            def close(self): pass
        cache._cache.clear()
        with patch.object(cache, "location") as location, patch.object(cache, "SourceCoverageStore", Store):
            location.return_value.exists.return_value = True
            for scope_id in ("a", "b", "a", "b"):
                cache.current_scope(".", "snap", "p", scope_id)
            self.assertEqual(Store.loads, ["a", "b"])
        cache._cache.clear()

    def test_reuses_only_same_version(self):
        class Store:
            version = 1
            loads = 0
            def __init__(self, *args, **kwargs): pass
            def list_scopes(self, *args):
                return [dict(scopeId="s", generation=1, version=self.version)]
            def load_scope(self, *args):
                type(self).loads += 1
                return dict(snapshotId="snap", profileId="p", generation=1, storeVersion=self.version)
            def close(self): pass
        cache._cache.clear()
        with patch.object(cache, "location") as location, patch.object(cache, "SourceCoverageStore", Store):
            location.return_value.exists.return_value = True
            cache.current_scope(".", "snap", "p", "s")
            cache.current_scope(".", "snap", "p", "s")
            self.assertEqual(Store.loads, 1)
            Store.version = 2
            cache.current_scope(".", "snap", "p", "s")
            self.assertEqual(Store.loads, 2)
        cache._cache.clear()
