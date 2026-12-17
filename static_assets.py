"""Cache only bundled viewer assets. Project data never enters this cache."""
from collections import OrderedDict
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
        self.lock = Lock()

    def get(self, path):
        with self.lock:
            for _ in range(3):
                stat = path.stat()
                stamp = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                entry = self.entries.get(path)
                if entry and entry[0] == stamp:
                    self.entries.move_to_end(path)
                    return entry[1]
                body = path.read_bytes()
                after = path.stat()
                if stamp != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                    continue
                asset = Asset(body, gzip.compress(body, compresslevel=1, mtime=0) if len(body) >= 16384 else None,
                              'W/"' + hashlib.sha256(body).hexdigest() + '"')
                self.entries[path] = (stamp, asset)
                self.entries.move_to_end(path)
                while len(self.entries) > 64:
                    self.entries.popitem(last=False)
                return asset
            raise OSError("Viewer asset changed during read")


def matches_etag(header, etag):
    return any(value.strip() == "*" or value.strip().removeprefix("W/") == etag.removeprefix("W/")
               for value in header.split(","))


assets = AssetCache()
