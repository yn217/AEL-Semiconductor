"""Single-entry cache for read-only workbench scope projections."""
from collections import OrderedDict
from pathlib import Path
from threading import Lock

from source_coverage_store import SourceCoverageStore
from origin_workbench import location

_cache = OrderedDict()
_lock = Lock()


def current_scope(root, snapshot, profile, scope_id):
    path = location(root, "source.sqlite3")
    if not path.exists(): raise KeyError("source coverage unavailable")
    store = SourceCoverageStore(path, readonly=True)
    try:
        scopes = store.list_scopes(snapshot, profile)
        if scope_id is None: return scopes, None
        info = next((s for s in scopes if s["scopeId"] == scope_id), None)
        if not info: raise KeyError("scope unavailable")
        key = (str(Path(root).resolve()), snapshot, profile, scope_id, info["generation"], info["version"])
        with _lock:
            cached = _cache.get(key)
            if cached is not None:
                _cache.move_to_end(key)
                return scopes, cached
        scope = store.load_scope(scope_id)
        if (scope["snapshotId"], scope["profileId"], scope["generation"], scope["storeVersion"]) != (
                snapshot, profile, info["generation"], info["version"]):
            raise KeyError("scope changed")
        with _lock:
            _cache.clear()
            _cache[key] = scope
        return scopes, scope
    finally:
        store.close()
