"""Bounded, versioned cache for read-only workbench scope projections."""
from collections import OrderedDict
from concurrent.futures import Future
from pathlib import Path
from threading import Lock

from source_coverage_store import SourceCoverageStore
from origin_workbench import location

_cache = OrderedDict()
_lock = Lock()
_pending = {}
MAX_SCOPES = 4
MAX_ROWS = 250_000


def _weight(scope):
    return sum(len(scope.get(key, ())) for key in ("documents", "units", "entries"))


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
            future = _pending.get(key)
            owner = future is None
            if owner:
                future = _pending[key] = Future()
        if not owner:
            return scopes, future.result()
        try:
            scope = store.load_scope(scope_id)
            if (scope["snapshotId"], scope["profileId"], scope["generation"], scope["storeVersion"]) != (
                    snapshot, profile, info["generation"], info["version"]):
                raise KeyError("scope changed")
            with _lock:
                _cache[key] = scope
                # Retain one oversized scope so repeated paging still works.
                while len(_cache) > 1 and (len(_cache) > MAX_SCOPES or
                        sum(_weight(value) for value in _cache.values()) > MAX_ROWS):
                    _cache.popitem(last=False)
                _pending.pop(key, None)
                future.set_result(scope)
            return scopes, scope
        except BaseException as exc:
            with _lock:
                _pending.pop(key, None)
                future.set_exception(exc)
            raise
    finally:
        store.close()
