"""Cache only bundled viewer assets. Project data never enters this cache."""
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass
import gzip
import hashlib
from threading import Lock


@dataclass(frozen=True)
class Asset:
    body: bytes
    compressed: bytes | None
    etag: str


class AssetCache:
    def __init__(self, max_entries=256, max_bytes=32 * 1024 * 1024):
        if max_entries < 1 or max_bytes < 1:
            raise ValueError("positive asset cache limits required")
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.cached_bytes = 0
        self.entries = OrderedDict()
        self.pending = {}
        self.lock = Lock()

    def get(self, path):
        while True:
            stamp = self.stamp(path.stat())
            with self.lock:
                entry = self.entries.get(path)
                if entry and entry[0] == stamp:
                    self.entries.move_to_end(path)
                    return entry[1]
                flight = self.pending.get(path)
                owner = flight is None
                if owner:
                    flight = self.pending[path] = Future()
            if not owner:
                flight.result()
                continue  # Recheck the file version after waiting.
            try:
                stamp, asset = self.read_asset(path)
                with self.lock:
                    previous = self.entries.pop(path, None)
                    if previous:
                        self.cached_bytes -= self.asset_size(previous[1])
                    size = self.asset_size(asset)
                    # Oversized assets may be served without evicting the cache.
                    if size <= self.max_bytes:
                        self.entries[path] = (stamp, asset)
                        self.cached_bytes += size
                        while len(self.entries) > self.max_entries or self.cached_bytes > self.max_bytes:
                            _, (_, evicted) = self.entries.popitem(last=False)
                            self.cached_bytes -= self.asset_size(evicted)
                    del self.pending[path]
                flight.set_result(None)
                return asset
            except BaseException as error:
                with self.lock:
                    if self.pending.get(path) is flight:
                        del self.pending[path]
                flight.set_exception(error)
                raise

    @staticmethod
    def asset_size(asset):
        return len(asset.body) + (len(asset.compressed) if asset.compressed else 0)

    @staticmethod
    def stamp(stat):
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    def read_asset(self, path):
        # Different assets can be read and compressed concurrently.
        for _ in range(3):
            stamp = self.stamp(path.stat())
            body = path.read_bytes()
            if stamp != self.stamp(path.stat()):
                continue
            return stamp, Asset(body, gzip.compress(body, compresslevel=1, mtime=0) if len(body) >= 16384 else None,
                                'W/"' + hashlib.sha256(body).hexdigest() + '"')
        raise OSError("Viewer asset changed during read")


def matches_etag(header, etag):
    return any(value.strip() == "*" or value.strip().removeprefix("W/") == etag.removeprefix("W/")
               for value in header.split(","))


assets = AssetCache()
