"""Bounded, version-aware reads for project-local preview files."""
from functools import lru_cache
from hashlib import sha256
import os

LIMIT = 1024 * 1024


def _file_stamp(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


@lru_cache(maxsize=8)
def _read_version(path, stamp):
    with path.open('rb') as stream:
        if _file_stamp(os.fstat(stream.fileno())) != stamp:
            raise ValueError('Preview changed while reading')
        raw = stream.read(LIMIT + 1)
        if (_file_stamp(os.fstat(stream.fileno())) != stamp
                or _file_stamp(path.stat()) != stamp):
            raise ValueError('Preview changed while reading')
    if len(raw) > LIMIT:
        raise ValueError('Preview exceeds size limit')
    return raw, sha256(raw).hexdigest()


def read_preview(path):
    """Reuse unchanged content across pages, invalidating on replacement or edits."""
    return _read_version(path, _file_stamp(path.stat()))
