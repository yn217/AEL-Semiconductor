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
    def __init__(self):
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
                    self.entries[path] = (stamp, asset)
                    self.entries.move_to_end(path)
                    while len(self.entries) > 64:
                        self.entries.popitem(last=False)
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
